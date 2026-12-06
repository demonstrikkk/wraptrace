"""Main graph assembly.

The graph is deliberately linear until the investigation stage, fans out for
independent diagnostics, then hands off to the debate subgraph. Repair is a
separate stage behind a human gate, never a tool the debate can call.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from app.graph.context import RunContext
from app.graph.guard import add_guarded_node
from app.graph.state import WarpTraceState
from app.nodes.apply import apply_patch
from app.nodes.approval import after_approval, approval_gate
from app.nodes.classify import classify_incident
from app.nodes.debate.graph import build_debate_graph
from app.nodes.diagnostics import gpu_diagnostics, source_inspection, training_diagnostics
from app.nodes.extract import extract_incident
from app.nodes.history import retrieve_history
from app.nodes.intake import intake
from app.nodes.logs import analyze_logs
from app.nodes.delegate import delegate_specialists
from app.nodes.patch import patch_proposal
from app.nodes.plan import (
    after_plan_gate,
    after_replan,
    after_replan_check,
    plan_gate,
    replan,
    replan_check,
)
from app.nodes.preprocess import preprocess_logs
from app.nodes.promote import promote_patch
from app.nodes.recommend import human_review, recommend
from app.nodes.report import final_report
from app.nodes.reproduce import reproduce_incident
from app.nodes.route import after_route, route_incident
from app.nodes.verify import retry_prepare, retry_router, verify

DIAGNOSTIC_NODES = [
    "retrieve_history",
    "reproduce_incident",
    "gpu_diagnostics",
    "training_diagnostics",
    "source_inspection",
    "analyze_logs",
]


def after_intake(state: WarpTraceState) -> str:
    validation = state.get("input_validation") or {}
    return "preprocess_logs" if validation.get("ok") else "final_report"


def after_recommend(state: WarpTraceState) -> str:
    return "patch_proposal" if state.get("repair_decision") == "PROPOSE_PATCH" else "final_report"


def after_patch(state: WarpTraceState) -> str:
    return "apply_patch" if (state.get("candidate_patch") or {}).get("diff") else "final_report"


def after_apply(state: WarpTraceState) -> str:
    return "verify" if state.get("applied_patch_ref") else "final_report"


def build_graph(checkpointer: Any = None):
    graph = StateGraph(WarpTraceState, context_schema=RunContext)

    add_guarded_node(graph, "intake", intake)
    add_guarded_node(graph, "preprocess_logs", preprocess_logs)
    add_guarded_node(graph, "extract_incident", extract_incident)
    add_guarded_node(graph, "classify_incident", classify_incident)
    add_guarded_node(graph, "plan_gate", plan_gate)
    add_guarded_node(graph, "route_incident", route_incident)
    add_guarded_node(graph, "retrieve_history", retrieve_history)
    add_guarded_node(graph, "reproduce_incident", reproduce_incident)
    add_guarded_node(graph, "gpu_diagnostics", gpu_diagnostics)
    add_guarded_node(graph, "training_diagnostics", training_diagnostics)
    add_guarded_node(graph, "source_inspection", source_inspection)
    add_guarded_node(graph, "analyze_logs", analyze_logs)
    graph.add_node("investigation_debate", build_debate_graph())
    add_guarded_node(graph, "delegate_specialists", delegate_specialists)
    add_guarded_node(graph, "replan_check", replan_check)
    add_guarded_node(graph, "replan", replan)
    add_guarded_node(graph, "recommend", recommend)
    add_guarded_node(graph, "human_review", human_review)
    add_guarded_node(graph, "patch_proposal", patch_proposal)
    add_guarded_node(graph, "apply_patch", apply_patch)
    add_guarded_node(graph, "verify", verify)
    add_guarded_node(graph, "approval_gate", approval_gate)
    add_guarded_node(graph, "promote_patch", promote_patch)
    add_guarded_node(graph, "retry_prepare", retry_prepare)
    add_guarded_node(graph, "final_report", final_report)

    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", after_intake, ["preprocess_logs", "final_report"])
    graph.add_edge("preprocess_logs", "extract_incident")
    graph.add_edge("extract_incident", "classify_incident")
    graph.add_edge("classify_incident", "plan_gate")
    graph.add_conditional_edges("plan_gate", after_plan_gate, ["route_incident", "final_report"])

    graph.add_conditional_edges(
        "route_incident",
        after_route,
        ["human_review", *DIAGNOSTIC_NODES],
    )
    graph.add_edge(DIAGNOSTIC_NODES, "investigation_debate")
    graph.add_edge("human_review", "final_report")

    graph.add_edge("investigation_debate", "delegate_specialists")
    graph.add_edge("delegate_specialists", "replan_check")
    graph.add_conditional_edges("replan_check", after_replan_check, ["replan", "recommend"])
    graph.add_conditional_edges("replan", after_replan, ["recommend", "final_report"])
    graph.add_conditional_edges("recommend", after_recommend, ["patch_proposal", "final_report"])
    graph.add_conditional_edges("patch_proposal", after_patch, ["apply_patch", "final_report"])
    graph.add_conditional_edges("apply_patch", after_apply, ["verify", "final_report"])
    graph.add_conditional_edges(
        "verify",
        retry_router,
        ["retry_prepare", "approval_gate", "final_report"],
    )
    graph.add_conditional_edges(
        "approval_gate",
        after_approval,
        ["promote_patch", "final_report"],
    )
    graph.add_edge("promote_patch", "final_report")
    graph.add_edge("retry_prepare", "patch_proposal")
    graph.add_edge("final_report", END)

    return graph.compile(checkpointer=checkpointer, name="warptrace")


__all__ = ["build_graph", "DIAGNOSTIC_NODES"]
