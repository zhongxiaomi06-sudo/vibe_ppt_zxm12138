"""Whitespace partitioning and intrinsic typography for grouped evidence."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from math import sqrt

from .measure import fit_measured, length
from .narrative import Block, Label, _prepare
from .reading import Group, blend, contrast, envelope, numeral, plain, readable
from .typography import LayoutError


def partition(groups, axis):
    """XY cut on visual whitespace; keep uncuttable diagrams in their original order."""
    result = []
    edge = None
    for g in sorted(groups, key=lambda t: t.box[axis]):
        a = g.box[axis]
        end = a + g.box[axis + 2]
        if edge is None or a >= edge - 3:
            result.append([g])
            edge = end
        else:
            result[-1].append(g)
            edge = max(edge, end)
    return result


def slots(groups, rect, *, alternate=False, depth=0):
    if len(groups) == 1:
        return [(groups[0], rect)]
    splits = [partition(groups, a) for a in (0, 1)]
    options = [a for a in (0, 1) if len(splits[a]) > 1]
    if not options:
        # Staggered clusters may have no full-width cut even if each pair is disjoint.
        # Preserve offsets in this subtree and let the final collision guard decide.
        x, y, w, h = envelope(groups)
        dx, dy, dw, dh = rect
        return [
            (
                g,
                (
                    dx + (g.box[0] - x) * dw / w,
                    dy + (g.box[1] - y) * dh / h,
                    g.box[2] * dw / w,
                    g.box[3] * dh / h,
                ),
            )
            for g in groups
        ]
    # Prefer the widest uninterrupted whitespace, with row-major as tie breaker.
    if len(options) == 2:
        options.sort(key=lambda a: (len(splits[a]), -a))
    axis = options[-1 if alternate and not depth else 0]
    parts = splits[axis]
    gap = 29 if axis == 0 else 14
    weight = []
    for part in parts:
        d = envelope(part)[axis + 2]
        if any(g.chart for g in part):
            d = max(340, d)
        elif all(g.op for g in part):
            d = 36 if axis == 0 else 24
        else:
            # Compress extremes of the old geometry and reserve space for copy.
            units = sum(g.volume for g in part)
            tallest = max(g.peak for g in part)
            intrinsic = (100 if not axis else 42) + sqrt(units) * (18 if not axis else 9) + tallest
            d = 0.5 * d + 0.5 * intrinsic
        weight.append(d)
    if any(all(g.op for g in part) for part in parts):
        gap = 7 if axis == 0 else 3
    free = rect[axis + 2] - (len(parts) - 1) * gap
    total = sum(weight)
    start = rect[axis]
    leaves = []
    for unit, part in zip(weight, parts, strict=True):
        box = list(rect)
        box[axis] = start
        box[axis + 2] = unit / total * free
        if min(box[2:]) < 12:
            raise LayoutError("空间不足")
        leaves.extend(slots(part, tuple(box), depth=depth + 1))
        start += box[axis + 2] + gap
    return leaves


def rank_groups(groups):
    """Preserve reading order when collapsing a flat matrix into a list."""
    return [g for row in partition(groups, 1) for g in sorted(row, key=lambda t: t.box[0])]


@lru_cache(maxsize=12000)
def typeset(text, width, size, east, latin, bold, leading):
    if width < 9:
        raise LayoutError("行宽不足")
    if "\n" not in text and length(text, east, bold, latin) * size <= width * 0.948:
        return (text,)
    _, lines = fit_measured(text, width, 540, size, size, leading, east, bold, latin)
    return lines


def label(t, w, size, color, *, display=False, bold=False, align="left", line=1.21):
    east = t.east
    if display and re.search(r"[\u3400-\u9fff]", t.text) and east == "PingFang SC":
        east = "Songti SC"
    latin = t.latin if not display or t.latin != "Arial" else "Georgia"
    # Hard wraps may be deliberate in headlines. Retain all source tokens.
    size = max(t.floor or 9, size)
    lines = typeset(t.text, round(w, 2), size, east, latin, bold, line)
    if display and len(lines) > 1 and size > 25 and (numeral(t) or len(plain(lines[-1])) <= 1):
        raise LayoutError("强调数字或标题尾行断裂")
    if display and len(lines) > 1 and size >= 30 and "\n" not in t.text:
        # Prefer a grammatical pause over a one-character fragment or a mid-word break.
        for match in re.finditer("[，。！？、—]", t.text):
            a, b = t.text[: match.end()], t.text[match.end() :]
            if (
                len(a) >= 3
                and len(b) >= 3
                and max(length(z, east, bold, latin) for z in (a, b)) * size <= w * 0.94
            ):
                t = t.model_copy(update={"text": a + "\n" + b})
                lines = (a, b)
                break
    if (
        display
        and size > 33
        and len(lines) >= 2
        and any(len(plain(t.text.split(c)[0])) >= 2 for c in "，。！？、" if c in t.text)
    ) and (len(lines) >= 3 or (len(lines) == 2 and lines[0][-1] not in "，。！？、")):
        raise LayoutError("尝试调整字号以在词组边界换行")
    height = size * line * len(lines) + 3
    if height > 540:
        raise LayoutError("文字高度过大")
    item = t.model_copy(
        update={
            "box": (0, 0, w, height),
            "size": size,
            "floor": size,
            "color": color,
            "align": align,
            "leading": line,
            "east": east,
            "latin": latin,
            "bold": bold,
        }
    )
    return item


@dataclass
class Painter:
    ink: str
    paper: str
    accent: str
    density: int = 0

    def __post_init__(self):
        self.back = []
        self.nodes = []
        self.cost = 0.0
        self.relaxations = 0

    def rect(self, x, y, w, h, color):
        self.back.append(Block(kind="rect", box=(x, y, w, h), color=color))

    def put(self, t, x, y):
        if t.box[2] < 1 or min(x, y) < -0.01 or x + t.box[2] > 960.002 or y + t.box[3] > 540.002:
            raise LayoutError("文字空间不足")
        node = t.model_copy(update={"box": (max(0, x), max(0, y), *t.box[2:])})
        self.nodes.append(node)
        if isinstance(t, Label):
            sz, lines = _prepare(node, node.box)
            units = len(plain(t.text))
            if t.role not in ("source", "caption"):
                self.cost += max(0, 18 - sz) * min(45, units) * 0.055
            if len(lines) > 1 and len(plain(lines[-1])) <= 1:
                self.cost += 6
            if len(lines) > 3:
                self.cost += (len(lines) - 3) * 1.6

    def fit(self, t, rect, size, low, c, *, align="left", bold=False, display=False, vertical=0.5):
        x, y, w, h = rect
        for sz in range(size, low - 1, -1):
            try:
                node = label(
                    t,
                    w,
                    sz,
                    c,
                    align=align,
                    bold=bold,
                    display=display,
                    line=1.16 if display else 1.2,
                )
            except LayoutError:
                continue
            if node.box[3] <= h + 0.01:
                self.put(node, x, y + (h - node.box[3]) * vertical)
                self.cost += (size - sz) * 0.32
                return node
        raise LayoutError("指定区域排不下")

    def stack(
        self,
        g: Group,
        box,
        *,
        paper=None,
        center=False,
        align="left",
        large=False,
        top=False,
        rule=False,
    ):
        x, y, w, h = box
        if min(w, h) < 12:
            raise LayoutError("分组过窄")
        if g.chart:
            if w < 285 or h < 152:
                raise LayoutError("图表空间不足")
            node = g.items[0].model_copy(update={"box": box})
            self.put(node, x, y)
            self.cost += max(0, 155000 - w * h) / 8200
            return
        bg = paper or self.paper
        main = readable(self.paper if bg == self.ink else self.ink, bg, 7)
        accent = readable(self.accent, bg, 4.6)
        if g.op:
            self.fit(g.items[0], box, min(36, int(h * 0.75)), 12, accent, align="center", bold=True)
            return
        if rule:
            self.rect(x, y, w, 0.85, blend(bg, main, 0.32))
            y += 11
            h -= 14
        items = g.items
        peak = max(range(len(items)), key=lambda i: (items[i].size, items[i].bold, -i))
        if len(items) > 1 and all(
            t.size == items[0].size and t.bold == items[0].bold for t in items
        ):
            peak = -1
        for step in (0, 2, 4, 6, 8, 11, 15, 21, 29, 40, 52):
            gap = max(5, min(17, h * 0.079) - step * 0.65)
            typed = []
            for i, t in enumerate(items):
                number = numeral(t)
                index_label = len(plain(t.text)) <= 4 and t.size < 20
                if number:
                    base = max(44, min(92, int(h * 0.52), int(t.size * 1.37)))
                    sz = max(26, base - step * 2)
                    fg = accent if bg == self.paper else main
                elif i == peak and (t.size >= 17 or t.bold or len(items) > 1):
                    base = min(40 if large else 31, max(26, t.size + 4))
                    sz = max(17, base - step)
                    fg = main
                else:
                    base = 17 if index_label else min(23, max(20, t.size + 1))
                    sz = max(14 if not index_label else 12, base - step // 2)
                    fg = accent if t.bold or index_label else readable(blend(bg, main, 0.86), bg, 5)
                if g.color and contrast(g.color, bg) > 3 and not number and t.bold and i == peak:
                    fg = readable(g.color, bg, 5) if bg == self.paper else main
                try:
                    n = label(
                        t,
                        w,
                        sz,
                        fg,
                        display=bool(number or (i == peak and large and t.size > 19)),
                        bold=bool(t.bold or i == peak),
                        align=align,
                        line=1.15 if number else 1.23,
                    )
                except LayoutError:
                    break
                typed.append(n)
            else:
                total = sum(t.box[3] for t in typed) + (len(typed) - 1) * gap
                if total > h + 0.02:
                    continue
                y0 = y + (h - total) * (0 if top else 0.5 if center else 0.44)
                for t in typed:
                    self.put(t, x, y0)
                    y0 += t.box[3] + gap
                self.cost += step * 0.54
                if h > 155 and total / h < 0.21:
                    self.cost += 1.5
                return
        raise LayoutError("内容组在最低字号下仍过长")
