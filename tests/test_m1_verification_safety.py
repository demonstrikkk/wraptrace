"""M1 contracts: multi-seed verification, budgets, cancellation, subprocess safety.

Property tests use Hypothesis with a modest example count to keep the suite fast.
Nothing here needs nvcc, CUDA, Nsight or a GPU: every subprocess is the current
Python interpreter.
"""

from __future__ import annotations

import copy
import os
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from langgraph.runtime import Runtime

from app.config.settings import SettingRejected, apply_setting_update
from app.graph.cancellation import RunCancellation
from app.graph.context import BudgetTracker
from app.graph.guard import guarded
from app.models.errors import BudgetExhausted, PolicyViolation
from app.nodes.apply import apply_patch
from app.nodes.debate.aggregate import quorum_shortfall, valid_opinion_count
from app.nodes.debate.consensus import consensus_round
from app.tools.policy import ensure_within_allowed_roots
from app.verification import verifier
from app.verification.subprocess_safety import (
    SAFE_ENV_NAMES,
    SAFE_ENV_PREFIXES,
    BoundedStreamReader,
    redact_captured,
    run_bounded,
    safe_subprocess_env,
)
from app.verification.verifier import aggregate_seed_verdicts, derive_seed_values

PBT = settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _pid_alive(pid: int) -> bool:
    """True while ``pid`` refers to a running process (no psutil dependency)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_dead(pid: int, timeout_s: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.1)
    return not _pid_alive(pid)


def _wait_for_file(path: Path, timeout_s: float = 10.0) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if path.is_file():
            text = path.read_text(encoding="utf-8").strip()
            if text:
                return text
        time.sleep(0.05)
    raise AssertionError(f"{path} was not written within {timeout_s}s")


# A parent that starts a long-lived child, writes the child's pid, then sleeps.
_TREE_SCRIPT = textwrap.dedent(
    """
    import subprocess, sys, time
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with open(sys.argv[1], "w", encoding="utf-8") as fh:
        fh.write(str(child.pid))
    time.sleep(60)
    """
)


# ---------------------------------------------------------------------------
# Property 1: seed verdict aggregation and invalid seed count rejected
# ---------------------------------------------------------------------------


@PBT
@given(outcomes=st.lists(st.booleans(), min_size=1, max_size=12))
def test_property_1_seed_verdict_aggregation(outcomes: list[bool]) -> None:
    """Feature: adaptive-intelligence, Property 1: Seed verdict aggregation

    **Validates: Requirements 1.5, 1.6, 1.7**
    """
    verdict = aggregate_seed_verdicts(outcomes)
    if all(outcomes):
        assert verdict == "PASS"
    elif not any(outcomes):
        assert verdict == "FAIL"
    else:
        assert verdict == "INCONCLUSIVE"


@PBT
@given(bad=st.integers(max_value=0))
def test_property_1_invalid_seed_count_is_rejected(settings_factory, bad: int) -> None:
    """Feature: adaptive-intelligence, Property 1: Seed verdict aggregation

    **Validates: Requirements 1.8**
    """
    current = settings_factory(verification_seed_count=4)
    with pytest.raises(SettingRejected) as excinfo:
        apply_setting_update(current, "verification_seed_count", bad)
    assert current.verification_seed_count == 4
    assert excinfo.value.valid_range.get("ge") == 1
    with pytest.raises(ValueError):
        derive_seed_values(bad)


# ---------------------------------------------------------------------------
# Property 2: budget consumption is atomic and additive
# ---------------------------------------------------------------------------

_BUDGET_NAMES = ["llm_calls", "estimated_tokens", "tool_calls", "elapsed_s", "sub_agents"]


@PBT
@given(
    limits=st.fixed_dictionaries({name: st.integers(min_value=1, max_value=30) for name in _BUDGET_NAMES}),
    calls=st.lists(
        st.tuples(st.sampled_from(_BUDGET_NAMES), st.integers(min_value=0, max_value=8)),
        max_size=40,
    ),
)
def test_property_2_budget_consumption_is_atomic_and_additive(
    limits: dict[str, int], calls: list[tuple[str, int]]
) -> None:
    """Feature: adaptive-intelligence, Property 2: Budget consumption is atomic and additive

    **Validates: Requirements 2.1, 2.2, 2.3**
    """
    tracker = BudgetTracker(limits=dict(limits))
    committed = dict.fromkeys(_BUDGET_NAMES, 0)
    for name, amount in calls:
        before = tracker.used.get(name, 0)
        if committed[name] + amount > limits[name]:
            with pytest.raises(BudgetExhausted):
                tracker.consume(name, amount)
            assert tracker.used.get(name, 0) == before
        else:
            tracker.consume(name, amount)
            committed[name] += amount
        for key in _BUDGET_NAMES:
            used = tracker.used.get(key, 0)
            assert used <= limits[key]
            assert used == committed[key]
            assert tracker.exhausted(key) == (committed[key] >= limits[key])


def test_shared_tracker_is_atomic_under_concurrent_sub_agents() -> None:
    """Sub-agents charging the parent's tracker never overshoot the limit together."""
    limit = 50
    tracker = BudgetTracker(limits={"llm_calls": limit})
    successes: list[int] = []
    lock = threading.Lock()

    def worker() -> None:
        for _ in range(20):
            try:
                tracker.consume("llm_calls")
            except BudgetExhausted:
                return
            with lock:
                successes.append(1)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert tracker.used["llm_calls"] == limit == len(successes)
    assert tracker.exhausted("llm_calls")


# ---------------------------------------------------------------------------
# Property 4: Safe_Environment excludes everything not on the allowlist
# ---------------------------------------------------------------------------

_KEY_CHARS = st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_", min_size=0, max_size=10)
_allowed_keys = st.one_of(
    st.sampled_from(sorted(SAFE_ENV_NAMES)),
    st.builds(lambda prefix, rest: prefix + rest, st.sampled_from(SAFE_ENV_PREFIXES), _KEY_CHARS),
)


def _is_allowed(key: str) -> bool:
    upper = key.upper()
    return upper in SAFE_ENV_NAMES or any(upper.startswith(prefix) for prefix in SAFE_ENV_PREFIXES)


_secret_keys = st.sampled_from(
    [
        "OPENAI_API_KEY",
        "FRONTIER_API_KEY",
        "SIE_API_KEY",
        "AWS_SECRET_ACCESS_KEY",
        "GITHUB_TOKEN",
        "HF_TOKEN",
        "DATABASE_URL",
        "MY_PASSWORD",
    ]
)
_other_keys = st.one_of(
    _secret_keys,
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ_", min_size=1, max_size=16).filter(
        lambda key: not _is_allowed(key)
    ),
)


@PBT
@given(
    allowed=st.dictionaries(_allowed_keys, st.text(max_size=12), max_size=8),
    others=st.dictionaries(_other_keys, st.text(max_size=12), max_size=8),
)
def test_property_4_safe_environment_excludes_non_allowlisted(
    allowed: dict[str, str], others: dict[str, str]
) -> None:
    """Feature: adaptive-intelligence, Property 4: Safe_Environment excludes everything not on the allowlist

    **Validates: Requirements 3.1, 3.2**
    """
    source = {**others, **allowed}
    result = safe_subprocess_env(source)
    assert result == allowed
    assert not set(result) & set(others)


# ---------------------------------------------------------------------------
# Property 5: bounded capture respects the size limit and truncation flag
# ---------------------------------------------------------------------------


@PBT
@given(
    chunks=st.lists(st.text(max_size=40).map(lambda s: s.encode("utf-8")), max_size=12),
    max_bytes=st.integers(min_value=0, max_value=200),
)
def test_property_5_bounded_capture_respects_limit(chunks: list[bytes], max_bytes: int) -> None:
    """Feature: adaptive-intelligence, Property 5: Bounded capture respects the size limit and truncation flag

    **Validates: Requirements 3.5, 3.6**
    """
    reader = BoundedStreamReader(None, max_bytes)
    for chunk in chunks:
        reader.feed(chunk)
    total = b"".join(chunks)

    assert len(reader.data) <= max_bytes
    assert len(reader.text().encode("utf-8")) <= max_bytes
    assert reader.truncated == (len(total) > max_bytes)
    assert reader.data == total[:max_bytes]


# ---------------------------------------------------------------------------
# Property 6: captured output is redacted regardless of truncation
# ---------------------------------------------------------------------------

_ALNUM = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_secrets = st.one_of(
    st.text(alphabet=_ALNUM, min_size=12, max_size=30).map(lambda s: "sk-" + s),
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=16, max_size=16).map(
        lambda s: "AKIA" + s
    ),
    st.text(alphabet=_ALNUM, min_size=20, max_size=30).map(lambda s: "ghp_" + s),
    st.text(alphabet=_ALNUM, min_size=20, max_size=30).map(lambda s: "hf_" + s),
)
_filler = st.lists(st.text(alphabet="abcdefghij", min_size=1, max_size=8), max_size=10).map(" ".join)


@PBT
@given(
    prefix=_filler,
    secret=_secrets,
    suffix=_filler,
    max_bytes=st.integers(min_value=0, max_value=300),
)
def test_property_6_captured_output_is_redacted(
    prefix: str, secret: str, suffix: str, max_bytes: int
) -> None:
    """Feature: adaptive-intelligence, Property 6: Captured output is redacted regardless of truncation

    **Validates: Requirements 3.7**
    """
    text = " ".join(part for part in (prefix, secret, suffix) if part)
    reader = BoundedStreamReader(None, max_bytes)
    reader.feed(text.encode("utf-8"))

    stored = redact_captured(reader.text(), truncated=reader.truncated)
    assert secret not in stored
    # Untruncated output is redacted, not dropped.
    assert secret not in redact_captured(text, truncated=False)


# ---------------------------------------------------------------------------
# Example: seeds are in the Manifest before the first subprocess starts
# ---------------------------------------------------------------------------


def test_seed_values_are_in_manifest_before_first_subprocess(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.runtime import RunRequest, build_context
    from tests.helpers import FIXTURES, make_fixture_repo

    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    cfg = settings_factory(
        repository_root=repo,
        artifact_root=repo.parent / "artifacts",
        fixture_root=FIXTURES,
        warptrace_tools="fixture",
        approval_required=False,
        verification_seed_count=3,
    )
    request = RunRequest(
        run_id="WT-001",
        incident_text="throughput dropped after a configuration commit",
        repo_root=repo,
        existing_script_paths=["train.py"],
        training_command="python train.py --config configs/train.yaml",
    )
    ctx = build_context(cfg, request)
    seen: list[Any] = []
    real = verifier.run_bounded

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(copy.deepcopy(ctx.manifest.get("verification")))
        return real(*args, **kwargs)

    monkeypatch.setattr(verifier, "run_bounded", spy)
    result = verifier.run_verification(ctx, repo, {"reproduction_result": {"metrics": {}}})

    assert seen, "the verifier started no subprocess"
    assert seen[0] == {"seed_count": 3, "seeds": derive_seed_values(3)}
    assert result.seed_count == 3


# ---------------------------------------------------------------------------
# Examples: timeout, cancel and budget exhaustion kill the whole process tree
# ---------------------------------------------------------------------------


def test_timeout_kills_process_and_child_and_records_timeout(tmp_path: Path) -> None:
    pidfile = tmp_path / "child.pid"
    started = time.monotonic()
    result = run_bounded(
        [sys.executable, "-c", _TREE_SCRIPT, str(pidfile)],
        cwd=tmp_path,
        timeout_s=3,
        max_bytes=10_000,
    )
    assert time.monotonic() - started < 30
    assert result.timed_out is True
    assert result.outcome == "timeout"
    child_pid = int(_wait_for_file(pidfile, timeout_s=1))
    assert _wait_dead(child_pid, 10.0)


def test_cancel_leaves_no_live_subprocess_within_10s(tmp_path: Path) -> None:
    pidfile = tmp_path / "child.pid"
    cancellation = RunCancellation()
    box: dict[str, Any] = {}

    def run() -> None:
        box["result"] = run_bounded(
            [sys.executable, "-c", _TREE_SCRIPT, str(pidfile)],
            cwd=tmp_path,
            timeout_s=60,
            max_bytes=10_000,
            cancellation=cancellation,
        )

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    child_pid = int(_wait_for_file(pidfile))
    parent_pid = cancellation.live_handles()[0].pid

    started = time.monotonic()
    cancellation.request_cancel()
    cancellation.terminate_all(timeout_s=10)
    worker.join(timeout=10)

    assert time.monotonic() - started < 10
    assert not worker.is_alive()
    assert box["result"].outcome == "cancelled"
    assert _wait_dead(parent_pid, 1.0)
    assert _wait_dead(child_pid, 1.0)
    assert cancellation.live_handles() == []


def test_budget_exhaustion_terminates_live_subprocesses(tmp_path: Path) -> None:
    import subprocess

    pidfile = tmp_path / "child.pid"
    cancellation = RunCancellation()
    tracker = BudgetTracker(limits={"tool_calls": 1})
    events: list[str] = []
    ctx = SimpleNamespace(
        run_id="WT-BUDGET",
        cancellation=cancellation,
        budget_exhausted=False,
        emit=lambda _node, message, **_kw: events.append(message),
    )
    procs: list[subprocess.Popen[bytes]] = []

    def node(_state: Any, _runtime: Any) -> dict[str, Any]:
        flags: dict[str, Any] = (
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            if sys.platform == "win32"
            else {"start_new_session": True}
        )
        proc = subprocess.Popen([sys.executable, "-c", _TREE_SCRIPT, str(pidfile)], **flags)
        procs.append(proc)
        cancellation.register(proc)
        _wait_for_file(pidfile)
        tracker.consume("tool_calls")
        tracker.consume("tool_calls")  # exceeds the limit
        return {}

    started = time.monotonic()
    with pytest.raises(BudgetExhausted):
        guarded("experiment", node)({}, SimpleNamespace(context=ctx))

    child_pid = int(pidfile.read_text(encoding="utf-8"))
    assert time.monotonic() - started < 20
    assert ctx.budget_exhausted is True
    assert procs[0].poll() is not None
    assert _wait_dead(child_pid, 10.0)
    assert cancellation.live_handles() == []
    assert any("budget exhausted" in message for message in events)


# ---------------------------------------------------------------------------
# Example: a parent secret never reaches the child or the stored output
# ---------------------------------------------------------------------------


def test_parent_secret_never_reaches_child_env_or_stored_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "sk-ParentSecretValue0123456789"
    monkeypatch.setenv("WT_M1_SECRET_TOKEN", secret)
    script = textwrap.dedent(
        """
        import os, sys
        print(sorted(os.environ.items()))
        print("leaked:", os.environ.get("WT_M1_SECRET_TOKEN"))
        print("child says", sys.argv[1])
        """
    )
    printed_secret = "sk-ChildPrintedSecret987654321"
    result = run_bounded(
        [sys.executable, "-c", script, printed_secret],
        cwd=tmp_path,
        timeout_s=30,
        max_bytes=200_000,
    )

    assert result.outcome == "ok", result.stderr
    assert "WT_M1_SECRET_TOKEN" not in result.stdout
    assert secret not in result.stdout
    assert "leaked: None" in result.stdout
    assert printed_secret not in result.stdout
    assert "[REDACTED_API_KEY]" in result.stdout


# ---------------------------------------------------------------------------
# Examples: quorum gate and surfaced patch error
# ---------------------------------------------------------------------------


def _opinion(agent: str, *, hypotheses: bool = True) -> dict[str, Any]:
    return {
        "agent_id": agent,
        "round_number": 1,
        "hypotheses": (
            [{"hypothesis_id": f"H-{agent}", "claim": "claim", "confidence": 0.5}] if hypotheses else []
        ),
    }


def test_quorum_counts_only_specialists_with_hypotheses() -> None:
    opinions = [_opinion("gpu"), _opinion("ml", hypotheses=False), _opinion("code")]
    assert valid_opinion_count(opinions) == 2
    assert quorum_shortfall(opinions, 2) == 0
    assert quorum_shortfall(opinions, 3) == 1
    assert quorum_shortfall([], 2) == 2


def test_consensus_below_quorum_is_unresolved_without_a_model_call() -> None:
    calls: list[Any] = []
    events: list[dict[str, Any]] = []
    ctx = SimpleNamespace(
        run_id="WT-QUORUM",
        settings=SimpleNamespace(debate_quorum=2),
        llm=SimpleNamespace(for_role=lambda role: calls.append(role)),
        emit=lambda node, message, **payload: events.append({"message": message, **payload}),
    )

    result = consensus_round(
        {"debate_round": 2, "opinions": [_opinion("gpu"), _opinion("ml", hypotheses=False)]},
        Runtime(context=ctx),  # type: ignore[arg-type]
    )

    assert calls == []
    assert result["consensus_status"] == "UNRESOLVED"
    assert result["consensus_plan"]["next_action"] == "HUMAN_REVIEW"
    assert result["errors"] and "quorum" in result["errors"][0]["error"]
    assert events[-1]["quorum_required"] == 2
    assert events[-1]["quorum_valid"] == 1


def test_failed_patch_step_is_surfaced_not_reported_as_success(
    settings_factory, tmp_path: Path
) -> None:
    from app.runtime import RunRequest, build_context
    from tests.helpers import FIXTURES, make_fixture_repo

    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    cfg = settings_factory(
        repository_root=repo,
        artifact_root=repo.parent / "artifacts",
        fixture_root=FIXTURES,
        approval_required=False,
    )
    request = RunRequest(
        run_id="WT-PATCH-ERR",
        incident_text="throughput dropped",
        repo_root=repo,
        existing_script_paths=["train.py"],
        training_command="python train.py --config configs/train.yaml",
    )
    ctx = build_context(cfg, request)
    events: list[dict[str, Any]] = []
    real_emit = ctx.emit

    def emit(node: str, message: str, **payload: Any) -> Any:
        events.append({"node": node, "message": message, **payload})
        return real_emit(node, message, **payload)

    ctx.emit = emit  # type: ignore[method-assign]
    diff = "--- a/../outside.py\n+++ b/../outside.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
    state = {"candidate_patch": {"diff": diff, "changed_existing_files": ["../outside.py"]}}

    result = apply_patch(state, SimpleNamespace(context=ctx))  # type: ignore[arg-type]

    assert result["applied_patch_ref"] is None
    assert result["patch_validation"]["status"] == "rejected"
    assert result["errors"] and result["errors"][0]["node"] == "apply_patch"
    assert any(event["node"] == "apply_patch" for event in events)


# ---------------------------------------------------------------------------
# Example: a path outside the repo-root allowlist is rejected
# ---------------------------------------------------------------------------


def test_path_outside_repo_root_allowlist_is_rejected(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    inside = allowed / "project"
    outside = tmp_path / "outside"
    inside.mkdir(parents=True)
    outside.mkdir()

    assert ensure_within_allowed_roots(inside, [allowed]) == inside.resolve()
    with pytest.raises(PolicyViolation, match="outside the configured repository allowlist"):
        ensure_within_allowed_roots(outside, [allowed])
    with pytest.raises(PolicyViolation, match="outside"):
        ensure_within_allowed_roots(allowed / ".." / "outside", [allowed])

    link = allowed / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        return  # symlinks need extra privileges on some Windows setups
    with pytest.raises(PolicyViolation):
        ensure_within_allowed_roots(link, [allowed])
