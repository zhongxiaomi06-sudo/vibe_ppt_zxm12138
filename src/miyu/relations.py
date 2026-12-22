"""Place semantic links by solving for the space their labels actually need."""

from itertools import pairwise

from .measure import columns, length
from .narrative import Block, Drawing, Label, Link, Narrative, Relation, _prepare
from .typography import LayoutError


def apply_links(spec: Narrative, links: list[Link] | None):
    if links is None:
        return spec
    copy = spec.model_copy(deep=True)
    targets = [
        t
        for scene in copy.scenes
        for t in scene.layers
        if isinstance(t, Relation) and t.host_editable
    ]
    if len(targets) != 1 or len(targets[0].links) != len(links):
        raise ValueError("需要唯一的宿主可改关系图，且路径数必须一致")
    targets[0].links = [Link.model_validate(link) for link in links]
    return copy


def _curve(color, points, stroke=1.8):
    xs, ys = zip(*points, strict=True)
    x, y = min(xs), min(ys)
    return Drawing(
        kind="vector",
        color=color,
        stroke=stroke,
        box=(x, y, max(0.1, max(xs) - x), max(0.1, max(ys) - y)),
        paths=[[(a - x, b - y) for a, b in points]],
        name="连接路径",
    )


def _dot(x, y, c, r):
    return Block(kind="oval", box=(x - r, y - r, 2 * r, 2 * r), color=c, name="节点")


def _label(t, box, pt, c, style="body"):
    serif = style == "headline"
    return Label(
        kind="text",
        text=t,
        box=box,
        role=style,
        size=pt,
        floor=max(14, int(pt * 0.78)),
        color=c,
        east="Songti SC" if serif else "PingFang SC",
        bold=style != "caption",
        name=t[:42],
    )


def _size(text, pt):
    return max(length(t, "PingFang SC", True, "Arial") for t in text.split("\n")) * pt * 1.06


def _score(items):
    score = 0
    for node in items:
        if isinstance(node, Label):
            size, lines = _prepare(node, node.box)
            score += size / node.size - 0.22 * (len(lines) - 1) + 0.01 * size
    return score


def _fork(rel, scale):
    x, y, w, h = rel.box
    links = rel.links
    n = len(links)
    step = h / n
    if w < 520 or step < 102:
        raise LayoutError("因果图没有足够的宽度或分支间距")
    demands = [
        max(_size(rel.origin, 26), _size(rel.context, 16)),
        max(max(_size(z.when, 21), _size(z.why, 16)) for z in links),
        max(_size(z.result, 31) for z in links),
    ]
    seam = min(w * 0.15, 134)
    a, b, c = columns(
        w - seam - 36,
        [d * scale + u * (1 - scale) for d, u in zip(demands, [218, 230, 235], strict=True)],
        [115, 135, 128],
        gap=0,
    )
    mid = y + h / 2
    junction = x + a
    lead = junction + seam
    end = x + w - c
    parts = [_curve(rel.ink, [(x, mid), (junction, mid)])]
    parts.append(_label(rel.origin, (x, mid - 0.48 * step, a, 0.44 * step), 26, rel.ink))
    if rel.context:
        parts.append(
            _label(rel.context, (x, mid + 0.04 * step, a, 0.34 * step), 16, rel.muted, "caption")
        )
    for j, (link, color) in enumerate(zip(links, rel.palette, strict=True)):
        yy = y + step * (j + 0.5)
        pts = [
            (junction + seam * t, mid + (yy - mid) * (3 * t * t - 2 * t * t * t))
            for t in (k / 44 for k in range(45))
        ]
        parts.extend(
            [
                _curve(color, pts + [(end - 28, yy)], 2),
                _curve(color, [(end - 37, yy - 5), (end - 27, yy), (end - 37, yy + 5)], 2),
                _label(link.when, (lead, yy - 0.425 * step, b, 0.39 * step), 21, color),
                _label(
                    link.why, (lead, yy + 0.03 * step, b, 0.31 * step), 16, rel.muted, "caption"
                ),
                _label(link.result, (end, yy - 0.42 * step, c, 0.84 * step), 31, color, "headline"),
            ]
        )
    parts.append(_dot(junction, mid, rel.ink, 5))
    return parts


def _sequence(rel, scale):
    x, y, w, h = rel.box
    n = len(rel.links)
    if w < 145 * n or h < 310:
        raise LayoutError("时间线没有足够的空间")
    demands = [max(_size(t.result, 28), _size(t.why, 17), _size(t.when, 18)) for t in rel.links]
    widths = columns(w, [d * scale + 220 * (1 - scale) for d in demands], [138] * n, gap=22)
    rail = []
    items = []
    cursor = x
    for i, (link, c, width) in enumerate(zip(rel.links, rel.palette, widths, strict=True)):
        # More than two observations use the full reading axis. Equal spacing
        # vertically denotes order only, never a quantitative change.
        yy = y + h * (0.38 - (i / (n - 1) - 0.5) * 0.25)
        rail.append((cursor + 8, yy))
        items.extend(
            [
                _dot(cursor + 8, yy, c, 7),
                _label(link.when, (cursor, yy - 62, width, 42), 18, c),
                _label(link.result, (cursor, yy + 16, width, 82), 28, rel.ink, "headline"),
                _label(link.why, (cursor, yy + 100, width, 52), 17, rel.muted, "caption"),
            ]
        )
        cursor += width + 22
    rail.append((x + w - 8, rail[-1][1]))
    line = []
    for (a, b), (d, e) in pairwise(rail):
        for u in (j / 46 for j in range(46)):
            line.append((a + (d - a) * u, b + (e - b) * u * u * (3 - 2 * u)))
    return [_curve(rel.muted, line + [rail[-1]], 1.35), *items]


def place(rel: Relation):
    variants = []
    for scale in (0, 0.45, 0.8, 1):
        try:
            parts = (_fork if rel.origin else _sequence)(rel, scale)
            variants.append((_score(parts), parts))
        except LayoutError:
            continue
    if not variants:
        raise LayoutError("关系图内容无法清晰排下，请缩短说明或扩大区域")
    return max(variants, key=lambda row: row[0])[1]
