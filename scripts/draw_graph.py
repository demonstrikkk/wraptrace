"""Render the WarpTrace pipeline diagram from the compiled graph.

The topology is declared as explicit node and edge sets. ``render`` refuses to
draw an edge that is not declared, and refuses to finish unless every declared
edge was drawn, so the picture cannot quietly diverge from the code. The
conformance test (``tests/test_diagram_conformance.py``) compares those sets
with ``build_graph().get_graph()`` and ``build_debate_graph().get_graph()``.

Node badges are diagram labels, not the plan's section numbers; the compiled
graph and the conformance test are authoritative.

Usage:
    python scripts/draw_graph.py [--out docs/graph.png]
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]

W, H = 2300, 2280
S = 2  # supersample factor

BG = "#f6f7f9"
PANEL = "#ffffff"
PANEL_BORDER = "#ced4da"
TEXT = "#212529"
MUTED = "#5c677d"
EDGE = "#697586"
EARLY = "#9aa3af"

FONT_DIR = Path("C:/Windows/Fonts")
FONTS = {
    "ui": FONT_DIR / "segoeui.ttf",
    "ui_bold": FONT_DIR / "segoeuib.ttf",
    "mono": FONT_DIR / "consola.ttf",
    "mono_bold": FONT_DIR / "consolab.ttf",
}

KIND = {
    "ingress": ("#e8f0fe", "#4c6ef5"),
    "sie": ("#e6fcf5", "#0ca678"),
    "route": ("#fff4e6", "#f08c00"),
    "diag": ("#f3f0ff", "#7048e8"),
    "debate": ("#fff0f6", "#d6336c"),
    "patch": ("#fff9db", "#f59f00"),
    "verify": ("#e7f5ff", "#1c7ed6"),
    "report": ("#f1f3f5", "#495057"),
    "human": ("#ffefef", "#e03131"),
    "plan": ("#e7f5ff", "#1971c2"),
}

# ---------------------------------------------------------------------------
# Declared topology. These are the only edges that may be drawn.
# ---------------------------------------------------------------------------

MAIN_EDGES: set[tuple[str, str]] = {
    ("start", "intake"),
    ("intake", "preprocess_logs"),
    ("intake", "final_report"),
    ("preprocess_logs", "extract_incident"),
    ("extract_incident", "classify_incident"),
    ("classify_incident", "plan_gate"),
    ("plan_gate", "route_incident"),
    ("plan_gate", "final_report"),
    ("route_incident", "retrieve_history"),
    ("route_incident", "reproduce_incident"),
    ("route_incident", "gpu_diagnostics"),
    ("route_incident", "training_diagnostics"),
    ("route_incident", "source_inspection"),
    ("route_incident", "analyze_logs"),
    ("route_incident", "human_review"),
    ("retrieve_history", "investigation_debate"),
    ("reproduce_incident", "investigation_debate"),
    ("gpu_diagnostics", "investigation_debate"),
    ("training_diagnostics", "investigation_debate"),
    ("source_inspection", "investigation_debate"),
    ("analyze_logs", "investigation_debate"),
    ("human_review", "final_report"),
    ("investigation_debate", "delegate_specialists"),
    ("delegate_specialists", "replan_check"),
    ("replan_check", "recommend"),
    ("replan_check", "replan"),
    ("replan", "recommend"),
    ("replan", "final_report"),
    ("recommend", "patch_proposal"),
    ("recommend", "final_report"),
    ("patch_proposal", "apply_patch"),
    ("patch_proposal", "final_report"),
    ("apply_patch", "verify"),
    ("apply_patch", "final_report"),
    ("verify", "retry_prepare"),
    ("verify", "approval_gate"),
    ("verify", "final_report"),
    ("approval_gate", "promote_patch"),
    ("approval_gate", "final_report"),
    ("promote_patch", "final_report"),
    ("retry_prepare", "patch_proposal"),
    ("final_report", "end"),
}

DEBATE_EDGES: set[tuple[str, str]] = {
    ("d_start", "debate_entry"),
    ("debate_entry", "gpu_specialist"),
    ("debate_entry", "ml_specialist"),
    ("debate_entry", "code_specialist"),
    ("gpu_specialist", "aggregate_opinions"),
    ("ml_specialist", "aggregate_opinions"),
    ("code_specialist", "aggregate_opinions"),
    ("aggregate_opinions", "increment_round"),
    ("aggregate_opinions", "consensus_round"),
    ("increment_round", "cross_agent_critique"),
    ("increment_round", "consensus_round"),
    ("cross_agent_critique", "specialist_response"),
    ("specialist_response", "aggregate_opinions"),
    ("consensus_round", "run_experiment"),
    ("consensus_round", "toolforge"),
    ("consensus_round", "debate_exit"),
    ("run_experiment", "consensus_round"),
    ("toolforge", "consensus_round"),
    ("debate_exit", "d_end"),
}

MAIN_NODE_KEYS = {
    "start",
    "intake",
    "preprocess_logs",
    "extract_incident",
    "classify_incident",
    "plan_gate",
    "route_incident",
    "retrieve_history",
    "reproduce_incident",
    "gpu_diagnostics",
    "training_diagnostics",
    "source_inspection",
    "analyze_logs",
    "investigation_debate",
    "delegate_specialists",
    "replan_check",
    "replan",
    "recommend",
    "human_review",
    "patch_proposal",
    "apply_patch",
    "verify",
    "approval_gate",
    "promote_patch",
    "retry_prepare",
    "final_report",
    "end",
}

DEBATE_NODE_KEYS = {
    "d_start",
    "debate_entry",
    "gpu_specialist",
    "ml_specialist",
    "code_specialist",
    "aggregate_opinions",
    "increment_round",
    "cross_agent_critique",
    "specialist_response",
    "consensus_round",
    "run_experiment",
    "toolforge",
    "debate_exit",
    "d_end",
}

# ---------------------------------------------------------------------------
# Drawing primitives
# ---------------------------------------------------------------------------

_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
_drawn: set[tuple[str, str]] = set()


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    key = (name, size)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(str(FONTS[name]), size * S)
    return _font_cache[key]


def sx(v: float) -> int:
    return int(round(v * S))


def sy(v: float) -> int:
    return int(round(v * S))


@dataclass
class Node:
    key: str
    x: float
    y: float
    w: float
    h: float
    title: str
    subtitle: str = ""
    kind: str = "report"
    shape: str = "box"  # box | diamond | double
    badge: str | None = None
    subtitle_lines: list[str] = field(default_factory=list)


@dataclass
class Route:
    src: str
    dst: str
    points: list[tuple[float, float]]
    label: str = ""
    label_pos: tuple[float, float] | None = None
    label_size: int = 13
    label_anchor: str = "mm"
    dashed: bool = False
    arrow: bool = True


class Canvas:
    def __init__(self) -> None:
        self.img = Image.new("RGB", (W * S, H * S), BG)
        self.d = ImageDraw.Draw(self.img)

    def rrect(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        radius: float,
        fill: str,
        outline: str,
        width: float = 1.8,
    ) -> None:
        self.d.rounded_rectangle(
            [sx(x0), sy(y0), sx(x1), sy(y1)],
            radius=radius * S,
            fill=fill,
            outline=outline,
            width=max(1, int(width * S)),
        )

    def text(
        self,
        x: float,
        y: float,
        s: str,
        f: ImageFont.FreeTypeFont,
        fill: str = TEXT,
        anchor: str = "mm",
    ) -> None:
        self.d.text((sx(x), sy(y)), s, font=f, fill=fill, anchor=anchor)

    def fit_text(
        self,
        x: float,
        y: float,
        s: str,
        name: str,
        size: int,
        max_width: float,
        fill: str = TEXT,
        anchor: str = "mm",
    ) -> None:
        current = size
        while current > 9:
            f = font(name, current)
            if self.d.textlength(s, font=f) / S <= max_width:
                break
            current -= 1
        self.text(x, y, s, font(name, current), fill, anchor)

    def dot(self, x: float, y: float, radius: float, fill: str) -> None:
        self.d.ellipse(
            [sx(x - radius), sy(y - radius), sx(x + radius), sy(y + radius)],
            fill=fill,
        )

    def _dash(self, a: tuple[float, float], b: tuple[float, float], color: str, width: float) -> None:
        length = math.dist(a, b)
        if length == 0:
            return
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        step, gap = 9.0, 6.0
        pos = 0.0
        while pos < length:
            end = min(pos + step, length)
            self.d.line(
                [
                    sx(a[0] + ux * pos),
                    sy(a[1] + uy * pos),
                    sx(a[0] + ux * end),
                    sy(a[1] + uy * end),
                ],
                fill=color,
                width=max(1, int(width * S)),
            )
            pos += step + gap

    def polyline(
        self,
        points: list[tuple[float, float]],
        color: str = EDGE,
        width: float = 2.1,
        dashed: bool = False,
        arrow: bool = True,
    ) -> None:
        for a, b in zip(points, points[1:], strict=False):
            if dashed:
                self._dash(a, b, color, width)
            else:
                self.d.line(
                    [sx(a[0]), sy(a[1]), sx(b[0]), sy(b[1])],
                    fill=color,
                    width=max(1, int(width * S)),
                )
        for point in points[1:-1]:
            self.dot(point[0], point[1], width * 0.85, color)
        if arrow:
            self._arrow(points[-2], points[-1], color, width)

    def _arrow(
        self,
        a: tuple[float, float],
        b: tuple[float, float],
        color: str,
        width: float,
    ) -> None:
        angle = math.atan2(b[1] - a[1], b[0] - a[0])
        length, half = 11.0, 5.2
        bx, by = b[0] - length * math.cos(angle), b[1] - length * math.sin(angle)
        px, py = -math.sin(angle), math.cos(angle)
        self.d.polygon(
            [
                (sx(b[0]), sy(b[1])),
                (sx(bx + px * half), sy(by + py * half)),
                (sx(bx - px * half), sy(by - py * half)),
            ],
            fill=color,
        )

    def label(
        self,
        x: float,
        y: float,
        s: str,
        size: int = 13,
        fill: str = MUTED,
        bg: str = PANEL,
        anchor: str = "mm",
    ) -> None:
        f = font("ui", size)
        bbox = self.d.textbbox((sx(x), sy(y)), s, font=f, anchor=anchor)
        pad = 4
        self.d.rounded_rectangle(
            [bbox[0] - pad * S, bbox[1] - 2 * S, bbox[2] + pad * S, bbox[3] + 2 * S],
            radius=3 * S,
            fill=bg,
        )
        self.text(x, y, s, f, fill, anchor)

    def panel(self, x0: float, y0: float, x1: float, y1: float, title: str, subtitle: str) -> None:
        self.rrect(x0, y0, x1, y1, 14, PANEL, PANEL_BORDER, 1.6)
        self.text(x0 + 24, y0 + 26, title, font("ui_bold", 20), TEXT, "lm")
        self.text(x0 + 24, y0 + 52, subtitle, font("ui", 13), MUTED, "lm")

    def node(self, n: Node) -> None:
        fill, border = KIND[n.kind]
        x0, y0, x1, y1 = n.x - n.w / 2, n.y - n.h / 2, n.x + n.w / 2, n.y + n.h / 2

        if n.shape == "diamond":
            self.d.polygon(
                [
                    (sx(n.x), sy(y0)),
                    (sx(x1), sy(n.y)),
                    (sx(n.x), sy(y1)),
                    (sx(x0), sy(n.y)),
                ],
                fill=fill,
                outline=border,
                width=max(1, int(1.8 * S)),
            )
        else:
            self.rrect(x0, y0, x1, y1, 11, fill, border, 1.8)
            if n.shape == "double":
                self.rrect(x0 + 5, y0 + 5, x1 - 5, y1 - 5, 7, fill, border, 1.2)

        title_y = n.y - 10 if n.subtitle else n.y
        self.fit_text(n.x, title_y, n.title, "mono_bold", 15, n.w - 16, TEXT)

        if n.subtitle:
            lines = n.subtitle_lines or [n.subtitle]
            for index, line in enumerate(lines):
                self.fit_text(n.x, n.y + 12 + index * 15, line, "ui", 12, n.w - 14, MUTED)

        if n.badge:
            bw, bh = 38, 20
            self.rrect(x0 + 8, y0 - bh / 2, x0 + 8 + bw, y0 + bh / 2, 5, border, border, 1)
            self.text(x0 + 8 + bw / 2, y0, n.badge, font("mono_bold", 10), "#ffffff")


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

NODES: dict[str, Node] = {}


def add_node(n: Node) -> None:
    NODES[n.key] = n


def anchor(key: str, side: str) -> tuple[float, float]:
    n = NODES[key]
    return {
        "top": (n.x, n.y - n.h / 2),
        "bottom": (n.x, n.y + n.h / 2),
        "left": (n.x - n.w / 2, n.y),
        "right": (n.x + n.w / 2, n.y),
    }[side]


def build_layout() -> None:
    add_node(Node("start", 540, 170, 0, 0, ""))
    add_node(
        Node("intake", 540, 235, 300, 64, "intake", "validate + normalize incident", "ingress", badge="N01")
    )
    add_node(
        Node(
            "preprocess_logs",
            540,
            335,
            300,
            64,
            "preprocess_logs",
            "redact secrets, keys, paths",
            "sie",
            badge="N02",
        )
    )
    add_node(
        Node(
            "extract_incident",
            540,
            435,
            300,
            64,
            "extract_incident",
            "SIE extraction: entities + fields",
            "sie",
            badge="N03",
        )
    )
    add_node(
        Node(
            "classify_incident",
            540,
            535,
            300,
            64,
            "classify_incident",
            "SIE classification: incident class",
            "sie",
            badge="N04",
        )
    )
    add_node(
        Node(
            "plan_gate",
            540,
            615,
            300,
            64,
            "plan_gate",
            "adaptive plan · human gate if complex",
            "plan",
            badge="N04b",
        )
    )
    add_node(
        Node(
            "route_incident", 540, 715, 200, 90, "route_incident", "scope + class", "route", "diamond", "N05"
        )
    )

    diagnostics = [
        ("retrieve_history", 108, "N06", "SIE embed + rerank"),
        ("reproduce_incident", 278, "N07", "benchmark + baseline"),
        ("gpu_diagnostics", 448, "N08", "telemetry + profile"),
        ("training_diagnostics", 618, "N09", "metrics + NaN scan"),
        ("source_inspection", 788, "N10", "git diff + config"),
        ("analyze_logs", 958, "N10b", "burst logs + groups"),
    ]
    for key, x, badge, line in diagnostics:
        add_node(Node(key, x, 880, 148, 80, key, "", "diag", badge=badge, subtitle_lines=[line]))

    add_node(
        Node(
            "investigation_debate",
            540,
            1030,
            340,
            86,
            "investigation_debate",
            "3 specialists · 2 rounds · consensus",
            "debate",
            "double",
            "N11",
        )
    )
    add_node(
        Node(
            "delegate_specialists",
            540,
            1150,
            300,
            64,
            "delegate_specialists",
            "bounded sub-agents for plan steps",
            "debate",
            badge="N11a",
        )
    )
    add_node(
        Node(
            "replan_check",
            540,
            1250,
            300,
            64,
            "replan_check",
            "replan only when the reason is set",
            "plan",
            badge="N11b",
        )
    )
    add_node(
        Node(
            "recommend",
            540,
            1360,
            300,
            64,
            "recommend",
            "support floor + contradictions",
            "patch",
            badge="N12",
        )
    )
    add_node(
        Node(
            "patch_proposal",
            540,
            1460,
            300,
            64,
            "patch_proposal",
            "minimal diff, existing files only",
            "patch",
            badge="N13",
        )
    )
    add_node(
        Node(
            "apply_patch",
            540,
            1575,
            300,
            64,
            "apply_patch",
            "strict apply to isolated copy",
            "patch",
            badge="N14",
        )
    )
    add_node(
        Node(
            "verify",
            540,
            1690,
            340,
            76,
            "verify",
            "build · correctness · quality · performance",
            "verify",
            badge="N15",
        )
    )
    add_node(
        Node(
            "approval_gate",
            540,
            1805,
            210,
            90,
            "approval_gate",
            "human approve / reject",
            "human",
            "diamond",
            "N16",
        )
    )
    add_node(
        Node(
            "promote_patch",
            540,
            1920,
            300,
            64,
            "promote_patch",
            "revalidate + promote to repo",
            "human",
            badge="N17",
        )
    )
    add_node(
        Node(
            "retry_prepare",
            870,
            1690,
            170,
            64,
            "retry_prepare",
            "retry_router → repair",
            "verify",
            badge="N18",
        )
    )
    add_node(
        Node(
            "final_report",
            540,
            2035,
            300,
            70,
            "final_report",
            "verdict + evidence + receipts",
            "report",
            badge="N19",
        )
    )
    add_node(Node("end", 540, 2125, 0, 0, ""))
    add_node(Node("human_review", 880, 715, 180, 70, "human_review", "needs human", "human", badge="N05b"))
    add_node(
        Node("replan", 880, 1360, 180, 70, "replan", "revise plan · re-gate", "plan", badge="N11c")
    )

    # --- debate subgraph ----------------------------------------------
    add_node(Node("d_start", 1690, 150, 0, 0, ""))
    add_node(
        Node(
            "debate_entry", 1690, 205, 300, 64, "debate_entry", "load evidence + specialist briefs", "debate"
        )
    )
    for key, x, line in [
        ("gpu_specialist", 1380, "GPU + telemetry tools"),
        ("ml_specialist", 1690, "training + metrics tools"),
        ("code_specialist", 2000, "git + source tools"),
    ]:
        add_node(Node(key, x, 330, 230, 76, key, line, "debate"))
    add_node(
        Node(
            "aggregate_opinions",
            1690,
            455,
            320,
            64,
            "aggregate_opinions",
            "normalize claims + citations",
            "debate",
        )
    )
    add_node(Node("increment_round", 1690, 565, 270, 60, "increment_round", "round += 1", "debate"))
    add_node(
        Node(
            "cross_agent_critique",
            1690,
            675,
            330,
            64,
            "cross_agent_critique",
            "each agent reviews the other two",
            "debate",
        )
    )
    add_node(
        Node(
            "specialist_response",
            1690,
            785,
            330,
            64,
            "specialist_response",
            "answer critiques, revise hypotheses",
            "debate",
        )
    )
    add_node(
        Node(
            "consensus_round",
            1690,
            900,
            360,
            78,
            "consensus_round",
            "support floor · contradictions · dissent",
            "debate",
        )
    )
    add_node(
        Node("run_experiment", 1330, 1070, 260, 76, "run_experiment", "config override benchmark", "debate")
    )
    add_node(
        Node(
            "toolforge",
            1690,
            1070,
            260,
            76,
            "toolforge",
            "build · validate · sandbox · register",
            "debate",
        )
    )
    add_node(Node("debate_exit", 2030, 1070, 230, 76, "debate_exit", "preserve dissent", "debate"))
    add_node(Node("d_end", 2030, 1190, 0, 0, ""))


# ---------------------------------------------------------------------------
# Routes (geometry only; membership is checked against the declared topology)
# ---------------------------------------------------------------------------


def edge(
    c: Canvas,
    group: str,
    src: str,
    dst: str,
    points: list[tuple[float, float]],
    *,
    dashed: bool = False,
    arrow: bool = True,
) -> None:
    declared = MAIN_EDGES if group == "main" else DEBATE_EDGES
    if (src, dst) not in declared:
        raise AssertionError(f"refusing to draw undeclared edge {src} -> {dst}")
    _drawn.add((src, dst))
    c.polyline(points, dashed=dashed, arrow=arrow)


def draw_routes(c: Canvas, group: str, routes: list[Route]) -> None:
    for route in routes:
        edge(c, group, route.src, route.dst, route.points, dashed=route.dashed, arrow=route.arrow)
        if route.label and route.label_pos:
            c.label(
                route.label_pos[0],
                route.label_pos[1],
                route.label,
                route.label_size,
                anchor=route.label_anchor,
            )


def main_routes() -> list[Route]:
    routes = [
        Route("start", "intake", [(540, 177), anchor("intake", "top")]),
        Route(
            "intake",
            "preprocess_logs",
            [anchor("intake", "bottom"), anchor("preprocess_logs", "top")],
            "valid",
            (600, 285),
        ),
        Route(
            "intake",
            "final_report",
            [anchor("intake", "left"), (70, 235)],
            "invalid input",
            (230, 221),
            dashed=True,
            arrow=False,
        ),
        Route(
            "preprocess_logs",
            "extract_incident",
            [anchor("preprocess_logs", "bottom"), anchor("extract_incident", "top")],
        ),
        Route(
            "extract_incident",
            "classify_incident",
            [anchor("extract_incident", "bottom"), anchor("classify_incident", "top")],
        ),
        Route(
            "classify_incident",
            "plan_gate",
            [anchor("classify_incident", "bottom"), anchor("plan_gate", "top")],
        ),
        Route(
            "plan_gate",
            "route_incident",
            [anchor("plan_gate", "bottom"), anchor("route_incident", "top")],
            "plan approved",
            (600, 666),
            label_size=12,
        ),
        Route(
            "plan_gate",
            "final_report",
            [anchor("plan_gate", "left"), (70, 615)],
            "plan rejected",
            (230, 601),
            dashed=True,
            arrow=False,
        ),
    ]

    diagnostics = [
        ("retrieve_history", 108),
        ("reproduce_incident", 278),
        ("gpu_diagnostics", 448),
        ("training_diagnostics", 618),
        ("source_inspection", 788),
        ("analyze_logs", 958),
    ]
    for index, (key, x) in enumerate(diagnostics):
        routes.append(
            Route(
                "route_incident",
                key,
                [anchor("route_incident", "bottom"), (540, 805), (x, 805), (x, 840)],
                "fan-out · all six" if index == 0 else "",
                (760, 791) if index == 0 else None,
            )
        )

    joins = [
        ("retrieve_history", 108, 400),
        ("reproduce_incident", 278, 456),
        ("gpu_diagnostics", 448, 512),
        ("training_diagnostics", 618, 568),
        ("source_inspection", 788, 624),
        ("analyze_logs", 958, 680),
    ]
    for index, (key, x, entry) in enumerate(joins):
        routes.append(
            Route(
                key,
                "investigation_debate",
                [(x, 920), (x, 960), (entry, 960), (entry, 987)],
                "join" if index == 0 else "",
                (760, 946) if index == 0 else None,
            )
        )

    routes += [
        Route(
            "investigation_debate",
            "delegate_specialists",
            [anchor("investigation_debate", "bottom"), anchor("delegate_specialists", "top")],
            "bounded delegation",
            (690, 1102),
            label_size=12,
        ),
        Route(
            "delegate_specialists",
            "replan_check",
            [anchor("delegate_specialists", "bottom"), anchor("replan_check", "top")],
        ),
        Route(
            "replan_check",
            "recommend",
            [anchor("replan_check", "bottom"), anchor("recommend", "top")],
            "no replan",
            (612, 1310),
            label_size=11,
        ),
        Route(
            "replan_check",
            "replan",
            [anchor("replan_check", "right"), (740, 1250), (740, 1360), anchor("replan", "left")],
            "replan reason",
            (748, 1236),
            label_size=11,
        ),
        Route(
            "replan",
            "recommend",
            [anchor("replan", "left"), anchor("recommend", "right")],
            "revised plan",
            (748, 1346),
            label_size=11,
        ),
        Route(
            "replan",
            "final_report",
            [anchor("replan", "right"), (1000, 1360), (1000, 2035), anchor("final_report", "right")],
            "report only",
            (1008, 1346),
            label_size=11,
            dashed=True,
            arrow=True,
        ),
        Route(
            "recommend",
            "patch_proposal",
            [anchor("recommend", "bottom"), anchor("patch_proposal", "top")],
            "PROPOSE_PATCH",
            (690, 1409),
        ),
        Route(
            "recommend",
            "final_report",
            [anchor("recommend", "left"), (70, 1360)],
            "NEEDS_HUMAN",
            (225, 1346),
            dashed=True,
            arrow=False,
        ),
        Route(
            "patch_proposal",
            "apply_patch",
            [anchor("patch_proposal", "bottom"), anchor("apply_patch", "top")],
            "diff ready",
            (612, 1533),
        ),
        Route(
            "patch_proposal",
            "final_report",
            [anchor("patch_proposal", "left"), (70, 1460)],
            "no diff",
            (230, 1446),
            dashed=True,
            arrow=False,
        ),
        Route(
            "apply_patch",
            "verify",
            [anchor("apply_patch", "bottom"), anchor("verify", "top")],
            "applied",
            (612, 1643),
        ),
        Route(
            "apply_patch",
            "final_report",
            [anchor("apply_patch", "left"), (70, 1575)],
            "apply failed",
            (230, 1561),
            dashed=True,
            arrow=False,
        ),
        Route(
            "verify",
            "retry_prepare",
            [anchor("verify", "right"), anchor("retry_prepare", "left")],
            "gate failed",
            (748, 1672),
            label_size=12,
        ),
        Route(
            "verify",
            "approval_gate",
            [anchor("verify", "bottom"), anchor("approval_gate", "top")],
            "PASS / INCONCLUSIVE",
            (618, 1751),
            label_size=11,
        ),
        Route(
            "verify",
            "final_report",
            [anchor("verify", "left"), (70, 1690)],
            "budget exhausted",
            (215, 1676),
            dashed=True,
            arrow=False,
        ),
        Route(
            "approval_gate",
            "promote_patch",
            [anchor("approval_gate", "bottom"), anchor("promote_patch", "top")],
            "approved + PASS",
            (618, 1873),
            label_size=12,
        ),
        Route(
            "approval_gate",
            "final_report",
            [anchor("approval_gate", "left"), (70, 1805)],
            "rejected / inconclusive",
            (250, 1791),
            dashed=True,
            arrow=False,
        ),
        Route(
            "promote_patch",
            "final_report",
            [anchor("promote_patch", "bottom"), anchor("final_report", "top")],
            "promoted / failed",
            (618, 1975),
            label_size=12,
        ),
        Route(
            "retry_prepare",
            "patch_proposal",
            [anchor("retry_prepare", "top"), (870, 1460), anchor("patch_proposal", "right")],
            "retry ≤ 2",
            (806, 1442),
            label_size=12,
        ),
        Route(
            "route_incident",
            "human_review",
            [anchor("route_incident", "right"), anchor("human_review", "left")],
            "needs human",
            (712, 699),
            label_size=12,
        ),
        Route(
            "human_review",
            "final_report",
            [anchor("human_review", "right"), (1065, 715), (1065, 2035), anchor("final_report", "right")],
            "report only",
            (1057, 776),
            label_size=12,
            label_anchor="rm",
        ),
        Route("final_report", "end", [anchor("final_report", "bottom"), (540, 2118)]),
    ]
    return routes


def debate_routes() -> list[Route]:
    routes = [Route("d_start", "debate_entry", [(1690, 157), anchor("debate_entry", "top")])]

    for index, x in enumerate((1380, 1690, 2000)):
        routes.append(
            Route(
                "debate_entry",
                {1380: "gpu_specialist", 1690: "ml_specialist", 2000: "code_specialist"}[x],
                [anchor("debate_entry", "bottom"), (1690, 265), (x, 265), (x, 292)],
                "Send × 3" if index == 0 else "",
                (1510, 251) if index == 0 else None,
                label_size=12,
            )
        )

    for index, (x, entry) in enumerate(((1380, 1600), (1690, 1690), (2000, 1780))):
        routes.append(
            Route(
                {1380: "gpu_specialist", 1690: "ml_specialist", 2000: "code_specialist"}[x],
                "aggregate_opinions",
                [(x, 368), (x, 405), (entry, 405), (entry, 423)],
                "opinions" if index == 0 else "",
                (1500, 391) if index == 0 else None,
                label_size=12,
            )
        )

    routes += [
        Route(
            "aggregate_opinions",
            "increment_round",
            [anchor("aggregate_opinions", "bottom"), anchor("increment_round", "top")],
            "round < max",
            (1815, 511),
            label_size=12,
        ),
        Route(
            "aggregate_opinions",
            "consensus_round",
            [
                anchor("aggregate_opinions", "right"),
                (2200, 455),
                (2200, 900),
                anchor("consensus_round", "right"),
            ],
            "round = max",
            (2030, 441),
            label_size=12,
        ),
        Route(
            "increment_round",
            "cross_agent_critique",
            [anchor("increment_round", "bottom"), anchor("cross_agent_critique", "top")],
            "next round",
            (1815, 619),
            label_size=12,
        ),
        Route(
            "increment_round",
            "consensus_round",
            [anchor("increment_round", "left"), (1110, 565), (1110, 830), (1600, 830), (1600, 861)],
            "exit reason",
            (1200, 551),
            label_size=12,
        ),
        Route(
            "cross_agent_critique",
            "specialist_response",
            [anchor("cross_agent_critique", "bottom"), anchor("specialist_response", "top")],
            "critiques",
            (1815, 730),
            label_size=12,
        ),
        Route(
            "specialist_response",
            "aggregate_opinions",
            [
                anchor("specialist_response", "left"),
                (1460, 785),
                (1460, 455),
                anchor("aggregate_opinions", "left"),
            ],
            "responses",
            (1396, 760),
            label_size=12,
            label_anchor="rm",
        ),
    ]

    routes += [
        Route(
            "consensus_round",
            "run_experiment",
            [(1560, 939), (1560, 985), (1330, 985), anchor("run_experiment", "top")],
            "EXPERIMENT",
            (1440, 971),
            label_size=12,
        ),
        Route(
            "consensus_round",
            "toolforge",
            [(1690, 939), anchor("toolforge", "top")],
            "FORGE_TOOL",
            (1812, 985),
            label_size=12,
        ),
        Route(
            "consensus_round",
            "debate_exit",
            [(1820, 939), (1820, 985), (2030, 985), anchor("debate_exit", "top")],
            "EXIT",
            (1940, 971),
            label_size=12,
        ),
        Route(
            "run_experiment",
            "consensus_round",
            [anchor("run_experiment", "left"), (1150, 1070), (1150, 900), anchor("consensus_round", "left")],
            "evidence added",
            (1165, 940),
            label_size=12,
            label_anchor="lm",
        ),
        Route(
            "toolforge",
            "consensus_round",
            [anchor("toolforge", "right"), (2140, 1070), (2140, 920), (1870, 920)],
        ),
        Route("debate_exit", "d_end", [anchor("debate_exit", "bottom"), (2030, 1183)]),
    ]
    return routes


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------


def draw_footer(c: Canvas) -> None:
    c.d.line([sx(40), sy(2127), sx(2260), sy(2127)], fill=PANEL_BORDER, width=max(1, int(1.4 * S)))
    c.text(
        40,
        2151,
        "Ports: SIEPort · LLMFactory · ToolRegistry — the mode is resolved once in "
        "app/config/providers.py; the graph above is identical in fixture and live mode.",
        font("ui", 14),
        TEXT,
        "lm",
    )
    c.text(
        40,
        2177,
        "N-numbers are diagram labels; the authoritative topology is the compiled graph "
        "and tests/test_diagram_conformance.py. Toolforge builds a pure numeric expression, "
        "validates it, runs it in a separate process and registers it for the requesting agent.",
        font("ui", 13),
        MUTED,
        "lm",
    )

    legend = [
        ("ingress / SIE", "ingress", False),
        ("routing", "route", False),
        ("diagnostics", "diag", False),
        ("debate", "debate", False),
        ("patch", "patch", False),
        ("human gate", "human", False),
        ("verification", "verify", False),
        ("report", "report", False),
        ("early exit", None, True),
    ]
    x: float = 40
    for label, kind, _dashed in legend:
        if kind:
            fill, border = KIND[kind]
            c.rrect(x, 2215, x + 20, 2235, 5, fill, border, 1.4)
        else:
            c.polyline([(x, 2225), (x + 20, 2225)], color=EARLY, width=2.2, dashed=True, arrow=False)
        c.text(x + 28, 2225, label, font("ui", 13), TEXT, "lm")
        x += 28 + c.d.textlength(label, font=font("ui", 13)) / S + 28


def render(out: Path) -> Path:
    _drawn.clear()
    NODES.clear()
    build_layout()

    c = Canvas()
    c.text(40, 34, "WarpTrace — full pipeline as built", font("ui_bold", 34), TEXT, "lm")
    c.text(
        40,
        66,
        "Compiled from app/graph/builder.py and app/nodes/debate/graph.py · "
        "LangGraph 1.2.25 · fixture and live modes share this exact graph",
        font("ui", 14),
        MUTED,
        "lm",
    )

    c.panel(
        24,
        90,
        1040,
        2095,
        "Main graph — app/graph/builder.py",
        "N01–N19, plus planning, delegation, log intelligence and human-review branches",
    )
    c.panel(
        1080,
        90,
        2260,
        1300,
        "Investigation debate — N11 subgraph",
        "three specialists · critique → response → consensus · Toolforge on request",
    )

    draw_routes(c, "main", main_routes())
    draw_routes(c, "debate", debate_routes())

    # The early exits share one dashed trunk; the per-edge stubs above mark the
    # topology and this trunk carries them into the report node.
    c.polyline([(70, 235), (70, 2035)], dashed=True, arrow=False)
    c.polyline([(70, 2035), anchor("final_report", "left")], dashed=True)
    c.label(235, 1967, "any early exit → final_report", 12)

    draw_footer(c)

    for node in NODES.values():
        if node.title:
            c.node(node)

    declared = MAIN_EDGES | DEBATE_EDGES
    if _drawn != declared:
        missing = sorted(declared - _drawn)
        extra = sorted(_drawn - declared)
        raise AssertionError(f"diagram drift: missing={missing} extra={extra}")

    out.parent.mkdir(parents=True, exist_ok=True)
    c.img.resize((W, H), Image.Resampling.LANCZOS).save(out, "PNG", optimize=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the WarpTrace pipeline diagram")
    parser.add_argument("--out", default=str(ROOT / "docs" / "graph.png"))
    args = parser.parse_args()

    out = render(Path(args.out))
    print(f"wrote {out} ({W}x{H})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
