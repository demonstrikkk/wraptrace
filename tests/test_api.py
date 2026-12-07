"""HTTP contract.

The console is a thin client over these endpoints. The important behaviours are
the approval handshake and the fact that a finished run is still readable from
its artifacts after the in-process session is gone.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from tests.helpers import FIXTURES, incident_payload, make_fixture_repo


def _client(settings_factory, tmp_path: Path, repo: Path) -> TestClient:
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        fixture_root=FIXTURES,
        db_path=tmp_path / "artifacts" / "api.sqlite3",
        approval_required=True,
    )
    return TestClient(create_app(settings))


def _wait_for(client: TestClient, run_id: str, statuses: set[str], timeout: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last.get("status") in statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} never reached {statuses}; last status {last.get('status')!r}")


def test_health_reports_modes_and_approval(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["version"]
    assert body["modes"]["run_mode"] == "fixture"
    assert body["approval_required"] is True


def test_console_is_served(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "WarpTrace" in response.text
    assert "/api/runs" in response.text


def test_demo_incident_is_served(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    response = client.get("/api/incidents/demo")

    assert response.status_code == 200
    assert response.json()["incident_id"] == "WT-001"


def test_catalog_and_orchestrator_endpoints(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    tools = client.get("/api/tools")
    assert tools.status_code == 200
    names = {tool["name"] for tool in tools.json()["tools"]}
    assert {"inspect_existing_script", "collect_gpu_telemetry", "inspect_training_metrics"} <= names
    assert all(tool["group"] for tool in tools.json()["tools"])

    orchestrators = client.get("/api/orchestrators").json()
    by_id = {item["id"]: item for item in orchestrators["orchestrators"]}
    assert by_id["investigation"]["entrypoint"] is True
    assert by_id["debate"]["entrypoint"] is False
    assert by_id["toolforge"]["kind"] == "subgraph"

    incidents = client.get("/api/incidents")
    assert incidents.status_code == 200
    assert any(item["incident_id"] == "WT-001" for item in incidents.json()["incidents"])
    assert client.get("/api/incidents/WT-001").json()["incident_id"] == "WT-001"
    assert client.get("/api/incidents/NOPE").status_code == 404

    history = client.get("/api/history/incidents")
    assert history.status_code == 200
    assert history.json()["total"] >= 1
    assert client.get("/api/history").status_code == 200
    assert client.get("/api/patches").json()["total"] == 0
    assert client.get("/api/verifications").json()["total"] == 0

    nested = client.post(
        "/api/runs",
        json={**incident_payload(), "repo_root": str(repo), "orchestrator": "debate"},
    )
    assert nested.status_code == 400
    assert "nested" in nested.json()["detail"]


def test_unknown_run_is_404(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    assert client.get("/api/runs/NOPE").status_code == 404
    assert client.get("/api/runs/NOPE/report").status_code == 404
    assert client.get("/api/runs/NOPE/report.md").status_code == 404
    assert client.get("/api/runs/NOPE/artifacts/report.json").status_code == 404
    assert client.get("/api/runs/NOPE/events").status_code == 404


def test_invalid_incident_id_is_rejected(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    response = client.post(
        "/api/runs",
        json={"incident_id": "not a valid id!", "text": "throughput dropped"},
    )

    assert response.status_code == 400
    assert "incident_id" in response.json()["detail"]


def test_empty_incident_text_is_rejected_by_validation(settings_factory, tmp_path: Path) -> None:
    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    response = client.post("/api/runs", json={"incident_id": "WT-001", "text": ""})

    assert response.status_code == 422


@pytest.mark.slow
def test_run_pauses_for_approval_then_completes(settings_factory, tmp_path: Path) -> None:
    repo, base, target = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    payload = incident_payload()
    payload.update(repo_root=str(repo), base_sha=base, target_sha=target)
    created = client.post("/api/runs", json=payload)
    assert created.status_code == 202, created.text
    assert created.json()["run_id"] == "WT-001"

    paused = _wait_for(client, "WT-001", {"awaiting_approval", "failed"})
    assert paused["status"] == "awaiting_approval", paused
    assert "num_workers" in paused["approval_request"]["diff"]
    assert paused["approval_request"]["changed_existing_files"] == ["configs/train.yaml"]
    assert paused["approval_request"]["promotable"] is False
    assert paused["lifecycle"]["state"] == "AWAITING_APPROVAL"

    approved = client.post(
        "/api/runs/WT-001/approval",
        json={"approved": True, "approver": "test-operator", "comment": "verified diff"},
    )
    assert approved.status_code == 202, approved.text

    finished = _wait_for(client, "WT-001", {"completed", "failed"})
    assert finished["status"] == "completed", finished
    assert finished["approval_decision"]["approver"] == "test-operator"

    report = client.get("/api/runs/WT-001/report").json()
    assert report["verification"]["status"] == "INCONCLUSIVE"
    assert report["verification"]["blocked_by_fixture"] is True
    assert report["patch"]["approval"] == "APPROVED"
    assert report["patch"]["promoted"] is False
    assert report["patch"]["lifecycle_state"] == "APPROVED"
    assert (tmp_path / "artifacts" / "WT-001" / "report.json").is_file()
    assert (tmp_path / "artifacts" / "WT-001" / "session.json").is_file()

    markdown = client.get("/api/runs/WT-001/report.md")
    assert markdown.status_code == 200
    assert "text/markdown" in markdown.headers["content-type"]
    assert "# WarpTrace incident report — WT-001" in markdown.text
    assert "## Log intelligence" in markdown.text
    assert "## Evidence index" in markdown.text

    artifact = client.get("/api/runs/WT-001/artifacts/log_analysis.json")
    assert artifact.status_code == 200
    assert artifact.json()["group_statistics"]["group_count"] > 0
    assert client.get("/api/runs/WT-001/artifacts/missing.json").status_code == 404

    listing = client.get("/api/runs").json()["runs"]
    assert any(run["run_id"] == "WT-001" for run in listing)
    completed = client.get("/api/runs?status=completed&verdict=INCONCLUSIVE").json()
    assert any(run["run_id"] == "WT-001" for run in completed["runs"])

    patches = client.get("/api/patches").json()
    assert patches["total"] >= 1
    patch = client.get("/api/patches/WT-001").json()
    assert patch["patch"]["applied"] is True
    assert patch["patch"]["promoted"] is False
    assert patch["approval_decision"]["approver"] == "test-operator"
    assert patch["lifecycle"]["state"] == "APPROVED"
    lifecycle = client.get("/api/patches/WT-001/lifecycle").json()
    assert lifecycle["state"] == "APPROVED"
    assert client.get("/api/patches/NOPE").status_code == 404
    assert client.get("/api/patches/NOPE/lifecycle").status_code == 404

    verification = client.get("/api/verifications/WT-001").json()
    assert verification["verification"]["status"] == "INCONCLUSIVE"
    assert client.get("/api/verifications/NOPE").status_code == 404

    evidence = client.get("/api/runs/WT-001/evidence").json()
    assert evidence["total"] > 0
    assert client.get("/api/investigations/WT-001").json()["run_id"] == "WT-001"

    archived = client.get("/api/runs/WT-001/events")
    assert archived.status_code == 200
    assert "event: hello" in archived.text
    assert "event: done" in archived.text

    duplicate = client.post("/api/runs", json=payload)
    assert duplicate.status_code == 409

    chat_empty = client.get("/api/runs/WT-001/chat")
    assert chat_empty.status_code == 200
    assert chat_empty.json()["messages"] == []

    chat_reply = client.post("/api/runs/WT-001/chat", json={"message": "What improved?"})
    assert chat_reply.status_code == 200
    assert "WT-001" in chat_reply.json()["reply"]
    assert len(chat_reply.json()["messages"]) == 2
    assert chat_reply.json()["spawned_run_id"] is None
    assert client.post("/api/runs/NOPE/chat", json={"message": "hello"}).status_code == 404


def test_tools_mode_validation_and_session_request_metadata(settings_factory, tmp_path: Path) -> None:
    repo, base, target = make_fixture_repo(tmp_path / "repo")
    client = _client(settings_factory, tmp_path, repo)

    bad = client.post(
        "/api/runs",
        json={"incident_id": "WT-BAD-TOOL", "text": "check", "tools_mode": "invalid"},
    )
    assert bad.status_code == 422

    manager = client.app.state.manager  # type: ignore[attr-defined]
    payload = incident_payload()
    payload.update(
        repo_root=str(repo),
        base_sha=base,
        target_sha=target,
        tools_mode="fixture",
    )
    summary = manager.run_and_wait(payload, timeout_s=30.0)
    assert summary["run_id"] == "WT-001"
    assert summary["status"] == "awaiting_approval", summary
    assert summary["approval_pending"] is True
    assert summary["request"]["tools_mode"] == "fixture"


def test_single_file_cu_path_without_repo_root_resolves_parent_dir(settings_factory, tmp_path: Path) -> None:
    from app.runtime import RunRequest

    cuda_dir = tmp_path / "downloads"
    cuda_dir.mkdir()
    cu_file = cuda_dir / "main.cu"
    cu_file.write_text("int main() { return 0; }\n", encoding="utf-8")

    settings = settings_factory(repository_root=tmp_path / "missing_default_repo")
    req = RunRequest.from_incident(
        {
            "incident_id": "WT-CU-FILE",
            "text": "Optimize main.cu",
            "existing_script_paths": [str(cu_file)],
            "tools_mode": "live",
        },
        settings,
    )
    assert req.repo_root == cuda_dir.resolve()
    assert req.existing_script_paths == ["main.cu"]
    assert req.training_command == "main.cu"


def test_custom_quoted_and_folder_paths_and_fs_pick_guard(settings_factory, tmp_path: Path) -> None:
    from app.runtime import RunRequest

    custom_dir = tmp_path / "my_cuda_proj"
    nested = custom_dir / "src"
    nested.mkdir(parents=True)
    cu = nested / "block.cu"
    cu.write_text("int main() { return 0; }\n", encoding="utf-8")
    log_file = custom_dir / "train.log"
    log_file.write_text("ok\n", encoding="utf-8")

    settings = settings_factory(repository_root=tmp_path / "missing_default_repo")
    req = RunRequest.from_incident(
        {
            "incident_id": "WT-CUSTOM-PATH",
            "text": "Optimize block.cu",
            "repo_root": f'"{custom_dir}"',
            "existing_script_paths": [f'"{cu}"'],
            "training_command": f'"{cu}"',
            "log_path": f'"{log_file}"',
            "log_dir": f'"{custom_dir}"',
        },
        settings,
    )
    assert req.repo_root == custom_dir.resolve()
    assert req.existing_script_paths == ["src/block.cu"]
    assert req.training_command == "src/block.cu"
    assert req.log_path == "train.log"
    assert req.log_dir == str(custom_dir)

    req_file_as_repo = RunRequest.from_incident(
        {
            "incident_id": "WT-FILE-REPO",
            "text": "Optimize block.cu",
            "repo_root": str(cu),
        },
        settings,
    )
    assert req_file_as_repo.repo_root == nested.resolve()
    assert req_file_as_repo.existing_script_paths == ["block.cu"]
    assert req_file_as_repo.training_command == "block.cu"

    restricted = settings_factory(
        repository_root=custom_dir,
        artifact_root=tmp_path / "artifacts",
        fixture_root=FIXTURES,
        db_path=tmp_path / "artifacts" / "api.sqlite3",
        allowed_repo_roots=[custom_dir],
    )
    client = TestClient(create_app(restricted))
    assert client.post("/api/fs/pick", json={"kind": "folder"}).status_code == 403


def test_complete_truncated_reply_stitches_length_continuations() -> None:
    from langchain_core.messages import AIMessage, HumanMessage

    from app.api.manager import _complete_truncated_reply

    class _FakeModel:
        def __init__(self) -> None:
            self.calls = 0

        def invoke(self, messages: list[object]) -> AIMessage:
            self.calls += 1
            return AIMessage(
                content="\n  CUDA_CHECK(cudaMalloc((void**)&d_out, 16));\n  return 0;\n}\n```",
                response_metadata={"finish_reason": "stop"},
            )

    model = _FakeModel()
    first = AIMessage(
        content="```cuda\nint main() {\n  // FIX",
        response_metadata={"finish_reason": "length"},
    )
    stitched = _complete_truncated_reply(model, "sys", [HumanMessage(content="code?")], first)
    assert model.calls == 1
    assert "// FIX" in stitched
    assert "CUDA_CHECK(cudaMalloc((void**)&d_out, 16));" in stitched
    assert stitched.endswith("```")


def test_benchmark_stderr_propagation_and_auto_approve_plan_in_run_and_wait(
    settings_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from app.api.manager import PLAN_APPROVAL_KIND, RunManager
    from app.nodes.common import summarise_tool_payload

    summary = summarise_tool_payload(
        "run_training_benchmark",
        {
            "status": "failed",
            "reason": "nvcc did not produce an executable",
            "stderr_tail": "LINK : fatal error LNK1561: entry point must be defined",
        },
    )
    assert "LNK1561: entry point must be defined" in summary

    repo, _, _ = make_fixture_repo(tmp_path / "repo")
    settings = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        fixture_root=FIXTURES,
        db_path=tmp_path / "artifacts" / "api.sqlite3",
    )
    mgr = RunManager(settings)
    calls = {"plan_approvals": 0}
    snaps = [
        {"status": "awaiting_approval", "interrupt_kind": PLAN_APPROVAL_KIND},
        {"status": "completed", "interrupt_kind": None},
    ]
    fake_session = SimpleNamespace(
        run_id="WT-AUTO-PLAN",
        snapshot=lambda: snaps.pop(0),
    )
    monkeypatch.setattr(mgr, "create", lambda payload: fake_session)
    monkeypatch.setattr(mgr, "start", lambda s: None)

    def _approve_plan(run_id: str, decision: dict[str, object]) -> object:
        calls["plan_approvals"] += 1
        assert run_id == "WT-AUTO-PLAN"
        assert decision["approved"] is True
        return fake_session

    monkeypatch.setattr(mgr, "approve_plan", _approve_plan)
    monkeypatch.setattr(
        mgr, "_chat_context_payload", lambda run_id: {"run_id": run_id, "status": "completed"}
    )

    res = mgr.run_and_wait({"text": "optimize"}, auto_approve_plan=True)
    assert calls["plan_approvals"] == 1
    assert res["run_id"] == "WT-AUTO-PLAN"
    assert res["approval_pending"] is False

    stdout_diag = summarise_tool_payload(
        "run_training_benchmark",
        {
            "status": "failed",
            "reason": "nvcc did not produce an executable",
            "stderr_tail": "",
            "stdout_tail": "main.obj : error LNK2019: unresolved external symbol main",
        },
    )
    assert "LNK2019: unresolved external symbol main" in stdout_diag
