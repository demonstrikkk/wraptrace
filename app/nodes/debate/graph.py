"""The investigation debate subgraph.

Shape:

    debate_entry ──Send×3──► gpu / ml / code specialists
                                   │
                            aggregate_opinions
                                   │
                    round < max ───┴──► increment_round
                                   │          │
                                   │   cross_agent_critique
                                   │          │
                                   │   specialist_response
                                   │          │
                                   │   aggregate_opinions
                                   │
                            consensus_round ◄── (round = max)
                                   │
                            decide_next
                             ├─ experiment ──► run_experiment ──► consensus_round
                             ├─ forge ───────► toolforge ───────► consensus_round
                             └─ exit ────────► debate_exit ─────► END

The Toolforge branch is a real subgraph: proposal, build, static validation,
sandbox execution, registration and evidence. A rejection anywhere in the chain
is recorded as evidence and the debate continues with what actually happened.
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.guard import add_guarded_node
from app.graph.state import WarpTraceState
from app.nodes.debate.aggregate import aggregate_opinions
from app.nodes.debate.consensus import (
    after_aggregate,
    consensus_round,
    debate_entry,
    debate_exit,
    decide_next,
    fan_out,
    increment_round,
    run_experiment,
)
from app.nodes.debate.specialist import run_critique, run_response, run_specialist
from app.toolforge.graph import build_toolforge_graph


def after_increment(state: WarpTraceState, runtime: Runtime[RunContext]) -> Any:
    if state.get("debate_exit_reason"):
        return "consensus_round"
    return "cross_agent_critique"


def build_debate_graph():
    graph = StateGraph(WarpTraceState, context_schema=RunContext)

    add_guarded_node(graph, "debate_entry", debate_entry)
    add_guarded_node(graph, "gpu_specialist", run_specialist)
    add_guarded_node(graph, "ml_specialist", run_specialist)
    add_guarded_node(graph, "code_specialist", run_specialist)
    add_guarded_node(graph, "aggregate_opinions", aggregate_opinions)
    add_guarded_node(graph, "increment_round", increment_round)
    add_guarded_node(graph, "cross_agent_critique", run_critique)
    add_guarded_node(graph, "specialist_response", run_response)
    add_guarded_node(graph, "consensus_round", consensus_round)
    add_guarded_node(graph, "run_experiment", run_experiment)
    graph.add_node("toolforge", build_toolforge_graph())
    add_guarded_node(graph, "debate_exit", debate_exit)

    graph.add_edge(START, "debate_entry")
    graph.add_conditional_edges(
        "debate_entry",
        fan_out,
        ["gpu_specialist", "ml_specialist", "code_specialist"],
    )
    graph.add_edge(
        ["gpu_specialist", "ml_specialist", "code_specialist"],
        "aggregate_opinions",
    )
    graph.add_conditional_edges(
        "aggregate_opinions",
        after_aggregate,
        ["increment_round", "consensus_round"],
    )
    graph.add_conditional_edges(
        "increment_round",
        after_increment,
        ["cross_agent_critique", "consensus_round"],
    )
    graph.add_edge("cross_agent_critique", "specialist_response")
    graph.add_edge("specialist_response", "aggregate_opinions")
    graph.add_conditional_edges(
        "consensus_round",
        decide_next,
        {
            "run_experiment": "run_experiment",
            "toolforge": "toolforge",
            "debate_exit": "debate_exit",
        },
    )
    graph.add_edge("run_experiment", "consensus_round")
    graph.add_edge("toolforge", "consensus_round")
    graph.add_edge("debate_exit", END)

    return graph.compile(name="warptrace-debate")


__all__ = ["build_debate_graph"]
