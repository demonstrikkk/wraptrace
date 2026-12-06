"""Live end-to-end smoke test for the Adaptive Intelligence features.

Drives a RUNNING WarpTrace backend over HTTP (no test framework, stdlib only):

  1. Settings      GET/PUT /api/settings, out-of-range rejection with valid range
  2. Memory        projects, user-approved preference write, secret rejection, FTS search
  3. Run A         complex investigation -> plan approval (with an edit) -> delegation,
                   debate, verification (multi-seed) -> patch approval -> report;
                   checks plan, agents, aggregate, hypotheses, memory influence/learning
  4. Run B         same project again: memory retrieved from run A / influence record
  5. Run C         cancellation: cancelled state, no learned memory
  6. Restore       original settings

Usage (backend already started with `uvicorn app.api.main:app --port 8000`):

    venv\\Scripts\\python.exe scripts\\live_adaptive_smoke.py
    venv\\Scripts\\python.exe scripts\\live_adaptive_smoke.py --tools fixture --timeout 900
    venv\\Scripts\\python.exe scripts\\live_adaptive_smoke.py --base http://127.0.0.1:8000 --skip-cancel

The default uses live tools against fixtures/repo (CPU training script; no GPU
needed). GPU telemetry / Nsight / nvcc steps degrade gracefully when those tools
are absent, and run fully on a machine that has them. Exit code 0 = no FAIL.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any

TERMINAL = {"completed", "failed", "cancelled", "budget_exhausted"}
RESULTS: list[tuple[str, str, str]] = []  # (status, check, detail)


# -- tiny HTTP + reporting helpers ------------------------------------------
class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body: Any = None, timeout: float = 60.0) -> tuple[int, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                return exc.code, json.loads(raw)
            except json.JSONDecodeError:
                return exc.code, raw

    def get(self, path: str) -> tuple[int, Any]:
        return self.call("GET", path)

    def post(self, path: str, body: Any = None) -> tuple[int, Any]:
        return self.call("POST", path, body if body is not None else {})

    def put(self, path: str, body: Any) -> tuple[int, Any]:
        return self.call("PUT", path, body)


def record(status: str, check: str, detail: str = "") -> None:
    RESULTS.append((status, check, detail))
    mark = {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]", "INFO": "[INFO]"}[status]
    print(f"{mark} {check}" + (f" -- {detail}" if detail else ""), flush=True)


def check(cond: bool, name: str, detail: str = "", *, warn: bool = False) -> bool:
    record("PASS" if cond else ("WARN" if warn else "FAIL"), name, detail)
    return cond


def section(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 60 - len(title)), flush=True)


def wait_for(api: Api, run_id: str, until, timeout_s: float, label: str) -> dict[str, Any] | None:
    """Poll the run until ``until(snapshot)`` is true or the run is terminal."""
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        code, snap = api.get(f"/api/runs/{run_id}")
        if code == 200 and isinstance(snap, dict):
            status = snap.get("status")
            if status != last:
                kind = (snap.get("approval_request") or {}).get("kind")
                print(f"   ... {run_id}: {status}" + (f" ({kind})" if kind else ""), flush=True)
                last = status
            if until(snap) or status in TERMINAL:
                return snap
        time.sleep(3)
    record("FAIL", f"{label}: timed out after {timeout_s:.0f}s", f"last status {last}")
    return None


def awaiting(kind: str):
    def _pred(snap: dict[str, Any]) -> bool:
        req = snap.get("approval_request") or {}
        return snap.get("status") == "awaiting_approval" and (req.get("kind") or "patch_approval") == kind

    return _pred


# -- phases -----------------------------------------------------------------
def phase_settings(api: Api, seeds: int) -> dict[str, Any] | None:
    section("1. Settings")
    code, body = api.get("/api/settings")
    if not check(code == 200 and "settings" in (body or {}), "GET /api/settings", f"HTTP {code}"):
        return None
    original = dict(body["settings"])
    record("INFO", "current settings", json.dumps(original))

    code, body = api.put("/api/settings", {"parallel_cap": 99})
    check(
        code == 422 and isinstance(body, dict) and body.get("valid_range"),
        "out-of-range parallel_cap rejected with valid range",
        f"HTTP {code} {body}",
    )
    code, body = api.put(
        "/api/settings",
        {"plan_approval_required": True, "verification_seed_count": seeds, "parallel_cap": 3},
    )
    check(code == 200, "PUT plan_approval_required=true, seeds, parallel_cap=3", f"HTTP {code}")
    return original


def phase_memory(api: Api) -> None:
    section("2. Memory store")
    code, body = api.get("/api/memory/projects")
    check(code == 200, "GET /api/memory/projects", f"{len((body or {}).get('projects', []))} project(s)")

    code, body = api.post(
        "/api/memory",
        {
            "category": "user",
            "content": "Smoke-test preference: prefer minimal patches and explain before modifying code.",
            "verification_status": "user_approved",
            "provenance": {"source": "live_adaptive_smoke"},
        },
    )
    check(code == 201, "write user-approved preference", f"HTTP {code}")

    code, body = api.post(
        "/api/memory",
        {
            "category": "user",
            "content": "my key is OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz0123456789ABCD",
        },
    )
    check(code == 422, "secret content rejected at write time", f"HTTP {code} {body}")

    code, body = api.get("/api/memory?q=minimal%20patches&limit=20")
    hits = (body or {}).get("entries", []) if code == 200 else []
    check(code == 200 and len(hits) > 0, "FTS search finds the preference", f"{len(hits)} hit(s)")


QUERY_A = (
    "Training throughput on train.py dropped from ~9000 to ~5000 samples/s after the last config "
    "change. GPU utilization looks low and the dataloader seems slow (num_workers?). Investigate the "
    "bottleneck, check CUDA/kernel behaviour if relevant, propose a minimal optimization and verify it."
)
QUERY_B = (
    "Throughput regression again on train.py: samples/s is well below baseline. Reuse what you learned "
    "before, avoid previously failed experiments, find the cause and verify a fix."
)


TRAINING_COMMAND = "python train.py --config configs/train.yaml"


def run_payload(text: str, tools: str, repo_root: str | None) -> dict[str, Any]:
    payload: dict[str, Any] = {"text": text, "tools_mode": tools, "training_command": TRAINING_COMMAND}
    if repo_root:
        payload["repo_root"] = repo_root
    return payload


def wait_past_plan_revisions(api: Api, run_id: str, label: str, timeout_s: float) -> dict[str, Any] | None:
    """Wait for patch approval or a terminal state, approving any replan revisions on the way."""
    revisions = 0
    deadline = time.monotonic() + timeout_s
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            record("FAIL", f"{label}: timed out waiting for patch approval")
            return None
        snap = wait_for(
            api,
            run_id,
            lambda s: s.get("status") == "awaiting_approval",
            remaining,
            f"{label} investigation",
        )
        if snap is None or snap.get("status") != "awaiting_approval":
            break
        if (snap.get("approval_request") or {}).get("kind") != "plan_approval":
            break
        revisions += 1
        req = snap.get("approval_request") or {}
        reason = ((req.get("revision") or {}).get("reason")) or "revision"
        record("PASS", f"{label}: adaptive replan requested approval", f"{reason}; steps={req.get('steps_needing_approval')}")
        code, _ = api.post(f"/api/runs/{run_id}/plan-approval", {"approved": True, "approver": "smoke-test"})
        check(code == 202, f"{label}: approve plan revision {revisions}", f"HTTP {code}")
        time.sleep(2)
    return snap


def run_investigation(
    api: Api, label: str, text: str, tools: str, timeout_s: float, repo_root: str | None = None
) -> dict[str, Any] | None:
    code, snap = api.post("/api/runs", run_payload(text, tools, repo_root))
    if not check(code == 202 and isinstance(snap, dict), f"{label}: create run", f"HTTP {code} {snap if code != 202 else ''}"):
        return None
    run_id = snap["run_id"]
    record("INFO", f"{label}: run id", run_id)

    snap = wait_for(api, run_id, awaiting("plan_approval"), timeout_s, f"{label} plan gate")
    if snap is None:
        return None
    plan = snap.get("plan") or (snap.get("approval_request") or {}).get("plan") or {}
    steps = plan.get("steps") or []
    agents_in_plan = sorted({s.get("assigned_agent") for s in steps})
    if snap.get("status") == "awaiting_approval":
        run_type = snap.get("run_type") or (snap.get("approval_request") or {}).get("run_type")
        check(run_type == "complex", f"{label}: classified complex", str(run_type))
        check(len(steps) > 0, f"{label}: plan has steps", f"{len(steps)} steps, agents={agents_in_plan}")
        delegable = [a for a in agents_in_plan if a not in {"orchestrator", "gpu_specialist", "ml_specialist", "code_specialist"}]
        check(bool(delegable), f"{label}: plan assigns delegable specialists", str(delegable), warn=True)

        edited = {
            "steps": [
                *[
                    {k: s.get(k) or ("orchestrator" if k == "assigned_agent" else "") for k in ("id", "description", "assigned_agent", "capability")}
                    for s in steps
                ],
            ],
            "requires_patch": bool(plan.get("requires_patch")),
            "requires_verification": bool(plan.get("requires_verification")),
            "specialist_count": int(plan.get("specialist_count") or 0),
        }
        extra = {"id": "smoke_note", "description": "Note dataloader settings in the report", "assigned_agent": "orchestrator", "capability": "report"}
        edited["steps"].insert(max(0, len(edited["steps"]) - 1), extra)
        code, body = api.post(
            f"/api/runs/{run_id}/plan-approval",
            {"approved": True, "approver": "smoke-test", "edited_plan": edited, "edits": [{"op": "add", "step_id": "smoke_note"}]},
        )
        check(code == 202, f"{label}: approve edited plan", f"HTTP {code} {body if code != 202 else ''}")
    else:
        record("FAIL", f"{label}: never paused for plan approval", f"status {snap.get('status')}")

    snap = wait_past_plan_revisions(api, run_id, label, timeout_s)
    if snap is None:
        return None
    if snap.get("status") == "awaiting_approval":
        final_ids = [s.get("id") for s in (snap.get("plan") or {}).get("steps") or []]
        check("smoke_note" in final_ids, f"{label}: edited plan is the executing plan", str(final_ids))
        ver = (snap.get("approval_request") or {}).get("verification") or {}
        record("INFO", f"{label}: verification before approval", f"{ver.get('status')} - {ver.get('reason')}")
        code, _ = api.post(f"/api/runs/{run_id}/approval", {"approved": True, "approver": "smoke-test", "comment": "live smoke"})
        check(code == 202, f"{label}: approve patch", f"HTTP {code}")
        snap = wait_for(api, run_id, lambda s: s.get("status") in TERMINAL, timeout_s, f"{label} finish")
        if snap is None:
            return None
    else:
        record("WARN", f"{label}: no patch approval requested", f"run ended {snap.get('status')} (recommend-only or no patch)")
    return snap


def inspect_run(api: Api, label: str, snap: dict[str, Any]) -> None:
    run_id = snap["run_id"]
    check(snap.get("status") == "completed", f"{label}: run completed", f"status={snap.get('status')} error={snap.get('error')}")
    report = snap.get("final_report") or {}
    ver = report.get("verification") or {}
    gates = ver.get("gates") or []
    record("INFO", f"{label}: verdict", f"{ver.get('status')} ({len(gates)} gates) {ver.get('reason') or ''}")
    check(bool(snap.get("plan")), f"{label}: plan persisted on run record")

    agents = snap.get("agents") or []
    agg = snap.get("agent_aggregate") or report.get("agent_aggregate") or {}
    depths = sorted({a.get("depth") for a in agents})
    check(len(agents) > 0, f"{label}: sub-agents spawned", f"{len(agents)} agents, depths={depths}", warn=True)
    if agents:
        bad_depth = [a for a in agents if int(a.get("depth") or 0) > 2]
        check(not bad_depth, f"{label}: delegation depth <= 2")
        ok = len(agg.get("results") or [])
        failed = len(agg.get("failed_agents") or [])
        record("INFO", f"{label}: aggregate", f"{ok} ok, {failed} failed, {len(agg.get('conflicts') or [])} conflicts, {len(agg.get('invalid_results') or [])} invalid")
        fabricated = [r for r in agg.get("failed_agents") or [] if r.get("findings")]
        check(not fabricated, f"{label}: failed agents contribute no findings")

    hyps = snap.get("hypotheses") or report.get("hypothesis_ledger") or []
    statuses = sorted({h.get("status") for h in hyps})
    check(len(hyps) > 0, f"{label}: hypotheses recorded", f"{len(hyps)} statuses={statuses}", warn=True)
    check(all(s in {"proposed", "confirmed", "failed", "unresolved"} for s in statuses), f"{label}: hypothesis statuses valid", str(statuses))

    code, mem = api.get(f"/api/runs/{run_id}/memory")
    if check(code == 200, f"{label}: GET run memory record", f"HTTP {code}"):
        mem = mem or {}
        record(
            "INFO",
            f"{label}: memory",
            f"retrieved={len(mem.get('memory_retrieved_ids') or [])} included={len(mem.get('memory_included_ids') or [])} "
            f"written={len(mem.get('memory_written_ids') or [])} project={mem.get('active_project')}",
        )

    code, ev = api.get(f"/api/runs/{run_id}/evidence")
    n = len((ev or {}).get("evidence") or []) if isinstance(ev, dict) else (len(ev) if isinstance(ev, list) else 0)
    check(code == 200 and n > 0, f"{label}: evidence ledger populated", f"{n} items")


def phase_second_run(api: Api, snap_b: dict[str, Any]) -> None:
    code, mem = api.get(f"/api/runs/{snap_b['run_id']}/memory")
    mem = mem or {}
    retrieved = mem.get("memory_retrieved_ids") or snap_b.get("memory_retrieved_ids") or []
    check(len(retrieved) > 0, "Run B: retrieved memory from earlier runs", f"{len(retrieved)} entries")
    influence = (mem.get("memory_influence") or snap_b.get("memory_influence") or {}).get("entries") or []
    used = [e for e in influence if e.get("influence") and e.get("influence") != "none"]
    check(bool(influence), "Run B: memory influence record present", f"{len(influence)} rows, {len(used)} with influence", warn=True)


def phase_cancel(api: Api, tools: str, timeout_s: float, repo_root: str | None) -> None:
    section("5. Cancellation")
    code, snap = api.post("/api/runs", run_payload(QUERY_A, tools, repo_root))
    if not check(code == 202, "Run C: create run", f"HTTP {code}"):
        return
    run_id = snap["run_id"]
    wait_for(api, run_id, lambda s: s.get("status") in {"running", "awaiting_approval"}, 120, "Run C start")
    time.sleep(2)
    code, body = api.post(f"/api/runs/{run_id}/cancel")
    check(code == 202, "Run C: POST cancel", f"HTTP {code} {body if code != 202 else ''}")
    started = time.monotonic()
    snap = wait_for(api, run_id, lambda s: s.get("status") in TERMINAL, min(timeout_s, 120), "Run C cancel")
    if snap:
        took = time.monotonic() - started
        check(snap.get("status") == "cancelled", "Run C: status cancelled", f"{snap.get('status')} after {took:.1f}s")
        check(not (snap.get("memory_written_ids") or []), "Run C: cancelled run learned nothing")


# -- main ------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--tools", choices=["live", "fixture"], default="live")
    parser.add_argument("--seeds", type=int, default=2, help="verification seeds for the test (default 2, faster)")
    parser.add_argument("--timeout", type=float, default=1200.0, help="per-phase timeout in seconds")
    parser.add_argument("--skip-second", action="store_true", help="skip the memory-reuse run B")
    parser.add_argument("--skip-cancel", action="store_true", help="skip the cancellation run C")
    parser.add_argument(
        "--repo-root",
        default=None,
        help="repository to investigate (default: the backend's configured repository, fixtures/repo)",
    )
    args = parser.parse_args()
    api = Api(args.base)

    try:
        code, _ = api.get("/api/settings")
    except (urllib.error.URLError, OSError) as exc:
        print(f"Backend not reachable at {args.base}: {exc}\nStart it: venv\\Scripts\\python.exe -m uvicorn app.api.main:app --port 8000")
        return 2

    started = time.monotonic()
    original = phase_settings(api, args.seeds)
    try:
        phase_memory(api)

        section("3. Run A - complex investigation")
        snap_a = run_investigation(api, "Run A", QUERY_A, args.tools, args.timeout, args.repo_root)
        if snap_a:
            inspect_run(api, "Run A", snap_a)

        if not args.skip_second:
            section("4. Run B - memory reuse")
            snap_b = run_investigation(api, "Run B", QUERY_B, args.tools, args.timeout, args.repo_root)
            if snap_b:
                inspect_run(api, "Run B", snap_b)
                phase_second_run(api, snap_b)

        if not args.skip_cancel:
            phase_cancel(api, args.tools, args.timeout, args.repo_root)
    finally:
        if original:
            section("6. Restore settings")
            code, _ = api.put("/api/settings", original)
            check(code == 200, "original settings restored", f"HTTP {code}")

    counts = {s: sum(1 for r in RESULTS if r[0] == s) for s in ("PASS", "WARN", "FAIL")}
    print(f"\n=== SUMMARY: {counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail "
          f"in {time.monotonic() - started:.0f}s ===")
    for status, name, detail in RESULTS:
        if status in {"FAIL", "WARN"}:
            print(f"  {status}: {name} -- {detail}")
    print("Open the UI (Investigations -> run -> Plan/Agents/Memory/Evidence tabs, and /memory) to see the same runs.")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
