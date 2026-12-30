"""Deck-level layout selection. Inputs are data, not prompts or executable code."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from statistics import median

from pydantic import ValidationError

from .flow import Painter, partition, rank_groups, slots
from .narrative import Block, Label, Plot, Scene, _prepare, _reserve
from .protected import local_layout, release_margins, restore_margins
from .reading import blend, numeral, plain, pressure, readable, unpack
from .typography import LayoutError


@dataclass
class Choice:
    scene: Scene
    region: str
    topology: str
    cost: float
    heading: tuple
    mass: tuple
    archived: int = 0


def _colors(scene):
    """Make legible on actual opaque backing. Do not recolor textured art."""
    if not all(isinstance(t, (Block, Label, Plot)) for t in scene.layers):
        return scene, 0
    changes = 0
    panels = []
    layers = []
    for n in scene.layers:
        if isinstance(n, Block) and n.kind == "rect":
            panels.append(n)
        if isinstance(n, Label):
            x, y, w, h = n.box
            fill = scene.background
            for b in panels:
                a, d, c, f = b.box
                if a <= x + 2 and d <= y + 2 and a + c >= x + w - 2 and d + f >= y + h - 2:
                    fill = b.color
            if not any(isinstance(t, Block) and t.kind == "oval" for t in scene.layers):
                color = readable(n.color, fill, 3.1 if n.size >= 25 else 4.5)
                if color != n.color:
                    changes += 1
                    n = n.model_copy(update={"color": color})
        layers.append(n)
    return scene.model_copy(update={"layers": layers}), changes


def _smallrow(p, items, x, y, w, h, ink, sz):
    if not items:
        return
    items = sorted(items, key=lambda t: t.box[0])
    avail = w - (len(items) - 1) * 16
    weights = [max(5, len(plain(t.text))) ** 0.78 for t in items]
    for i, (t, weight) in enumerate(zip(items, weights, strict=True)):
        width = avail * weight / sum(weights)
        p.fit(
            t,
            (x, y, width, h),
            sz,
            10,
            ink,
            bold=t.bold,
            align="right" if i and i == len(items) - 1 else "left",
        )
        x += width + 16


def _frame(b, p, edge, fraction):
    """Allocate heading and evidence along a chosen cut at a measured width."""
    ink, accent = b.ink, b.accent
    foot = b.footer
    bottom = 478 if foot else 500
    area = (48, 42, 864, bottom - 42)
    bk = b.raw.background
    light = readable(bk, ink, 7)
    if edge in ("left", "right"):
        side = round(960 * fraction)
        x = 0 if edge == "left" else 960 - side
        # Place a display title alongside the argument so the whole height is available.
        if edge == "right":
            p.rect(x, 0, side, 540, ink)
        else:
            light = ink
        _smallrow(
            p,
            b.kicker,
            x + 34,
            38,
            side - 68,
            54,
            readable(accent, ink if edge == "right" else bk, 5),
            16,
        )
        p.fit(
            b.head,
            (x + 31, 105, side - 62, 285),
            45,
            29,
            light,
            display=True,
            bold=True,
            vertical=0.50,
        )
        p.rect(x + 35, 421, 54, 3, readable(accent, ink if edge == "right" else bk, 4))
        area = (side + 34 if x == 0 else 42, 42, 960 - side - 76, bottom - 36)
    else:
        origin = 48
        y = 29
        if edge == "band":
            p.rect(0, 0, 960, 159, ink)
            fg = light
            accent = readable(accent, ink, 4.5)
        else:
            fg = ink
            accent = readable(accent, bk, 4.6)
        if b.kicker:
            _smallrow(p, b.kicker, origin, 20, 864, 29, accent, 15)
            y = 53
        if edge == "band":
            p.fit(b.head, (45, y, 875, 145 - y), 43, 28, fg, bold=True, display=True)
            top = 186
        else:
            target = 46 if edge == "open" else 39
            headline = p.fit(
                b.head,
                (45, y, 870, 109),
                target,
                29,
                fg,
                bold=True,
                display=edge == "open",
                vertical=0,
            )
            top = y + headline.box[3] + 26
            if edge == "rule":
                p.rect(48, top - 12, 864, 1.1, ink)
                top += 9
        area = (48, top, 864, bottom - top)
    if foot:
        _smallrow(
            p,
            foot,
            area[0],
            492,
            area[2],
            32,
            readable(blend(p.paper, p.ink, 0.71), p.paper, 4.6),
            12,
        )
    return area


def _ledger(p, groups, area):
    # One measured spine shared by all rows, reserved for each group's key.
    x, y, w, h = area
    groups = rank_groups(groups)
    if not 2 <= len(groups) <= 6 or any(
        g.chart or g.op or len(g.items) < 2 or len(g.items) > 5 for g in groups
    ):
        raise LayoutError("不适合共享基线")
    left = min(w * 0.45, max(w * 0.22, 29 * median(len(plain(g.items[0].text)) for g in groups)))
    heights = [(1 + g.volume / 34) ** 0.45 for g in groups]
    for g, wt in zip(groups, heights, strict=True):
        row_h = h * wt / sum(heights)
        if row_h < 46:
            raise LayoutError("行密度过高")
        p.rect(x, y, w, 0.8, blend(p.paper, p.ink, 0.32))
        a = g.items[0]
        big = bool(numeral(a))
        p.fit(
            a,
            (x, y + 4, left - 16, row_h - 9),
            39 if big else 25,
            16,
            readable(p.accent, p.paper, 4.6),
            bold=True,
            display=big,
        )
        rest = type(g)(g.items[1:], g.box)
        p.stack(rest, (x + left + 9, y + 5, w - left - 9, row_h - 11), center=True)
        y += row_h
    p.rect(x, y, w, 0.8, blend(p.paper, p.ink, 0.32))


def _rail(p, groups, box):
    """Use the operators already present as a connected process, keeping their direction."""
    x, y, w, h = box
    if not 3 <= len(groups) <= 11 or len(groups) % 2 == 0 or any(g.chart for g in groups):
        raise LayoutError("不是简单链")
    ops = [g.items[0].text.strip() for g in groups if g.op]
    vertical = all(t in ("↓", "↑") for t in ops)
    if not ops or not (vertical or all(t in ("→", "←", "⇒", "➝", "➜") for t in ops)):
        raise LayoutError("连接符没有明确方向")
    flow = sorted(groups, key=lambda g: g.box[int(vertical)])
    if any(bool(i % 2) != g.op for i, g in enumerate(flow)):
        raise LayoutError("分支需保持原拓扑")
    n = (len(groups) + 1) // 2
    advance = (h if vertical else w) / n
    tone = readable(p.accent, p.paper, 4.6)
    line = blend(p.paper, tone, 0.58)
    if vertical:
        px = x + 21
        for i, g in enumerate(flow[::2]):
            cy = y + (i + 0.5) * advance
            p.back.append(Block(kind="oval", box=(px - 6, cy - 6, 12, 12), color=tone))
            p.stack(
                g, (x + 62, cy - advance * 0.46, w - 66, advance * 0.92), center=True, large=True
            )
            if i < n - 1:
                if advance < 60:
                    raise LayoutError("箭头空间不足")
                p.rect(px - 0.6, cy + 8, 1.2, advance * 0.5 - 23, line)
                p.rect(px - 0.6, cy + advance * 0.5 + 15, 1.2, advance * 0.5 - 23, line)
                p.fit(
                    flow[2 * i + 1].items[0],
                    (x, cy + advance * 0.5 - 15, 42, 30),
                    22,
                    14,
                    tone,
                    align="center",
                    bold=True,
                )
    else:
        yy = y + h * 0.24
        for i, g in enumerate(flow[::2]):
            cx = x + advance * (i + 0.5)
            p.back.append(Block(kind="oval", box=(cx - 7, yy - 7, 14, 14), color=tone))
            p.stack(
                g,
                (cx - advance * 0.46, yy + 31, advance * 0.92, h * 0.71 - 31),
                top=True,
                large=True,
                align="center",
            )
            if i < n - 1:
                p.rect(cx + 10, yy - 0.7, advance * 0.5 - 32, 1.4, line)
                p.rect(cx + advance * 0.5 + 22, yy - 0.7, advance * 0.5 - 32, 1.4, line)
                p.fit(
                    flow[2 * i + 1].items[0],
                    (cx + advance * 0.5 - 22, yy - 21, 44, 42),
                    30,
                    17,
                    tone,
                    bold=True,
                    align="center",
                )
    p.cost -= 11


def _poster(b, p, ratio):
    """Give an isolated dominant measure its own reading area. Move its explanation with it."""
    anchors = [g for g in b.groups if any(numeral(t) for t in g.items if isinstance(t, Label))]
    if len(anchors) != 1 or any(g.op for g in b.groups):
        raise LayoutError("没有唯一的独立读数")
    key = anchors[0]
    remaining = [g for g in b.groups if g is not key]
    if not remaining:
        raise LayoutError("没有佐证")
    if key.box[3] < 118:
        raise LayoutError("小型标签")
    side = round(960 * ratio)
    x = side + 36
    w = 920 - x
    p.rect(0, 0, side, 540, p.ink)
    if b.kicker:
        _smallrow(p, b.kicker, 32, 26, side - 64, 63, readable(p.paper, b.ink, 6), 16)
    p.stack(key, (30, 92, side - 60, 382), center=True, paper=p.ink, large=True)
    title = p.fit(b.head, (x, 35, w, 133), 38, 28, p.ink, bold=True, display=True, vertical=0)
    top = title.box[3] + 64
    bottom = 481 if b.footer else 500
    if b.footer:
        _smallrow(p, b.footer, x, 491, w, 33, p.ink, 12)
    p.cost -= 4
    _draw_groups(p, remaining, (x, top, w, bottom - top), "flow")


def _draw_groups(p, groups, box, how):
    if how == "chain":
        return _rail(p, groups, box)
    if how == "ledger":
        return _ledger(p, groups, box)
    if how == "sequence":
        if len(groups) < 2 or len(groups) > 5 or any(g.chart or g.op for g in groups):
            raise LayoutError("不是并列项")
        x, y, w, h = box
        ordered = rank_groups(groups)
        if any(numeral(t) and t.size >= 40 for g in ordered for t in g.items):
            raise LayoutError("保留关键数字的视觉权重")
        widths = [(g.volume + 16) ** 0.37 for g in ordered]
        for i, (group, wt) in enumerate(zip(ordered, widths, strict=True)):
            width = (w - 28 * (len(groups) - 1)) * wt / sum(widths)
            if width < 128:
                raise LayoutError("列过密")
            p.rect(x, y + 16, width, 2, readable(group.color or p.accent, p.paper, 3.8))
            p.stack(group, (x, y + 48, width, h - 59), top=True, large=True)
            x += width + 28
        return
    leaves = slots(groups, box, alternate=how == "cross")
    # Separator geometry follows inferred runs, never supply a new causal edge.
    for g, (x, y, w, h) in leaves:
        hero = any(numeral(t) for t in g.items if isinstance(t, Label))
        if hero and w > 200 and h > 154 and how == "feature":
            p.rect(x, y, w, h, p.ink)
            p.stack(g, (x + 22, y + 14, w - 44, h - 28), paper=p.ink, large=True, center=True)
        else:
            if not (g.op or g.chart) and w > 112 and h > 95 and not hero:
                p.rect(
                    x, y + 3, min(51, w * 0.22), 2.4, readable(g.color or p.accent, p.paper, 3.3)
                )
                y += 14
                h -= 14
            p.stack(g, (x, y, w, h), large=w > 275 and h > 140, center=True)
    return None


def _sig(readers):
    bins = [0.0] * 12
    for obj in readers:
        x, y, w, h = obj.box
        size = (
            len(plain(obj.text)) ** 0.54 * obj.size**1.6
            if isinstance(obj, Label)
            else w * h * 0.085
        )
        col = min(3, int((x + w * 0.5) / 240))
        row = min(2, int((y + h * 0.5) / 180))
        bins[row * 4 + col] += size
    total = sum(bins) or 1
    return tuple(v / total for v in bins)


def _evaluate(b, edge, how, fraction):
    p = Painter(b.ink, b.raw.background, b.accent)
    if edge == "measure":
        _poster(b, p, fraction)
    else:
        area = _frame(b, p, edge, fraction)
        _draw_groups(p, b.groups, area, how)
    used = []
    for node in p.nodes:
        _reserve(used, node)
    notes = b.raw.notes
    if b.archived:
        notes = notes.rstrip()
        for l in b.archived:
            if l.text not in notes.splitlines():
                notes += ("\n" if notes else "") + l.text
        if len(notes) > 4000:
            raise LayoutError("备注过长")
    # Lossless relocation. Text remains present exactly once, or is folded in
    # existing notes. Never rephrase equations, claims, qualifiers or chart data.
    orig = [t.text for t in b.raw.layers if isinstance(t, Label)]
    actual = [t.text for t in p.nodes if isinstance(t, Label)] + [t.text for t in b.archived]
    if Counter(map(plain, orig)) != Counter(map(plain, actual)):
        raise LayoutError("文字守恒检查失败")
    if sorted(t.index for t in p.nodes if isinstance(t, Plot)) != sorted(
        t.index for t in b.raw.layers if isinstance(t, Plot)
    ):
        raise LayoutError("图表引用变化")
    scene = Scene.model_validate(
        {**b.raw.model_dump(), "notes": notes, "layers": [t.model_dump() for t in p.back + p.nodes]}
    )
    head = next(t for t in p.nodes if isinstance(t, Label) and plain(t.text) == plain(b.head.text))
    typ = [(len(plain(t.text)), t.size) for t in p.nodes if isinstance(t, Label)]
    n = sum(q for q, _ in typ)
    tiny = sum(q for q, s in typ if s < 16)
    cost = p.cost + 14 * tiny / max(n, 1)
    if n > 120 and tiny * 2 >= n:
        cost += 17
    cost += max(0, 36 - head.size) * 0.7
    if edge == "left" and how == "ledger":
        cost -= 3
    if edge == "open" and any(g.chart for g in b.groups):
        cost -= 3
    features = [g for g in b.groups if any(isinstance(t, Label) and numeral(t) for t in g.items)]
    if how == "feature" and features:
        cost -= 3
    if how == "ledger":
        cost -= 2
    if how == "ledger" and features:
        cost += 8
    if how == "sequence" and edge == "rule":
        cost += 3
    if how == "sequence" and len(b.groups) >= 4:
        cost += 2
    if edge in ("left", "right"):
        lines = _prepare(head, head.box)[1]
        cost += 1.0 + max(0, len(lines) - 2) * 3.9
        if len(b.groups) > 5:
            cost += 4
        if any(g.op for g in b.groups):
            cost += 6
    if how == "feature" and edge in ("left", "right"):
        cost += 10
    if how == "feature" and any(g.chart for g in b.groups):
        cost += 4
    if edge == "band" and features:
        cost += 1.5
    if edge == "band" and how == "chain":
        cost -= 2
    if edge == "band" and how == "feature":
        cost += 6
    # Penalize a strong title with little useful space occupied by the evidence.
    mass = _sig(p.nodes)
    cost += 10 * max(0, max(mass) - 0.53)
    return Choice(scene, edge, how, cost, head.box, mass, len(b.archived))


def _options(b):
    cuts = [("open", 0), ("rule", 0), ("band", 0)]
    if not any(g.chart for g in b.groups):
        for side in ("left", "right"):
            for ratio in (0.31, 0.39):
                cuts.append((side, ratio))
    # Preserve relative direction of explicit operators. Never flatten them to prose.
    topologies = ["flow"]
    if any(isinstance(t, Label) and numeral(t) for g in b.groups for t in g.items):
        topologies.append("feature")
    if min(len(partition(b.groups, a)) for a in (0, 1)) > 1:
        topologies.append("cross")
    if all(not g.op and not g.chart for g in b.groups):
        topologies += ["ledger", "sequence"]
    if any(g.op for g in b.groups):
        topologies.append("chain")
    for ratio in (0.34, 0.395):
        try:
            yield _evaluate(b, "measure", "spotlight", ratio)
        except (LayoutError, ValidationError):
            continue
    for edge, ratio in cuts:
        for how in topologies:
            try:
                yield _evaluate(b, edge, how, ratio)
            except (LayoutError, ValidationError):
                continue


def penalty(prior, cur):
    if prior is None:
        return 0.0
    sim = sum(min(a, b) for a, b in zip(prior.mass, cur.mass, strict=True))
    same_heading = (
        max(abs(a - b) for a, b in zip(prior.heading[:2], cur.heading[:2], strict=True)) < 22
    )
    same_flow = prior.topology == cur.topology and cur.topology != "source"
    rail = {"left", "right", "measure"}
    return (
        6 * same_heading
        + 6 * (prior.region == cur.region)
        + 5 * same_flow
        + 36 * max(0, sim - 0.52)
        + 14 * (prior.region in rail and cur.region in rail)
        + 6 * (prior.region == "band" and cur.region == "band")
    )


def choose(scenes: list[Scene], notes_allowed: set[int], *, avoid=None):
    """Search across adjacent visual rhythms. Ignore non-neighbour pages."""
    ordered = sorted(scenes, key=lambda s: s.page)
    counts = pressure(ordered)
    # Keep a small beam. A globally valid mix need not use the cheapest page in isolation.
    states = [(0.0, [])]
    metrics = {}
    for scene in ordered:
        core, rules = release_margins(scene)
        current, colors = _colors(core)
        extra = {}
        brief = unpack(current, scene.page in notes_allowed and scene.notes is not None)
        candidates = []
        why = []
        if brief:
            repeated = counts[scene.page] >= 3
            if brief.panels >= 2:
                why.append("panel-density")
            if brief.tight >= 2:
                why.append("small-body")
            if repeated:
                why.append("repeated-anchor")
            if why:
                for option in _options(brief):
                    if rules:
                        restored = restore_margins(option.scene, rules)
                        if restored is None:
                            continue
                        option.scene = restored
                    candidates.append(option)
                if candidates and rules:
                    extra["margin_rules"] = len(rules)
                if avoid and scene.page in avoid:
                    baseline = avoid[scene.page]
                    for candidate in candidates:
                        if candidate.region == baseline["region"]:
                            candidate.cost += 16
                        if candidate.topology == baseline["topology"]:
                            candidate.cost += 10
        if not candidates:
            # Fall back to the complete authored layers, including every detached rule.
            local = local_layout(scene)
            if local:
                current, colors = local.scene, local.colors
                extra.update(
                    protection=local.mode, regional_stacks=local.groups, enlarged=local.enlarged
                )
            head = brief.head.box if brief else (0, 0, 0, 0)
            candidates = [
                Choice(
                    current,
                    "original",
                    "source",
                    0,
                    head,
                    _sig([n for n in scene.layers if isinstance(n, (Label, Plot))]),
                )
            ]
        metrics[scene.page] = {
            **extra,
            "triggers": why,
            "contrast_repairs": colors,
            "candidates": len(candidates),
        }
        if len(candidates) == 1 and candidates[0].topology == "source":
            states = [(score, [*past, candidates[0]]) for score, past in states]
        else:
            paths = []
            for score, past in states:
                for c in candidates:
                    cost = score + c.cost
                    for distance, previous in enumerate(reversed(past[-3:]), 1):
                        if scene.page - previous.scene.page != distance:
                            break
                        if previous.topology != "source":
                            cost += penalty(previous, c) * [1, 0.56, 0.24][distance - 1]
                    paths.append((cost, [*past, c]))
            states = sorted(paths, key=lambda p: p[0])[:12]
    _, winner = min(states, key=lambda row: row[0])
    for c in winner:
        metrics[c.scene.page].update(
            region=c.region,
            topology=c.topology,
            folded_into_notes=c.archived,
            fit_cost=round(c.cost, 2),
        )
    return [c.scene for c in winner], metrics
