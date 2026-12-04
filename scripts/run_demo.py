"""Run the throughput-regression demo end to end.

Fixture mode is selected by the dummy credentials in ``.env``. The same script
works against live providers once real credentials and ``WARPTRACE_TOOLS=live``
are configured; nothing below branches on mode.

Usage:
    python scripts/run_demo.py [--reject] [--no-approval]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from git import Repo  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402

from app.config.settings import Settings  # noqa: E402
from app.demo_repo import ensure_demo_history, write_incident_shas  # noqa: E402
from app.evidence.patch_lifecycle import PatchLifecycleStore  # noqa: E402
from app.runtime import RunRequest, build_runtime, initial_state, run_config  # noqa: E402

INCIDENT = ROOT / "fixtures" / "incidents" / "throughput-regression.json"


def _reset_demo_run(settings: Settings, run_id: str) -> None:
    run_dir = settings.artifact_root / run_id
    if run_dir.is_dir():
        shutil.rmtree(run_dir)
    PatchLifecycleStore(settings.artifact_root / "patch_lifecycle.sqlite3").reset_run(run_id)


def _print_events(context, seen: int) -> int:
    for event in context.emitted_events[seen:]:
        node = event.get("node", "?")
        message = event.get("message", "")
        print(f"  [{node}] {message}")
    return len(context.emitted_events)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the WarpTrace demo incident")
    parser.add_argument("--reject", action="store_true", help="reject the patch at the approval gate")
    parser.add_argument(
        "--no-approval",
        action="store_true",
        help="disable the human gate (not a production setting)",
    )
    parser.add_argument(
        "--tools",
        choices=["fixture", "live"],
        default=None,
        help="override WARPTRACE_TOOLS for this run",
    )
    args = parser.parse_args()

    settings = Settings()
    updates: dict[str, object] = {}
    if args.no_approval:
        updates["approval_required"] = False
    if args.tools:
        updates["warptrace_tools"] = args.tools
    if updates:
        settings = settings.model_copy(update=updates)

    demo_repo = ROOT / "fixtures" / "repo"
    base, target = ensure_demo_history(demo_repo, ROOT / "fixtures" / "repo_src")
    Repo(demo_repo).git.reset("--hard", target)
    write_incident_shas(INCIDENT, base, target)

    payload = json.loads(INCIDENT.read_text(encoding="utf-8"))
    request = RunRequest.from_incident(payload, settings)
    _reset_demo_run(settings, request.run_id)

    graph, context = build_runtime(settings, request, checkpointer=InMemorySaver())
    config = run_config(request.run_id)

    print(f"run {request.run_id} | modes {context.modes.as_dict()}")
    result = graph.invoke(initial_state(request), config=config, context=context)
    seen = _print_events(context, 0)

    if "__interrupt__" in result:
        interrupts = result["__interrupt__"]
        request_payload = interrupts[0].value if interrupts else {}
        print("\nHUMAN APPROVAL REQUIRED")
        print(request_payload.get("diff", "(no diff)"))
        decision = {
            "approved": not args.reject,
            "approver": "demo-operator",
            "comment": "demo run",
        }
        print(f"\ndecision: {decision}")
        result = graph.invoke(Command(resume=decision), config=config, context=context)
        seen = _print_events(context, seen)

    report = result.get("final_report") or {}
    print("\nRESULT")
    print(f"  status: {report.get('status')}")
    print(f"  run_mode: {report.get('run_mode')}")
    print(f"  consensus: {(report.get('diagnosis') or {}).get('consensus_status')}")
    print(f"  verdict: {(report.get('verification') or {}).get('status')}")
    print(f"  reason: {(report.get('verification') or {}).get('reason')}")
    for gate in (report.get("verification") or {}).get("gates", []):
        print(
            f"  gate {gate['gate']}: {'pass' if gate['passed'] else 'fail'} "
            f"[{gate['source_mode']}] {gate.get('detail', '')}"
        )
    print(f"  evidence items: {len(report.get('evidence', []))}")
    print(f"  artifact: {report.get('artifact_path')}")

    errors = result.get("errors") or []
    if errors:
        print("\nERRORS")
        for error in errors:
            print(f"  {error}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
