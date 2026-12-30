"""Content-neutral evaluation of a single 2D composition.

Hard counters gate delivery. The soft score ranks comparable alternatives for one
piece of content only. The rules deliberately allow ranges, not one ideal grid.
"""

from collections import Counter, defaultdict
from dataclasses import replace
from itertools import combinations, pairwise
from math import hypot, sqrt
from statistics import mean, median

from .quality_pixels import Evidence
from .quality_types import Box, Scene

HARD = ("missing", "outside", "overflow", "collision", "occlusion", "contrast")

# Each soft rule explains both its intent and where the evidence is weak.
RULES = {
    "hierarchy": (23, "主张或关键数据承担焦点", "没有明确主次时不按字号强行排序"),
    "alignment": (14, "阅读单元共享边线、中心线或基线", "独立插图与自由装饰不要求对齐"),
    "rhythm": (10, "同类连续单元形成稳定间隔", "不跨列或跨角色强制等距"),
    "proximity": (14, "组内说明应靠近所属内容", "无显式分组不推测远近关系"),
    "balance": (12, "按实际明暗和色彩变化估计光学重心", "保留非对称构图的容差"),
    "density": (8, "控制内容拥挤与过度缩聚", "大幅主体和稀疏单题允许更多留白"),
    "crowding": (8, "给相邻内容保留呼吸空间", "已分组的连续元素可更紧凑"),
    "edge": (6, "正文和品牌远离画面截断区", "允许装饰和图像出血"),
    "small": (5, "按画幅检查过小的文字", "附记和来源可以采用较低字号"),
    "fineprint": (11, "以可见行长估计小字负担，包含图解和复合面板", "窄标签和印刷打样允许较小字号"),
}


def _clamp(x):
    return min(1.0, max(0.0, x))


def _text(n):
    return bool(n.text.strip()) and n.role not in {"visual", "brand", "background", "decor"}


def _bounds(n):
    if not n.ink:
        return n.box
    x = min(b.x for b in n.ink)
    y = min(b.y for b in n.ink)
    return Box(x, y, max(b.right for b in n.ink) - x, max(b.bottom for b in n.ink) - y)


def _distance(a, b):
    return hypot(max(0, a.x - b.right, b.x - a.right), max(0, a.y - b.bottom, b.y - a.bottom))


def _overlap(a, b):
    if min(a.area, b.area) <= 0:
        return 0.0
    w = min(a.right, b.right) - max(a.x, b.x)
    h = min(a.bottom, b.bottom) - max(a.y, b.y)
    # Ignore hairline differences and slight font ascender/descender overlap.
    if w <= 1 or h <= max(1, min(a.h, b.h) * 0.16):
        return 0.0
    return w * h / min(a.area, b.area)


def _collision(a, b):
    if _text(a) and _text(b):
        return max(
            (_overlap(x, y) for x in (a.ink or (a.box,)) for y in (b.ink or (b.box,))), default=0.0
        )
    # A full image behind a caption is often intentional. Small locked marks
    # reserve their box, while the pixel test handles art with transparent gaps.
    for fixed, text in ((a, b), (b, a)):
        if fixed.role == "brand" and fixed.locked and _text(text):
            return max((_overlap(x, fixed.box) for x in (text.ink or (text.box,))), default=0.0)
    return 0.0


def _border_hit(owner, text, issue):
    if not any(owner.borders) or not text.ink:
        return
    b = owner.box
    for side, width in enumerate(owner.borders):
        if not width:
            continue
        horizontal = side in (0, 2)
        edge = (b.y + width / 2, b.right - width / 2, b.bottom - width / 2, b.x + width / 2)[side]
        for line in text.ink:
            left, right, lo, hi = (
                (max(b.x, line.x), min(b.right, line.right), line.y, line.bottom)
                if horizontal
                else (max(b.y, line.y), min(b.bottom, line.bottom), line.x, line.right)
            )
            inset = max(1, (hi - lo) * 0.18)
            if right - left < 3 or not lo + inset < edge < hi - inset:
                continue
            gap = max(3, 0.19 * line.h) + width
            shift = hi - edge + gap if side in (0, 3) else lo - edge - gap
            issue(
                "occlusion",
                [owner.id, text.id],
                abs(shift),
                border_shift=(0, shift) if horizontal else (shift, 0),
            )
            return


def _grid(a, b):
    return min(
        abs(a.x - b.x),
        abs(a.cx - b.cx),
        abs(a.right - b.right),
        abs(a.y - b.y),
        abs(a.cy - b.cy),
        abs(a.bottom - b.bottom),
    )


def _rhythm(nodes, boxes, unit, issue):
    # Detect repeated rows/columns by a shared rail. Compare clear gaps rather
    # than pitches, since two descriptions can have different line counts.
    tracks = defaultdict(list)
    for n in nodes:
        if not _text(n):
            continue
        b = boxes[n.id]
        for axis, pos in (("x", b.x), ("y", b.y)):
            tracks[(n.role, axis, round(pos / (0.018 * unit)))].append(n.id)
    penalties = []
    for (_, axis, _), ids in tracks.items():
        if len(ids) < 3:
            continue
        ids.sort(key=lambda k: boxes[k].y if axis == "x" else boxes[k].x)
        gaps = []
        for i, j in pairwise(ids):
            a, b = boxes[i], boxes[j]
            gaps.append(b.y - a.bottom if axis == "x" else b.x - a.right)
        if min(gaps) < 0:
            continue
        ref = median(gaps)
        spread = mean(abs(g - ref) for g in gaps) / max(0.02 * unit, ref)
        if spread > 0.35:
            issue("rhythm", ids, spread)
        penalties.append(_clamp((spread - 0.08) / 0.65))
    return mean(penalties) if penalties else 0.0


def _hierarchy(nodes, issue):
    active = [n for n in nodes if _text(n) and n.font > 0]
    focus = [n for n in active if n.role in ("title", "metric")]
    rest = [n for n in active if n not in focus]
    if not focus or not rest:
        return 0.0

    def height(n):
        return n.font * (1.12 if n.bold else 1)

    main = max(focus, key=height)
    other = max(rest, key=height)
    ratio = height(main) / max(1, median(height(n) for n in rest))
    competition = height(main) / max(1, height(other))
    weak = max(_clamp((1.72 - ratio) / 0.85), _clamp((1.2 - competition) / 0.7))
    # A caption beating the main title is evidence even on a metric-led page.
    titles = [n for n in active if n.role == "title"]
    if titles:
        weak = max(weak, _clamp((1.12 - height(max(titles, key=height)) / height(other)) / 0.6))
    if weak > 0.12:
        issue("hierarchy", [main.id, other.id], weak, ratio=round(ratio, 3))
    return weak


def _frame(scene, nodes, boxes, evidence, issue):
    # Geometry provides a fallback when a raster is unavailable and limits
    # the influence of high-frequency texture when the picture is very busy.
    w, h = scene.width, scene.height
    masses = []
    for n in nodes:
        b = boxes[n.id]
        amount = sum(l.area for l in n.ink) if n.ink else b.area
        ink = amount * (1.17 if n.bold else 1) if _text(n) else min(amount * 0.47, w * h * 0.23)
        masses.append((b.cx / w, b.cy / h, sqrt(max(0, ink))))
    total = sum(t[2] for t in masses) or 1.0
    x, y = [sum(row[i] * row[2] for row in masses) / total for i in (0, 1)]
    if evidence.mass:
        x = 0.35 * x + 0.65 * evidence.mass[0]
        y = 0.35 * y + 0.65 * evidence.mass[1]
    deviation = hypot(x - 0.5, y - 0.48)
    balance = _clamp((deviation - 0.085) / 0.32)
    if balance > 0.26:
        issue("balance", [], deviation)
    # A large visual is not text density. A cover is allowed to be sparse.
    text = sum(
        sum(line.area for line in n.ink) if n.ink else n.box.area for n in nodes if _text(n)
    ) / (w * h)
    density = _clamp((text - 0.42) / 0.37)
    if len(nodes) >= 3:
        drawn = sum(b.area for b in boxes.values()) / (w * h)
        density = max(density, _clamp((0.13 - drawn) / 0.13))
    if evidence.detail is not None:
        density = max(density, _clamp((evidence.detail - 0.68) / 0.32))
    if density > 0.2:
        issue("density", [], density, text_fill=round(text, 3))
    return (
        balance,
        density,
        {
            "center": [round(x, 4), round(y, 4)],
            "text_fill": round(text, 4),
            "detail": None if evidence.detail is None else round(evidence.detail, 4),
        },
    )


def _fineprint(fragments, unit, issue):
    """A wrapper with 24px type can contain dozens of unreadable 9px annotations."""
    total = tiny = 0
    owners = Counter()
    floor = unit * 0.019
    for fragment in fragments or ():
        box = fragment["box"]
        size = min(fragment["font"], box["h"])
        if size <= 0:
            continue
        length = box["w"] / size
        total += length
        if size < floor:
            pressure = length * _clamp((floor - size) / (floor * 0.34))
            tiny += pressure
            owners[fragment["id"]] += pressure
    # A few label-sized words are acceptable. Penalize long passages and
    # repeated labels independently of the number of DOM spans used.
    load = _clamp((tiny - 14) / max(42, total * 0.46))
    if load > 0.12:
        issue("fineprint", [k for k, _ in owners.most_common(5)], load, target=round(floor, 2))
    return load


def evaluate(scene: Scene, image=None, *, backdrop=None, fragments=None) -> dict:
    """Evaluate CSS-pixel geometry, optionally using aligned RGB proof and underlay."""
    w, h = scene.width, scene.height
    if min(w, h) <= 0 or len({n.id for n in scene.nodes}) != len(scene.nodes):
        raise ValueError("需要非空画幅和唯一节点标识")
    hard = dict.fromkeys(HARD, 0)
    issues = []

    def issue(kind, ids, amount, **extra):
        if kind in hard:
            hard[kind] += 1
        issues.append(dict(kind=kind, ids=list(ids), amount=round(amount, 4), **extra))

    proof = Evidence(scene, image, backdrop)
    unit = min(w, h)
    content = [n for n in scene.nodes if n.role not in {"decor", "background"}]
    boxes = {n.id: _bounds(n) for n in content}
    texts = [n for n in content if _text(n)]
    if not content:
        issue("missing", [], 1)
    edge = small = 0.0
    for n in content:
        b = boxes[n.id]
        if not b.area or (n.role not in {"visual", "brand"} and not _text(n)):
            issue("missing", [n.id], 1)
            continue
        clear = min(b.x, b.y, w - b.right, h - b.bottom)
        if clear < -1 and (
            n.role != "visual" or b.right <= 0 or b.bottom <= 0 or b.x >= w or b.y >= h
        ):
            issue("outside", [n.id], -clear)
        if n.overflow > 1:
            issue("overflow", [n.id], n.overflow)
        if n.role != "visual":
            target = unit * 0.035
            if clear < target:
                issue("edge", [n.id], target - clear)
                edge = max(edge, _clamp((target - clear) / target))
        if _text(n):
            floor = unit * (
                {"title": 0.043, "meta": 0.016, "source": 0.015, "label": 0.017}.get(n.role, 0.021)
            )
            if 0 < n.font < floor:
                issue("small", [n.id], floor - n.font, target=round(floor, 2))
                small = max(small, _clamp((floor - n.font) / (0.45 * floor)))
            if fragments is None:
                proof.inspect(n, issue)

    # Range measurement includes inline emphasis and text in graphics. Keep
    # independent colours apart: a legible sibling cannot rescue invisible ink.
    inspected = set()
    if fragments is not None:
        nodes = {n.id: n for n in content}
        for frag in fragments:
            n = nodes[frag["id"]]
            b = Box(**frag["box"])
            if min(b.x, b.y, w - b.right, h - b.bottom) < -1 and not _text(n):
                issue("outside", [n.id], 1)
            prior = proof.checked
            proof.annotation(frag, b, issue)
            first_issue = len(issues)
            proof.inspect(
                replace(
                    n, text="x", ink=(b,), font=frag["font"], bold=frag["bold"], color=frag["color"]
                ),
                issue,
            )
            if proof.checked > prior:
                inspected.add(n.id)
            for flag in issues[first_issue:]:
                if flag["kind"] == "contrast" and "owner" in frag:
                    flag["owner"] = frag["owner"]
        for n in texts:
            if not n.ink and n.box.area:
                issue("missing", [n.id], 1)

    close = {}
    for a, b in combinations(content, 2):
        _border_hit(a, b, issue)
        _border_hit(b, a, issue)
        amount = _collision(a, b)
        if amount > 0.02:
            issue("collision", [a.id, b.id], amount)
        if not (_text(a) and _text(b)):
            continue
        gap = min(_distance(x, y) for x in (a.ink or (a.box,)) for y in (b.ink or (b.box,)))
        same = a.group and a.group == b.group
        need = min(0.023 * unit, max(2, min(a.font, b.font) * (0.15 if same else 0.3)))
        if gap < need:
            issue("crowding", [a.id, b.id], need - gap)
            for n in (a, b):
                close[n.id] = max(close.get(n.id, 0), 1 - gap / need)

    offsets = []
    for a in texts:
        others = [n for n in texts if n != a]
        if not others:
            continue
        nearest = min(others, key=lambda n: _grid(boxes[a.id], boxes[n.id]))
        d = _grid(boxes[a.id], boxes[nearest.id])
        offsets.append(_clamp((d - 0.004 * unit) / (0.044 * unit)))
        if d > 0.023 * unit:
            issue("alignment", [a.id, nearest.id], d)
    relations = []
    groups = Counter(n.group for n in content if n.group)
    for a in content:
        if not a.group or groups[a.group] < 2:
            continue
        related = [n for n in content if n != a and n.group == a.group]
        unrelated = [n for n in content if n.group and n.group != a.group]

        def distance(n, origin=boxes[a.id]):
            return _distance(origin, boxes[n.id])

        friend = min(related, key=distance)
        limit = min([0.23 * unit] + [distance(n) + 0.015 * unit for n in unrelated])
        bad = _clamp((distance(friend) - limit) / (0.12 * unit))
        if bad > 0.15:
            issue("proximity", [a.id, friend.id], distance(friend) - limit)
        relations.append(bad)

    balance, density, observed = _frame(scene, content, boxes, proof, issue)
    costs = {
        "balance": balance,
        "density": density,
        "edge": edge,
        "small": small,
        "fineprint": _fineprint(fragments, unit, issue),
        "alignment": mean(offsets) if offsets else 0.0,
        "rhythm": _rhythm(texts, boxes, unit, issue),
        "crowding": sum(close.values()) / max(1, len(texts)),
        "hierarchy": _hierarchy(texts, issue),
        "proximity": mean(relations) if relations else 0.0,
    }
    metrics = {k: round(100 * (1 - p), 2) for k, p in costs.items()}
    metrics.update(
        observed,
        contrast_checked=proof.checked,
        contrast_unknown=(
            len(texts) - proof.checked
            if fragments is None
            else sum(n.id not in inspected for n in texts)
        ),
        min_contrast=round(proof.worst, 3) if proof.worst is not None else None,
    )
    score = sum(metrics[k] * rule[0] for k, rule in RULES.items()) / sum(
        rule[0] for rule in RULES.values()
    )
    return {
        "hard": hard,
        "score": round(score, 3) if content else 0.0,
        "metrics": metrics,
        "issues": issues,
    }
