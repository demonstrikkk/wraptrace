"""SIE boundary hardening.

Empty and malformed provider output is data, not a reason to crash or invent a
result. These tests pin the boundary between "no result", malformed output and a
provider failure.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.config.providers import LayerMode
from app.evidence.ledger import EvidenceLedger
from app.models.errors import ProviderUnavailable
from app.models.sie_live import LiveSIE
from app.nodes.classify import classify_incident
from app.nodes.extract import extract_incident


class _FakeSIE:
    mode = LayerMode.LIVE

    def __init__(self, result: Any):
        self.result = result

    def extract(self, *args: Any, **kwargs: Any) -> Any:
        return self.result


def _live_with(result: Any) -> LiveSIE:
    sie = object.__new__(LiveSIE)
    sie._client = SimpleNamespace(extract=object(), score=object(), encode=object())
    sie._call = lambda *args, **kwargs: result
    return sie


def _context(tmp_path: Path, result: Any) -> SimpleNamespace:
    events: list[dict[str, Any]] = []

    def emit(node: str, message: str, **payload: Any) -> None:
        events.append({"node": node, "message": message, **payload})

    return SimpleNamespace(
        run_id="WT-SIE-001",
        settings=SimpleNamespace(
            sie_model_extractor="extractor",
            sie_model_classifier="classifier",
        ),
        sie=_FakeSIE(result),
        ledger=EvidenceLedger("WT-SIE-001", LayerMode.LIVE),
        repo_root=tmp_path,
        emitted_events=events,
        emit=emit,
    )


def test_live_sie_extract_treats_an_empty_result_as_no_result() -> None:
    assert _live_with(None).extract("model", [{"id": "1", "text": "x"}]) == []


def test_live_sie_extract_rejects_a_malformed_result() -> None:
    with pytest.raises(ProviderUnavailable, match="unexpected SIE result type"):
        _live_with("not-a-response").extract("model", [{"id": "1", "text": "x"}])


def test_live_sie_extract_rejects_malformed_result_items() -> None:
    with pytest.raises(ProviderUnavailable, match="result item type"):
        _live_with([["not", "a", "mapping"]]).extract("model", [{"id": "1"}])


def test_live_sie_score_with_no_items_does_not_call_the_provider() -> None:
    sie = object.__new__(LiveSIE)
    sie._call = lambda *args, **kwargs: pytest.fail("provider should not be called")
    assert sie.score("model", {"text": "query"}, []) == []


@pytest.mark.parametrize("result", [None, [], {"scores": []}])
def test_live_sie_score_treats_empty_results_as_no_scores(result: Any) -> None:
    assert _live_with(result).score("model", {"text": "query"}, [{"id": "1"}]) == []


def test_live_sie_score_rejects_malformed_scores() -> None:
    with pytest.raises(ProviderUnavailable, match="scores container type"):
        _live_with({"scores": "not-a-list"}).score(
            "model", {"text": "query"}, [{"id": "1"}]
        )


def test_live_sie_score_normalises_a_response_list() -> None:
    result = [{"scores": [{"item_id": "1", "score": 0.5}]}]
    assert _live_with(result).score("model", {"text": "query"}, [{"id": "1"}]) == [
        {"item_id": "1", "score": 0.5}
    ]


def test_unrecorded_fixture_input_degrades_instead_of_failing_the_run(
    tmp_path: Path,
) -> None:
    """A missing fixture recording is data, not a crash.

    Fixture mode only answers requests that were recorded verbatim. A user who
    submits a fresh incident must still get a bounded, honest run (UNKNOWN ->
    human review) rather than a failed run carrying a FixtureMiss traceback.
    """
    from app.models.sie_fixture import FixtureSIE

    fixture_root = Path(__file__).resolve().parents[1] / "fixtures" / "sie"
    ctx = _context(tmp_path, [])
    ctx.sie = FixtureSIE(fixture_root)
    ctx.settings = SimpleNamespace(
        sie_model_extractor="gliner2-large-v1",
        sie_model_classifier="fastino/GLiNER2.5-Decide",
    )

    extraction = extract_incident(
        {"incident_text": "a fresh incident that was never recorded"},
        SimpleNamespace(context=ctx),
    )
    assert extraction["extracted_fields"]["error"].startswith(
        "SIE extraction unavailable: sie.extract: no fixture matched"
    )
    assert extraction["extracted_fields"]["raw_entities"] == []
    extraction_evidence = ctx.ledger.by_key("sie.extraction")
    assert extraction_evidence is not None
    assert extraction_evidence["trusted"] is False

    classification = classify_incident(
        {"incident_text": "a fresh incident that was never recorded"},
        SimpleNamespace(context=ctx),
    )
    decision = classification["specialist_decision"]
    assert decision["incident_type"] == "UNKNOWN"
    assert decision["needs_human"] is True
    classification_evidence = ctx.ledger.by_key("sie.classification")
    assert classification_evidence is not None
    assert classification_evidence["trusted"] is False
    assert "no fixture matched" in classification_evidence["summary"]


def test_empty_extraction_becomes_untrusted_evidence(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [])

    result = extract_incident(
        {"incident_text": "throughput dropped"}, SimpleNamespace(context=ctx)
    )

    assert result["extracted_fields"]["error"] == "SIE returned no extraction response"
    evidence = ctx.ledger.by_key("sie.extraction")
    assert evidence is not None
    assert evidence["trusted"] is False
    assert evidence["detail"]["error"] == "SIE returned no extraction response"


def test_malformed_extraction_entities_are_recorded_without_crashing(
    tmp_path: Path,
) -> None:
    ctx = _context(tmp_path, [{"entities": "not-a-list"}])

    result = extract_incident(
        {"incident_text": "throughput dropped"}, SimpleNamespace(context=ctx)
    )

    assert result["extracted_fields"]["error"] == "SIE returned malformed entities"
    evidence = ctx.ledger.by_key("sie.extraction")
    assert evidence is not None
    assert evidence["trusted"] is False
    assert evidence["detail"]["error"] == "SIE returned malformed entities"


def test_empty_classification_becomes_safe_human_review(tmp_path: Path) -> None:
    ctx = _context(tmp_path, [])

    result = classify_incident(
        {"incident_text": "throughput dropped"}, SimpleNamespace(context=ctx)
    )

    assert result["specialist_decision"]["incident_type"] == "UNKNOWN"
    assert result["specialist_decision"]["needs_human"] is True
    evidence = ctx.ledger.by_key("sie.classification")
    assert evidence is not None
    assert evidence["trusted"] is False
    assert evidence["summary"] == "SIE classification unavailable: SIE returned no classification response"


def test_malformed_classifications_are_recorded_without_crashing(
    tmp_path: Path,
) -> None:
    ctx = _context(tmp_path, [{"classifications": "not-a-list"}])

    result = classify_incident(
        {"incident_text": "throughput dropped"}, SimpleNamespace(context=ctx)
    )

    assert result["specialist_decision"]["incident_type"] == "UNKNOWN"
    evidence = ctx.ledger.by_key("sie.classification")
    assert evidence is not None
    assert evidence["trusted"] is False
    assert evidence["detail"]["sie_error"] == "SIE returned malformed classifications"


def test_sie_condenses_oversized_code_dumps_and_retries_transient_5xx(tmp_path: Path) -> None:
    from app.nodes.common import sie_safe_text

    short = "Throughput regressed 40% after changing batch size"
    assert sie_safe_text(short) == short

    pasted = (
        "GPT-2 transformer block CUDA kernel throws compile errors and is unoptimized.\n"
        "#include <cuda_runtime.h>\n" + ("__global__ void k() {}\n" * 120)
    )
    compact = sie_safe_text(pasted, limit=1000)
    assert len(compact) <= 1000
    assert "#include" not in compact
    assert "GPT-2 transformer block CUDA kernel" in compact

    calls: list[str] = []

    class _RetryingSIE:
        mode = LayerMode.LIVE

        def extract(self, model: str, items: list[dict[str, Any]], **kwargs: Any) -> Any:
            text_arg = items[0]["text"]
            calls.append(text_arg)
            if len(calls) == 1:
                raise ProviderUnavailable(
                    "SIE unavailable after retries: The model ran, but the response could not be returned because of an internal error."
                )
            return [{"entities": [{"label": "component", "text": "CUDA kernel"}]}]

    ctx = _context(tmp_path, [])
    ctx.sie = _RetryingSIE()
    long_prose = "CUDA transformer kernel optimization requested. " * 30
    res = extract_incident({"incident_text": long_prose}, SimpleNamespace(context=ctx))
    assert len(calls) == 2
    assert len(calls[0]) <= 1000
    assert len(calls[1]) <= 400
    assert res["extracted_fields"]["components"] == ["CUDA kernel"]
    ev = ctx.ledger.by_key("sie.extraction")
    assert ev is not None
    assert ev["trusted"] is True


def test_transient_sie_failure_degrades_safely_for_cuda_and_human_review(tmp_path: Path) -> None:
    class _FailingSIE:
        mode = LayerMode.LIVE

        def extract(self, *args: Any, **kwargs: Any) -> Any:
            raise ProviderUnavailable("SIE unavailable after retries: internal error")

    ctx = _context(tmp_path, [])
    ctx.sie = _FailingSIE()
    res_extract = extract_incident({"incident_text": "short text"}, SimpleNamespace(context=ctx))
    assert res_extract["extracted_fields"]["error"].startswith("SIE extraction unavailable:")
    ev = ctx.ledger.by_key("sie.extraction")
    assert ev is not None and ev["trusted"] is False

    res_cls = classify_incident({"incident_text": "short text"}, SimpleNamespace(context=ctx))
    assert res_cls["specialist_decision"]["incident_type"] == "UNKNOWN"
    assert res_cls["specialist_decision"]["needs_human"] is True
    ev_cls = ctx.ledger.by_key("sie.classification")
    assert ev_cls is not None and ev_cls["trusted"] is False
