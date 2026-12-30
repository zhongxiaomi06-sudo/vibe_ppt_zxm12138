"""Executable typographic knowledge for the ordered slicing search.

Lengths in this file are in body em. No topic, palette or output coordinates.
"""

from dataclasses import dataclass
from math import ceil, sqrt

from .measure import length
from .quality_types import Node


@dataclass(frozen=True, slots=True)
class Rhythm:
    scale: float
    leading: float
    measure: float  # target line length in em of *this* role
    why: str
    caution: str


TYPE = {
    "title": Rhythm(2.65, 1.21, 14, "主张建立字号层级", "长标题需要折行，不能无限放大"),
    "metric": Rhythm(2.16, 1.24, 10, "量值先于解释", "短值连同单位保持整行"),
    "subtitle": Rhythm(1.30, 1.4, 22, "引导语紧跟主张", "不与主张等重"),
    "step": Rhythm(1.09, 1.43, 18, "同级步骤维持同一节奏", "不可倒置步骤"),
    "body": Rhythm(1, 1.5, 30, "正文限制行长，保留呼吸", "过密时宁可退回作者"),
    "label": Rhythm(0.83, 1.39, 15, "标注依附对象", "不可脱离所属组"),
    "source": Rhythm(0.70, 1.44, 40, "出处保持可读", "不能删去以换留白"),
    "meta": Rhythm(0.84, 1.4, 24, "辅助信息退一级", "多个短项允许并排"),
}


@dataclass(frozen=True, slots=True)
class Join:
    gap: float
    across_cost: float
    down_cost: float
    why: str
    caution: str


LINKS = {
    "bound": Join(0.42, 0.45, 0, "同一语义组共享近距", "长组允许换轴"),
    "caption": Join(0.37, 0.72, 0, "说明贴近被解释对象", "独立分组优先"),
    "parallel": Join(0.95, 0, 0, "并列项共享节奏", "窄屏允许纵排"),
    "evidence": Join(1.45, 0, 0, "图文分区且保持原图比例", "不按文字长度裁图"),
    "break": Join(1.22, 0.16, 0, "跨组留白区分层次", "不得拆散显式组"),
}


def relation(a: Node, b: Node) -> str:
    if a.group and a.group == b.group:
        return "bound"
    if a.role == b.role:
        return "parallel"
    if a.group and b.group:
        return "break"
    if (a.role, b.role) in {
        ("title", "subtitle"),
        ("metric", "label"),
        ("metric", "body"),
        ("visual", "source"),
        ("label", "metric"),
        ("label", "body"),
    }:
        return "caption"
    return "evidence" if "visual" in (a.role, b.role) else "break"


def rigid(node: Node):
    return node.role in {"visual", "brand", "decor"} or not node.text.strip()


def aspect(node: Node):
    return node.box.w / node.box.h if node.box.area else 1.0


def intrinsic(n: Node, unit: float, visuals: int):
    """Yield natural sizes (w,h,font,cost), independent of final magnification."""
    if rigid(n):
        ratio = aspect(n)
        if n.role == "brand":
            heights = [min(2, 6 / ratio)]
        else:
            heights = [sqrt(a / (visuals * ratio)) for a in (370, 210, 525)]
        for i, h in enumerate(heights):
            yield h * ratio, h, n.font * h / n.box.h if n.box.area else 0, i * 0.08
        return
    rule = TYPE[n.role]
    em = rule.scale
    if n.font > 0:
        # Retain part of the author's type contrast, bounded by semantic hierarchy.
        em = min(em * 1.24, max(em * 0.89, 0.68 * em + 0.32 * n.font / unit))
    leading = rule.leading
    if n.font and n.lines:
        observed = n.box.h / (n.lines * n.font)
        if 1.0 <= observed <= 1.85:
            leading = max(leading, observed)
    paragraphs = n.text.split("\n")
    advances = [length(s, "Source Han Sans CN", n.bold) for s in paragraphs]
    if n.ink and n.font and sum(advances):
        measured = sum(line.w for line in n.ink) / n.font
        correction = max(0.78, min(1.5, measured / sum(advances)))
        advances = [a * correction for a in advances]
    widest = max(advances)
    desired = max(1, ceil(widest / rule.measure))
    # Latin words and numbers cannot freely break like CJK text.
    longest = max(
        (length(t, "Source Han Sans CN", n.bold) for t in n.text.split() if t.isascii()), default=0
    )
    # Long identifiers can wrap without altering their copyable value.
    # Keep ordinary words and compact metrics intact.
    if longest > 24 and n.role in {"body", "source", "label", "meta", "step"}:
        longest = min(21, longest / 2)
    measures = {widest / desired, widest / (desired + 1), min(widest, rule.measure * 1.52)}
    if n.role == "metric" and widest <= rule.measure:
        measures = {widest}
    for measure in sorted({max(1, x, longest) for x in measures}, reverse=True):
        lines = sum(max(1, ceil(a / measure - 1e-6)) for a in advances)
        if n.lines > lines and longest >= widest:
            lines = n.lines
        width = (measure * 1.08 + 0.3) * em
        height = (lines * leading + 0.12) * em
        cost = 0.18 * abs(lines - sum(max(1, ceil(a / rule.measure)) for a in advances))
        yield width, height, em, cost
