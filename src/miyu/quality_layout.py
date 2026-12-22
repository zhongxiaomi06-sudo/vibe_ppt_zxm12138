"""Content-dependent slicing floorplans; proposals must pass the host's render checks."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from math import log, sqrt

from .quality_grammar import LINKS, TYPE, intrinsic, relation, rigid
from .quality_types import ROLES, Box, Candidate, Node, Scene


@dataclass(frozen=True, slots=True)
class _Plan:
    w: float
    h: float
    cost: float
    leaf: Node | None = None
    font: float = 0
    pair: tuple[_Plan, ...] = ()
    link: str = ""
    across: bool = False
    cut: int = 0


def _join(a, b, link, across, cut):
    rule = LINKS[link]
    if across:
        w = a.w + b.w + rule.gap
        h = max(a.h, b.h)
        penalty = rule.across_cost
    else:
        w = max(a.w, b.w)
        h = a.h + b.h + rule.gap
        penalty = rule.down_cost
    # Raggedness costs more for peers than for intentional figure/text asymmetry.
    empty = 1 - (a.w * a.h + b.w * b.h) / (w * h)
    penalty += empty * (1.7 if link == "parallel" else 0.82)
    # A lone footnote shouldn't occupy a full-height rail opposite a large
    # diagram. It can still share a row with a similarly sized caption.
    if across:
        for child in (a, b):
            if child.leaf and child.leaf.role in {"source", "label", "meta", "brand"}:
                penalty += max(0, 0.45 - child.h / h) * 5
    return _Plan(w, h, a.cost + b.cost + penalty, pair=(a, b), link=link, across=across, cut=cut)


def _cuts(nodes):
    """Keep group intervals together. Split a group internally only when necessary."""
    right = {n.group: i for i, n in enumerate(nodes) if n.group}
    stop = -1
    free = []
    for i, node in enumerate(nodes[:-1]):
        stop = max(stop, right.get(node.group, -1))
        if stop <= i:
            free.append(i + 1)
    choices = free or list(range(1, len(nodes)))
    if len(choices) > 5:
        # Bound both recursion depth and branching on long inputs.
        positions = [len(nodes) * p for p in (0.25, 0.5, 0.75)]
        choices = sorted({min(choices, key=lambda i: abs(i - p)) for p in positions})
    return choices


def _search(nodes, unit):
    visuals = max(1, sum(rigid(n) and n.role != "brand" for n in nodes))

    @lru_cache(None)
    def interval(lo, hi):
        if hi - lo == 1:
            node = nodes[lo]
            return [
                _Plan(w, h, cost, node, font) for w, h, font, cost in intrinsic(node, unit, visuals)
            ]
        cuts = _cuts(nodes[lo:hi])
        seams = [(lo + c, relation(nodes[lo + c - 1], nodes[lo + c])) for c in cuts]
        if any(k not in {"bound", "caption"} for _, k in seams):
            seams = [pair for pair in seams if pair[1] not in {"bound", "caption"}]
        bins = {}
        for cut, link in seams:
            for a in interval(lo, cut):
                for b in interval(cut, hi):
                    for horizontal in (False, True):
                        p = _join(a, b, link, horizontal, cut)
                        # Keep alternatives across aspect ratios and first-order cuts;
                        # a sublayout needn't resemble the full canvas.
                        key = (horizontal, cut, round(log(p.w / p.h) * 2.6))
                        if key not in bins or p.cost < bins[key].cost:
                            bins[key] = p
        partitions = {}
        for p in sorted(bins.values(), key=lambda p: p.cost):
            partitions.setdefault((p.across, p.cut), []).append(p)
        breadth = 10 if hi - lo < len(nodes) else 42
        return [
            p
            for level in range(breadth)
            for group in partitions.values()
            for p in group[level : level + 1]
        ][:breadth]

    result = interval(0, len(nodes))
    interval.cache_clear()
    return result


def _intersects(r, q, gap=0):
    return (
        q.x < r.right + gap
        and q.y < r.bottom + gap
        and q.right + gap > r.x
        and q.bottom + gap > r.y
    )


def _regions(board, anchors, gap):
    """Conservative maximal free rectangles around protected objects."""
    available = [board]
    for q in anchors:
        parts = set()
        for r in available:
            if not _intersects(r, q, gap):
                parts.add(r)
                continue
            parts.update(
                [
                    Box(r.x, r.y, q.x - r.x - gap, r.h),
                    Box(q.right + gap, r.y, r.right - q.right - gap, r.h),
                    Box(r.x, r.y, r.w, q.y - r.y - gap),
                    Box(r.x, q.bottom + gap, r.w, r.bottom - q.bottom - gap),
                ]
            )
        available = sorted(
            (r for r in parts if r.area > 0), key=lambda r: (-r.area, r.y, r.x, r.w, r.h)
        )[:16]
    return available


def _paint(plan, frame, scale, center, out, rules):
    if plan.leaf:
        node = plan.leaf
        align = node.align
        if rigid(node):
            rules.add("保留整体组件比例")
            w, h = plan.w * scale, plan.h * scale
            frame = Box(frame.cx - w / 2, frame.cy - h / 2, w, h)
        else:
            rules.add(TYPE[node.role].why)
            align = "center" if center else "left"
            # A broad parent may be much wider than the optimal reading measure.
            w = min(frame.w, plan.w * scale * 1.16)
            frame = Box(
                frame.cx - w / 2 if center else frame.x,
                frame.cy - plan.h * scale / 2,
                w,
                plan.h * scale,
            )
        out[node.id] = replace(node, box=frame, font=plan.font * scale, align=align)
        return
    rule = LINKS[plan.link]
    rules.add(rule.why)
    a, b = plan.pair
    gap = rule.gap * scale
    x, y, w, h = frame.x, frame.y, frame.w, frame.h
    if plan.across:
        aw = (w - gap) * a.w / (a.w + b.w)
        boxes = (Box(x, y, aw, h), Box(x + aw + gap, y, w - aw - gap, h))
    else:
        # Keep close groups tight even opposite a tall figure.
        start = frame.cy - plan.h * scale / 2
        ah = a.h * scale
        boxes = (Box(x, start, w, ah), Box(x, start + ah + gap, w, b.h * scale))
    for child, box in zip(plan.pair, boxes):
        _paint(child, box, scale, center, out, rules)


def _decorate(scene, out, unit):
    occupied = [
        out.get(n.id, n).box
        for n in scene.nodes
        if n.role not in {"background", "decor"} or (n.locked and n.role == "decor")
    ]
    canvas = Box(0, 0, scene.width, scene.height)
    for n in scene.nodes:
        if n.role != "decor" or n.locked:
            continue
        old = n.box
        inside = (
            old.x >= 0 and old.y >= 0 and old.right <= canvas.right and old.bottom <= canvas.bottom
        )
        if inside and old.area and not any(_intersects(old, r, unit * 0.2) for r in occupied):
            occupied.append(old)
            continue
        w, h = (old.w, old.h) if old.area else (unit, unit)
        possible = []
        for space in _regions(canvas, occupied, unit * 0.17):
            if space.w >= w and space.h >= h:
                nx = min(max(old.x, space.x), space.right - w)
                ny = min(max(old.y, space.y), space.bottom - h)
                possible.append(Box(nx, ny, w, h))
        if not possible:
            return False
        new = min(possible, key=lambda r: (r.x - old.x) ** 2 + (r.y - old.y) ** 2)
        out[n.id] = replace(n, box=new)
        occupied.append(new)
    return True


def _signature(nodes):
    # Relations rather than absolute coordinates: a nudge or resize alone does
    # not make a new design. A horizontal cut implies a separate reading axis.
    return tuple(
        "column"
        if a.box.right <= b.box.x and abs(b.box.cx - a.box.cx) > abs(b.box.cy - a.box.cy)
        else "row"
        if a.box.bottom <= b.box.y
        else "side"
        for i, a in enumerate(nodes)
        for b in nodes[i + 1 :]
    )


def propose(scene: Scene, limit: int = 12) -> list[Candidate]:
    """Bounded, deterministic search. Does not change source content or layer order."""
    if limit < 1 or min(scene.width, scene.height) <= 0 or len(scene.nodes) > 64:
        return []
    if len({n.id for n in scene.nodes}) != len(scene.nodes) or any(
        n.role not in ROLES for n in scene.nodes
    ):
        return []
    nodes = [n for n in scene.nodes if not n.locked and n.role not in {"background", "decor"}]
    if not nodes:
        return []
    unit = sqrt(scene.width * scene.height) / 35
    pad = min(scene.width, scene.height) * 0.062
    board = Box(pad, pad, scene.width - 2 * pad, scene.height - 2 * pad)
    anchors = [n.box for n in scene.nodes if n.locked and n.role != "background" and n.box.area]
    areas = _regions(board, anchors, 0.55 * unit)[:4]
    if not areas:
        return []
    best = {}
    for plan in _search(nodes, unit):
        for free in areas:
            scale = min(free.w / plan.w, free.h / plan.h, unit * 1.9)
            if scale < max(8, unit * 0.46):
                continue
            w = plan.w * scale
            h = plan.h * scale
            frame = Box(free.cx - w / 2, free.cy - h / 2, w, h)
            center = not plan.across and all(len(n.text) <= 48 for n in nodes if not rigid(n))
            moved = {}
            reasons = set()
            _paint(plan, frame, scale, center, moved, reasons)
            signature = _signature([moved[n.id] for n in nodes])
            value = (
                plan.cost / len(nodes)
                + 1.7 * (1 - w * h / board.area)
                + 0.45 * abs(log(scale / unit))
            )
            if signature in best and value >= best[signature][0]:
                continue
            best[signature] = (value, plan, moved, reasons)
    results = []
    chosen = []
    # Maximal marginal relevance over reading relationships before rendering.
    while best and len(results) < min(limit, 24):

        def rank(sig):
            similarity = max(
                (sum(a == b for a, b in zip(sig, other)) / max(1, len(sig)) for other in chosen),
                default=0,
            )
            return best[sig][0] + 0.9 * similarity

        signature = min(best, key=rank)
        _, plan, moved, reasons = best.pop(signature)
        if not _decorate(scene, moved, unit):
            continue
        updates = tuple(moved.get(n.id, n) for n in scene.nodes)
        if updates == scene.nodes:
            continue
        chosen.append(signature)
        axis = "columns" if plan.across else "stack"
        name = f"{axis}-{plan.cut}-{len(results) + 1}"
        if anchors:
            reasons.add("避让锁定区域")
        if any(n.role == "decor" and n.id in moved for n in scene.nodes):
            reasons.add("移开妨碍阅读的装饰")
        results.append(Candidate(name, replace(scene, nodes=updates), tuple(sorted(reasons))))
    return results
