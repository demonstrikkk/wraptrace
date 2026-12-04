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
