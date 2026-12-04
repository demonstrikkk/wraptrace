"""Log intelligence and historical retrieval contracts.

The new branches must be deterministic and bounded: the same lines produce the
same templates, a repeated template is recognised as recurrent, a genuinely new
one stays novel, and the historical index ranks a known incident above an
unrelated one. Patch recounting and repeated performance trials are pinned here
too because both are repair-path safety mechanisms.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config.providers import LayerMode
from app.evidence.patch_lifecycle import PatchLifecycleStore
from app.graph.state import merge_by_incident
from app.logs.extract import extract_group_facts
from app.logs.fetch import fetch_log_directory, local_redactor, resolve_log_dir
from app.logs.grouping import group_lines, structural_overlap
from app.logs.index import HistoricalIndex, compare_metrics
from app.logs.normalize import normalize_message, template_hash
from app.logs.segment import segment_bursts
from app.nodes.apply import apply_patch
from app.nodes.history import retrieve_history
from app.nodes.logs import analyze_logs
from app.reporting.markdown import render_markdown
from app.runtime import RunRequest, build_context
from app.tools.patch_ops import diff_sha256, repository_snapshot
from app.verification.verifier import performance_gate
from tests.helpers import FIXTURES, make_fixture_repo

LOG_DIR = FIXTURES / "logs" / "WT-001"


def _fixture_copy(tmp_path: Path) -> Path:
    root = tmp_path / "fixtures"
    shutil.copytree(FIXTURES / "logs", root / "logs")
    shutil.copytree(FIXTURES / "history", root / "history")
    return root


def _context(settings_factory, tmp_path: Path, *, fixture_root: Path = FIXTURES, repo: Path | None = None):
    repo = repo or tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        fixture_root=fixture_root,
        warptrace_tools="fixture",
        approval_required=False,
    )
    request = RunRequest(
        run_id="WT-001",
        incident_text="training throughput halved after a config commit",
        repo_root=repo,
    )
    return build_context(settings, request)


def test_normalization_is_stable_and_keeps_actionable_tokens() -> None:
    first = "step 12 loss=2.5 loader_wait_ms=176.0"
    second = "step 13 loss=2.4 loader_wait_ms=170.5"

    assert normalize_message(first) == "step <NUM> loss=<NUM> loader_wait_ms=<NUM>"
    assert template_hash(first, "INFO") == template_hash(second, "INFO")
    assert template_hash(first, "INFO") != template_hash(first, "ERROR")


def test_fetch_segments_and_groups_the_multi_file_run() -> None:
    fetched = fetch_log_directory(
        LOG_DIR,
        roots=[FIXTURES],
        redact=local_redactor,
        max_files=10,
        max_file_bytes=100_000,
        max_total_bytes=200_000,
    )

    assert fetched.errors == []
    assert len(fetched.files) == 2
    assert sum(record.line_count for record in fetched.files) == 24

    bursts, metadata = segment_bursts(fetched.lines, max_lines=5, max_gap_s=5.0, max_bursts=50)
    assert metadata["line_count"] == 24
    assert len(bursts) > 2
    assert all(burst.line_count <= 5 for burst in bursts)

    groups, stats = group_lines(fetched.lines, bursts=bursts, max_groups=100)
    assert stats["line_count"] == 24
    assert stats["group_count"] == 13
    assert groups[0].count == 5
    assert any(group.template == "step <NUM> loss=<NUM> grad_norm=<NUM> step_ms=<NUM> loader_wait_ms=<NUM>" for group in groups)

    overlap = structural_overlap([groups[0].template_hash], [groups[0].template_hash, "other"])
    assert overlap == {"jaccard": 0.5, "containment": 1.0, "shared": 1.0}


def test_log_directory_must_stay_inside_an_approved_root(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside the approved roots"):
        resolve_log_dir(tmp_path, roots=[FIXTURES], candidate_bases=[FIXTURES])


def test_historical_index_is_idempotent_and_ranks_the_known_incident(tmp_path: Path) -> None:
    index = HistoricalIndex(
        tmp_path / "history.sqlite3",
        FIXTURES / "history" / "incidents.json",
        FIXTURES / "history" / "runs",
    )

    assert index.ensure_seeded() is True
    assert index.ensure_seeded() is False
    assert index.stats()["incidents"] == 3
    assert index.stats()["log_bursts"] > 0
    assert index.template_index()
    assert index.incident_groups("HIST-001")
    assert index.incident_bursts("HIST-001")

    matches = index.retrieve(
        query_text="dataloader workers disabled throughput samples_per_second",
        current_metrics={"samples_per_second": 2574.82, "num_workers": 0},
        current_templates=[],
        limit=3,
    )
    assert matches[0]["incident_id"] == "HIST-001"
    assert matches[0]["fix_verified"] is True
    assert matches[0]["score"] > 0


def test_compare_metrics_marks_regressions_not_raw_config_changes() -> None:
    comparison = compare_metrics(
        {"samples_per_second": 2574.82, "batch_size": 512, "val_loss": 1.9},
        {"samples_per_second": 5500.0, "batch_size": 1024, "val_loss": 1.8},
    )

    assert comparison["metrics"]["samples_per_second"]["direction"] == "worse"
    assert comparison["metrics"]["batch_size"]["direction"] == "changed"
    assert comparison["metrics"]["val_loss"]["direction"] == "worse"
    assert "samples_per_second" in comparison["regressions"]
    assert "batch_size" not in comparison["regressions"]


def test_analyze_logs_marks_recurring_and_novel_groups(settings_factory, tmp_path: Path) -> None:
    fixture_root = _fixture_copy(tmp_path)
    log_file = fixture_root / "logs" / "WT-001" / "train.log"
    log_file.write_text(
        log_file.read_text(encoding="utf-8")
        + "2026-11-28T10:00:09Z ERROR quantum flux capacitor desynchronised\n",
        encoding="utf-8",
    )
    ctx = _context(settings_factory, tmp_path, fixture_root=fixture_root)

    result = analyze_logs({"log_dir": "logs/WT-001"}, SimpleNamespace(context=ctx))

    assert "current_node" not in result
    assert result["group_statistics"]["provided"] is True
    assert result["novel_log_groups"]
    assert result["recurring_log_groups"]
    assert result["log_artifacts"]["analysis"].startswith("WT-001/")
    assert Path(ctx.artifacts.path_for(result["log_artifacts"]["analysis"])).is_file()
    keys = {item["key"] for item in ctx.ledger.all()}
    assert {"log.files", "log.bursts", "log.groups", "log.history", "log.extraction"} <= keys


def test_analyze_logs_without_a_corpus_is_a_noop(settings_factory, tmp_path: Path) -> None:
    ctx = _context(settings_factory, tmp_path)

    result = analyze_logs({}, SimpleNamespace(context=ctx))

    assert result["group_statistics"]["provided"] is False
    assert result["log_groups"] == []
    assert ctx.ledger.all() == []


def test_group_extraction_falls_back_to_local_facts(settings_factory, tmp_path: Path) -> None:
    fetched = fetch_log_directory(
        LOG_DIR,
        roots=[FIXTURES],
        redact=local_redactor,
        max_files=10,
        max_file_bytes=100_000,
        max_total_bytes=200_000,
    )
    groups, _ = group_lines(fetched.lines, max_groups=50)
    ctx = _context(settings_factory, tmp_path)

    extractions = extract_group_facts(ctx, groups, limit=3)

    assert len(extractions) == 3
    assert {item.source_mode for item in extractions} == {"local"}
    assert all(item.error for item in extractions)
    assert extractions[0].facts["failure_mode"] == ["dataloader_starvation"]


def test_retrieve_history_returns_verified_fixes(settings_factory, tmp_path: Path) -> None:
    ctx = _context(settings_factory, tmp_path)
    state = {
        "routing_decision": {"branches": ["HISTORICAL_SEARCH"]},
        "incident_text_sanitized": "throughput dropped after num_workers was set to zero",
        "extracted_fields": {
            "components": ["dataloader"],
            "config_keys": ["num_workers"],
            "metrics": ["samples_per_second"],
        },
    }

    result = retrieve_history(state, SimpleNamespace(context=ctx))

    assert result["historical_matches"]
    assert result["historical_verified_fixes"]
    assert result["historical_retrieval_scores"]["method"] == "semantic+structural+metric+rerank"
    assert result["errors"] == []
    assert result["current_node"] == "retrieve_history"


def test_empty_rerank_scores_do_not_change_retrieval_scores(tmp_path: Path) -> None:
    index = HistoricalIndex(
        tmp_path / "history.sqlite3",
        FIXTURES / "history" / "incidents.json",
        FIXTURES / "logs",
    )
    index.ensure_seeded()
    query = "throughput dropped after num_workers was set to zero"

    baseline = index.retrieve(query_text=query, limit=3)
    unchanged = index.retrieve(query_text=query, limit=3, score=lambda q, items: [])

    assert baseline
    assert [item["score"] for item in unchanged] == [item["score"] for item in baseline]
    assert all(item.get("rerank_score") is None for item in unchanged)


def test_patch_recount_repairs_a_bad_hunk_header(settings_factory, tmp_path: Path) -> None:
    repo, _base, target = make_fixture_repo(tmp_path / "repo")
    ctx = _context(settings_factory, tmp_path, repo=repo)
    diff = (
        "--- a/configs/train.yaml\n"
        "+++ b/configs/train.yaml\n"
        "@@ -1,3 +1,3 @@\n"
        " # Training configuration\n"
        " batch_size: 512\n"
        " learning_rate: 0.0003\n"
        "-num_workers: 0\n"
        "+num_workers: 4\n"
        " hidden_dim: 256\n"
        " pin_memory: false\n"
        " precision: fp32\n"
    )
    digest = diff_sha256(diff)
    snapshot = repository_snapshot(repo, ["configs/train.yaml"])
    store = PatchLifecycleStore(ctx.settings.artifact_root / "patch_lifecycle.sqlite3")
    store.start_candidate(
        ctx.run_id,
        candidate_id=f"{ctx.run_id}:{digest[:16]}",
        candidate_sha256=digest,
        details={
            "changed_existing_files": ["configs/train.yaml"],
            "repo_root": str(repo),
            "repo_snapshot": snapshot,
        },
    )
    state = {
        "target_sha": target,
        "candidate_sha256": digest,
        "candidate_repo_snapshot": snapshot,
        "candidate_patch": {
            "diff": diff,
            "changed_existing_files": ["configs/train.yaml"],
        },
    }

    result = apply_patch(state, SimpleNamespace(context=ctx))

    assert result["patch_validation"]["status"] == "applied"
    assert result["patch_validation"]["mode"] == "recount"
    assert result["patch_validation"]["repair_attempt"] == 1
    assert [attempt["mode"] for attempt in result["patch_validation"]["attempts"]] == [
        "check",
        "check-recount",
        "apply",
    ]
    applied = Path(result["worktree_id"]) / "configs" / "train.yaml"
    assert "num_workers: 4" in applied.read_text(encoding="utf-8")


def test_performance_gate_uses_trial_median_and_spread(settings_factory, tmp_path: Path) -> None:
    ctx = _context(settings_factory, tmp_path)
    baseline = {"samples_per_second": 1000.0}
    current = {"samples_per_second": 800.0}

    gate = performance_gate(
        ctx,
        None,
        baseline,
        current,
        LayerMode.LIVE,
        patched_trials=[
            {"samples_per_second": 1100.0, "peak_vram_mb": 1000.0},
            {"samples_per_second": 1150.0, "peak_vram_mb": 1000.0},
            {"samples_per_second": 1200.0, "peak_vram_mb": 1000.0},
        ],
    )

    assert gate.passed is True
    assert gate.metrics["trial_count"] == 3
    assert gate.metrics["patched_samples_per_second"] == 1150.0
    assert gate.metrics["spread_pct"] > 0
    assert gate.metrics["vram_ok"] is True

    noisy = performance_gate(
        ctx,
        None,
        baseline,
        {"samples_per_second": 950.0},
        LayerMode.LIVE,
        patched_trials=[
            {"samples_per_second": 900.0},
            {"samples_per_second": 1000.0},
            {"samples_per_second": 1400.0},
        ],
    )
    assert noisy.passed is False
    assert noisy.metrics["noise_band_pct"] == 25.0


def test_markdown_report_links_sections_to_evidence() -> None:
    report = {
        "run_id": "WT-001",
        "status": "completed",
        "run_mode": "live",
        "generated_at": "2026-12-02T00:00:00Z",
        "incident": {"text": "throughput regression", "type": "PERFORMANCE_REGRESSION"},
        "diagnosis": {
            "consensus_status": "QUALIFIED_CONSENSUS",
            "agreed_diagnosis": "dataloader starvation",
            "next_action": "PROPOSE_PATCH",
        },
        "log_intelligence": {
            "provided": True,
            "files": [],
            "burst_metadata": {"burst_count": 2},
            "group_statistics": {"line_count": 24, "group_count": 13},
            "groups": [],
            "artifact": "WT-001/log_analysis.json",
        },
        "historical_intelligence": {"matches": [], "verified_fixes": []},
        "patch": {"proposed": False},
        "verification": {"status": "PASS", "gates": []},
        "evidence": [
            {
                "evidence_id": "LOG-001",
                "key": "log.groups",
                "weight": 1,
                "source": "log-grouper",
                "source_mode": "fixture",
                "summary": "13 template groups",
            }
        ],
        "artifact_path": "WT-001/report.json",
        "markdown_artifact": "WT-001/report.md",
    }

    markdown = render_markdown(report)

    assert "# WarpTrace incident report — WT-001" in markdown
    assert "## Log intelligence" in markdown
    assert "## Historical intelligence" in markdown
    assert "## Evidence index" in markdown
    assert "`LOG-001`" in markdown
    assert "WT-001/log_analysis.json" in markdown


def test_merge_by_incident_unions_parallel_branch_views() -> None:
    merged = merge_by_incident(
        [{"incident_id": "HIST-001", "log_group_matches": ["a"]}],
        [{"incident_id": "HIST-001", "structural_overlap": {"containment": 0.5}}],
    )

    assert len(merged) == 1
    assert merged[0]["log_group_matches"] == ["a"]
    assert merged[0]["structural_overlap"] == {"containment": 0.5}
