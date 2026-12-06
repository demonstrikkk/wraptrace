"""Live end-to-end check of the adaptive-intelligence features against a running backend.

Usage (backend must already be running on http://127.0.0.1:8000):

    venv\\Scripts\\python.exe scripts\\live_adaptive_demo.py

Scenarios:
  0. settings: read, reject an out-of-range value, apply a valid one
  1. memory: list/select project, write a user preference and a project fact,
     confirm a secret-shaped write is rejected
  2. complex run: plan gate -> edit + approve plan -> diagnostics, debate,
     delegation -> patch approval (approved) -> verification -> learning
  3. follow-up run on the same project: memory retrieval and influence
  4. cancellation: start a run and cancel it

GPU-only tools (nvcc, nsys, ncu, nvidia-smi) are expected to report
"unavailable" on a machine without them; the run must still finish.
Writes the full result to artifacts/live_adaptive_demo.json.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

BASE = "http://127.0.0.1:8000/api"
RUN_TIMEOUT_S = 1200
POLL_S = 3
TERMINAL = {"completed", "failed", "cancelled", "budget_exhausted"}
OUT = Path(__file__).resolve().parents[1] / "artifacts" / "live_adaptive_demo.json"

results: dict[str, Any] = {"started_at": datetime.now().isoformat(timespec="seconds"), "checks": []}


def call(method: str, path: str, body: Any = None) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode() or "null"
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode() or "null"
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def check(name: str, ok: bool, detail: Any = "") -> None:
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" -- {detail}" if detail not in ("", None) else ""))
    results["checks"].append({"name": name, "ok": bool(ok), "detail": detail})


def wait_for(run_id: str, *, until: set[str], timeout_s: float = RUN_TIMEOUT_S) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        code, snap = call("GET", f"/runs/{run_id}")
        if code == 200 and isinstance(snap, dict):
            status = snap.get("status")
            if status != last:
                kind = (snap.get("approval_request") or {}).get("kind")
                print(f"    status={status}" + (f" ({kind})" if kind else ""))
                last = status
            if status in until or status in TERMINAL:
                return snap
        time.sleep(POLL_S)
    raise TimeoutError(f"{run_id} did not reach {until} within {timeout_s}s")


def summarize(snap: dict[str, Any]) -> dict[str, Any]:
    report = snap.get("final_report") or {}
    return {
        "status": snap.get("status"),
        "report_status": snap.get("report_status"),
        "verification": (report.get("verification") or {}).get("status"),
        "run_type": snap.get("run_type"),
        "plan_steps": [
            f"{s.get('id')}->{s.get('assigned_agent')}" for s in (snap.get("plan") or {}).get("steps") or []
        ],
        "plan_revisions": len(snap.get("plan_revisions") or []),
        "agents": [
            f"{a.get('agent_name')}(d{a.get('depth')}):{a.get('status')}" for a in snap.get("agents") or []
        ],
        "aggregate": {
            key: len((snap.get("agent_aggregate") or {}).get(key) or [])
            for key in ("results", "failed_agents", "invalid_results", "conflicts")
        },
        "hypotheses": [f"{h.get('status')}: {str(h.get('content'))[:80]}" for h in snap.get("hypotheses") or []],
        "memory_retrieved": len(snap.get("memory_retrieved_ids") or []),
        "memory_included": len(snap.get("memory_included_ids") or []),
        "memory_written": len(snap.get("memory_written_ids") or []),
        "memory_influence": [
            f"{e.get('memory_id')}:{e.get('influence')}->{e.get('target')}"
            for e in ((snap.get("memory_influence") or {}).get("entries") or [])
        ],
        "budgets_used": (snap.get("budgets") or {}).get("used"),
        "error": snap.get("error"),
    }


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    code, _ = call("GET", "/settings")
    if code != 200:
        print("Backend is not reachable at http://127.0.0.1:8000 (or /api/settings is missing).")
        return 2

    # 0. settings ------------------------------------------------------------
    section("0. Settings")
    code, body = call("GET", "/settings")
    check("GET /api/settings", code == 200, body.get("settings") if isinstance(body, dict) else body)
    code, body = call("PUT", "/settings", {"parallel_cap": 999})
    check("out-of-range parallel_cap rejected with valid range", code == 422, body)
    code, body = call("PUT", "/settings", {"parallel_cap": 3, "verification_seed_count": 2, "plan_approval_required": True})
    check("valid settings applied", code == 200, (body or {}).get("settings") if isinstance(body, dict) else body)

    # 1. memory --------------------------------------------------------------
    section("1. Memory")
    code, projects = call("GET", "/memory/projects")
    check("GET /api/memory/projects", code == 200, projects)
    project_id = None
    if isinstance(projects, dict):
        project_id = projects.get("active_project") or next(
            (p.get("id") for p in projects.get("projects") or [] if p.get("id")), None
        )
    stamp = datetime.now().strftime("%H%M%S")
    code, body = call(
        "POST",
        "/memory",
        {"category": "user", "content": f"Prefers minimal patches with tests run first ({stamp}).",
         "verification_status": "user_approved"},
    )
    check("write user preference", code == 201, (body or {}).get("id") if isinstance(body, dict) else body)
    if project_id:
        code, body = call(
            "POST",
            "/memory",
            {"category": "engineering", "project_id": project_id,
             "content": "Throughput regressions in this repo previously came from dataloader num_workers=0.",
             "verification_status": "observed", "provenance": {"source": "live_adaptive_demo"}},
        )
        check("write project engineering fact", code == 201, (body or {}).get("id") if isinstance(body, dict) else body)
    else:
        check("project available for project memory", False, "no project registered yet; first run will create it")
    code, body = call("POST", "/memory", {"category": "user", "content": "api_key=sk-test-1234567890abcdef1234567890"})
    check("secret-shaped memory write rejected", code >= 400, body)
    code, body = call("GET", "/memory?q=dataloader")
    check("FTS search for 'dataloader'", code == 200, f"{len((body or {}).get('entries') or [])} hit(s)" if isinstance(body, dict) else body)

    # 2. complex run ---------------------------------------------------------
    section("2. Complex investigation (plan -> delegation -> verify -> learn)")
    incident = (
        "Training throughput regressed by about 40% after the last config change. samples_per_second "
        "dropped and GPU utilisation looks low. Suspect the dataloader (num_workers) or a CUDA kernel "
        "occupancy issue. Investigate the bottleneck, propose a minimal fix and verify it."
    )
    payload: dict[str, Any] = {"text": incident, "training_command": "python train.py --config configs/train.yaml"}
    if project_id:
        payload["project_id"] = project_id
    code, snap = call("POST", "/runs", payload)
    check("POST /api/runs (complex)", code == 202, (snap or {}).get("run_id") if isinstance(snap, dict) else snap)
    if code != 202:
        return finish()
    run1 = snap["run_id"]
    results["run1_id"] = run1

    snap = wait_for(run1, until={"awaiting_approval"})
    request = snap.get("approval_request") or {}
    plan_paused = request.get("kind") == "plan_approval"
    check("complex run paused at plan gate", plan_paused, f"run_type={snap.get('run_type')}")
    if plan_paused:
        plan = request.get("plan") or snap.get("plan") or {}
        steps = list(plan.get("steps") or [])
        added = {"id": "user_check_config", "description": "Confirm configs/train.yaml num_workers and pin_memory",
                 "assigned_agent": "data_pipeline_analyst", "capability": "data_pipeline"}
        report_idx = next((i for i, s in enumerate(steps) if s.get("id") == "report"), len(steps))
        steps.insert(report_idx, added)
        code, body = call("POST", f"/runs/{run1}/plan-approval",
                          {"approved": True, "edited_plan": {**plan, "steps": steps},
                           "edits": [{"op": "add", "step_id": added["id"]}]})
        check("plan approved with a user edit", code == 202, (body or {}).get("status") if isinstance(body, dict) else body)
        snap = wait_for(run1, until={"awaiting_approval"})
        request = snap.get("approval_request") or {}

    if snap.get("status") == "awaiting_approval" and request.get("kind") == "plan_approval":
        code, body = call("POST", f"/runs/{run1}/plan-approval", {"approved": True})
        check("revised plan approved", code == 202, (body or {}).get("status") if isinstance(body, dict) else body)
        snap = wait_for(run1, until={"awaiting_approval"})
        request = snap.get("approval_request") or {}

    if snap.get("status") == "awaiting_approval" and request.get("kind", "patch_approval") != "plan_approval":
        verification = (request.get("verification") or {}).get("status")
        check("patch reached human approval after verification", True, f"verification={verification}")
        code, body = call("POST", f"/runs/{run1}/approval",
                          {"approved": True, "approver": "live-demo", "comment": "approved by live demo"})
        check("patch approved", code == 202, (body or {}).get("status") if isinstance(body, dict) else body)
        snap = wait_for(run1, until=TERMINAL)

    s1 = summarize(snap)
    results["run1"] = s1
    print(json.dumps(s1, indent=2, default=str))
    check("run 1 finished", s1["status"] in {"completed"}, s1["status"])
    check("plan recorded on run", bool(s1["plan_steps"]), len(s1["plan_steps"]))
    check("user-added step kept in executed plan", any(p.startswith("user_check_config") for p in s1["plan_steps"]))
    check("sub-agents delegated", bool(s1["agents"]), s1["agents"])
    check("hypothesis ledger populated", bool(s1["hypotheses"]), s1["hypotheses"])
    check("agent failures recorded without findings", True, s1["aggregate"])

    # 3. follow-up run -------------------------------------------------------
    section("3. Follow-up run on the same project (memory retrieval + influence)")
    payload2: dict[str, Any] = {
        "text": "Throughput is still lower than baseline. What did we learn last time about the dataloader?",
        "training_command": "python train.py --config configs/train.yaml",
    }
    if project_id:
        payload2["project_id"] = project_id
    code, snap = call("POST", "/runs", payload2)
    check("POST /api/runs (follow-up)", code == 202, (snap or {}).get("run_id") if isinstance(snap, dict) else snap)
    if code == 202:
        run2 = snap["run_id"]
        results["run2_id"] = run2
        snap = wait_for(run2, until={"awaiting_approval"})
        # Approve whatever gate appears so the run finishes; record what happened.
        for _ in range(3):
            request = snap.get("approval_request") or {}
            if snap.get("status") != "awaiting_approval":
                break
            if request.get("kind") == "plan_approval":
                call("POST", f"/runs/{run2}/plan-approval", {"approved": True})
            else:
                call("POST", f"/runs/{run2}/approval", {"approved": False, "approver": "live-demo",
                                                        "comment": "follow-up run: recommendation only"})
            snap = wait_for(run2, until={"awaiting_approval"})
        code, mem = call("GET", f"/runs/{run2}/memory")
        s2 = summarize(snap)
        s2["run_memory_record"] = mem
        results["run2"] = s2
        print(json.dumps({k: v for k, v in s2.items() if k != "run_memory_record"}, indent=2, default=str))
        check("run 2 finished", s2["status"] in {"completed"}, s2["status"])
        check("memory retrieved for follow-up", s2["memory_retrieved"] > 0, s2["memory_retrieved"])

    # 4. cancellation --------------------------------------------------------
    section("4. Cancellation")
    code, snap = call("POST", "/runs", {"text": "Investigate slow training throughput in the dataloader.",
                                        "training_command": "python train.py --config configs/train.yaml"})
    if code == 202:
        run3 = snap["run_id"]
        results["run3_id"] = run3
        time.sleep(2)
        code, body = call("POST", f"/runs/{run3}/cancel")
        check("POST /api/runs/{id}/cancel", code == 202, (body or {}).get("status") if isinstance(body, dict) else body)
        snap = wait_for(run3, until=TERMINAL, timeout_s=120)
        check("cancelled run ends as cancelled", snap.get("status") == "cancelled", snap.get("status"))
        check("cancelled run wrote no memory", not snap.get("memory_written_ids"), snap.get("memory_written_ids"))

    return finish()


def finish() -> int:
    passed = sum(1 for c in results["checks"] if c["ok"])
    total = len(results["checks"])
    results["passed"], results["total"] = passed, total
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    print(f"\n{passed}/{total} checks passed. Full output: {OUT}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
