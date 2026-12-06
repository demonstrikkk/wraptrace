"""Aggregate specialist opinions and compute evidence-weighted support.

This is where "evidence-weighted, not majority-voted" becomes code. The model
supplies observation names; the ledger supplies weights; this module does the
arithmetic. An agent that shouts loudly with no evidence contributes zero.
"""

from __future__ import annotations

from typing import Any

from langgraph.runtime import Runtime

from app.graph.context import RunContext
from app.graph.state import WarpTraceState
from app.models.schemas import AgentOpinion

SUPPORT_THRESHOLD = 3


def latest_opinions(opinions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for opinion in opinions:
        agent = str(opinion.get("agent_id", ""))
        round_number = int(opinion.get("round_number", 0))
        current = latest.get(agent)
        if current is None or round_number >= int(current.get("round_number", 0)):
            latest[agent] = opinion
    return list(latest.values())


def valid_opinion_count(opinions: list[dict[str, Any]]) -> int:
    """Specialists whose latest opinion carries at least one hypothesis."""
    return sum(1 for opinion in latest_opinions(opinions) if opinion.get("hypotheses"))


def quorum_shortfall(opinions: list[dict[str, Any]], required: int) -> int:
    """How many valid specialist opinions are missing; 0 when the quorum is met."""
    return max(0, required - valid_opinion_count(opinions))


def build_support_table(opinions: list[dict[str, Any]], ctx: RunContext) -> list[dict[str, Any]]:
    table: list[dict[str, Any]] = []
    for opinion in latest_opinions(opinions):
        for hypothesis in opinion.get("hypotheses", []):
            supporting = ctx.ledger.resolve(hypothesis.get("supporting_observations", []))
            contradicting = ctx.ledger.resolve(hypothesis.get("contradicting_observations", []))
            support_weight = ctx.ledger.support_score(supporting)
            contradiction_weight = ctx.ledger.support_score(contradicting)
            table.append(
                {
                    "hypothesis_id": hypothesis.get("hypothesis_id"),
                    "agent_id": opinion.get("agent_id"),
                    "claim": hypothesis.get("claim"),
                    "confidence": hypothesis.get("confidence"),
                    "supporting_observations": hypothesis.get("supporting_observations", []),
                    "contradicting_observations": hypothesis.get("contradicting_observations", []),
                    "supporting_evidence_ids": supporting,
                    "contradicting_evidence_ids": contradicting,
                    "support_weight": support_weight,
                    "contradiction_weight": contradiction_weight,
                }
            )
    return table


def _status_for(support_weight: int, contradiction_weight: int) -> str:
    if contradiction_weight > support_weight:
        return "CONTRADICTED"
    if support_weight >= SUPPORT_THRESHOLD:
        return "SUPPORTED"
    return "UNRESOLVED"


def aggregate_opinions(state: WarpTraceState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    opinions = state.get("opinions", [])
    support_table = build_support_table(opinions, ctx)

    weights = {(entry["hypothesis_id"], entry["agent_id"]): entry for entry in support_table}

    updated: list[dict[str, Any]] = []
    for opinion in opinions:
        payload = dict(opinion)
        new_hypotheses = []
        for hypothesis in payload.get("hypotheses", []):
            entry = weights.get((hypothesis.get("hypothesis_id"), payload.get("agent_id")), {})
            new_hypotheses.append(
                {
                    **hypothesis,
                    "supporting_evidence_ids": entry.get("supporting_evidence_ids", []),
                    "contradicting_evidence_ids": entry.get("contradicting_evidence_ids", []),
                    "status": _status_for(
                        int(entry.get("support_weight", 0)),
                        int(entry.get("contradiction_weight", 0)),
                    ),
                }
            )
        payload["hypotheses"] = new_hypotheses
        updated.append(payload)

    dissent: list[dict[str, Any]] = []
    resolved = {
        str(response.get("critique_id"))
        for response in state.get("critique_responses", [])
        if response.get("response") == "ACCEPT"
    }
    for critique in state.get("critiques", []):
        if critique.get("stance") == "DISPUTES" and str(critique.get("critique_id")) not in resolved:
            dissent.append(
                {
                    "agent_id": critique.get("agent_id"),
                    "target_hypothesis_id": critique.get("target_hypothesis_id"),
                    "reason": critique.get("reason"),
                    "evidence_ids": critique.get("evidence_ids", []),
                    "evidence_weight": critique.get("evidence_weight", 0),
                    "critique_id": critique.get("critique_id"),
                }
            )

    for opinion in latest_opinions(opinions):
        for critique in opinion.get("critique_of_others", []):
            if critique.get("stance") == "DISPUTES":
                dissent.append(
                    {
                        "agent_id": opinion.get("agent_id"),
                        "target_hypothesis_id": critique.get("target_hypothesis_id"),
                        "reason": critique.get("reason"),
                        "evidence_ids": critique.get("evidence_ids", []),
                    }
                )

    for entry in support_table:
        if entry["contradiction_weight"] > entry["support_weight"]:
            dissent.append(
                {
                    "agent_id": entry["agent_id"],
                    "target_hypothesis_id": entry["hypothesis_id"],
                    "reason": "contradicting evidence outweighs supporting evidence",
                    "evidence_ids": entry["contradicting_evidence_ids"],
                }
            )

    ctx.emit(
        "aggregate_opinions",
        f"{len(support_table)} hypotheses, {len(dissent)} dissent item(s)",
        supported=sum(1 for e in support_table if e["support_weight"] >= SUPPORT_THRESHOLD),
    )

    return {
        "opinions": updated,
        "dissent": dissent,
        "current_node": "aggregate_opinions",
    }


def parse_opinion(raw: dict[str, Any]) -> AgentOpinion:
    return AgentOpinion.model_validate(raw)


__all__ = [
    "aggregate_opinions",
    "build_support_table",
    "latest_opinions",
    "parse_opinion",
    "quorum_shortfall",
    "valid_opinion_count",
    "SUPPORT_THRESHOLD",
]
