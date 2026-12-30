"""Bounded, reversible corrections. Search proposals are never edited in place."""

from copy import deepcopy
from dataclasses import asdict, replace
from itertools import combinations
from math import hypot
from statistics import mean

from .quality_types import Box


def signature(scene):
    """Relative reading axes, independent of palette and absolute translation."""
    active = [n.box for n in scene.nodes if n.role not in {"background", "decor", "brand"}]
    return "".join(
        ("R" if b.cx > a.cx else "L")
        if abs(b.cx - a.cx) > abs(b.cy - a.cy)
        else ("D" if b.cy > a.cy else "U")
        for a, b in combinations(active, 2)
    )


def _distance(a, b):
    return sum(x != y for x, y in zip(a, b, strict=True)) / max(1, len(a))


def _bounded(b, width, height, pad=0):
    return replace(
        b, x=max(pad, min(b.x, width - pad - b.w)), y=max(pad, min(b.y, height - pad - b.h))
    )


def _clear(b, obstacle, width, height, margin):
    options = [
        replace(b, x=obstacle.x - b.w - margin),
        replace(b, x=obstacle.right + margin),
        replace(b, y=obstacle.y - b.h - margin),
        replace(b, y=obstacle.bottom + margin),
    ]
    return min(
        (v for v in options if _bounded(v, width, height) == v),
        key=lambda v: hypot(v.x - b.x, v.y - b.y),
        default=b,
    )


def repairs(scene, report, moves):
    """Apply measured deficits locally and offer substitutions separately from reflow."""
    by_id = {n.id: n for n in scene.nodes}
    w, h = scene.width, scene.height
    plan = deepcopy(moves)
    gap = min(w, h) * 0.017
    reasons = []
    for issue in report["issues"]:
        ids = issue["ids"]
        if not ids:
            continue
        n = by_id[ids[0]]
        k = issue["kind"]
        if k == "occlusion" and len(ids) > 1 and by_id[ids[1]].role == "decor":
            n = by_id[ids[1]]
        if n.locked and len(ids) > 1 and k in ("crowding", "collision"):
            n = by_id[ids[-1]]
        if n.locked or n.role == "background":
            continue
        old = plan.get(n.id, {})
        b = Box(**old["box"]) if "box" in old else n.box
        font = old.get("font", n.font)
        data = {}
        if k == "occlusion" and "halo" in issue:
            data["labelHalo"] = {**old.get("labelHalo", {}), str(issue["owner"]): issue["halo"]}
        elif k == "occlusion" and "border_shift" in issue:
            dx, dy = issue["border_shift"]
            b = replace(b, x=b.x + dx, y=b.y + dy)
        elif k == "contrast" and issue.get("suggested_color"):
            if "owner" in issue:
                data["runColors"] = {
                    **old.get("runColors", {}),
                    str(issue["owner"]): issue["suggested_color"],
                }
            else:
                data["color"] = issue["suggested_color"]
        elif k in ("outside", "edge"):
            pad = min(w, h) * 0.04
            dx = dy = 0
            if n.ink:
                dx = max(0, pad - min(r.x for r in n.ink)) + min(
                    0, w - pad - max(r.right for r in n.ink)
                )
                dy = max(0, pad - min(r.y for r in n.ink)) + min(
                    0, h - pad - max(r.bottom for r in n.ink)
                )
                b = replace(b, x=b.x + dx, y=b.y + dy)
            else:
                b = _bounded(b, w, h, pad)
        elif k in ("occlusion", "crowding", "collision") and len(ids) > 1:
            if k == "crowding" and "collision" in reasons:
                continue
            other = by_id[next(x for x in ids if x != n.id)]
            b = _clear(b, other.box, w, h, gap)
        elif k == "overflow" and font:
            # Recover height before reducing type. Never truncate content.
            add = issue["amount"] + 2
            b = replace(b, h=min(h - b.y, b.h + add), w=min(w - b.x, b.w + min(add, w * 0.06)))
            data["wrap"] = True
            if b.h - n.box.h < add * 0.9:
                font = max(0.84 * n.font, font * 0.92)
        elif k == "alignment" and len(ids) > 1 and n.text:
            other = by_id[ids[1]]
            delta = other.box.x - b.x
            if abs(delta) > 0.04 * w:
                continue
            b = replace(b, x=b.x + delta)
        elif k == "small" and font:
            font = min(font * 1.25, issue["target"])
            b = replace(b, h=max(b.h, font * 1.35))
        elif k == "hierarchy" and font:
            font = font * (1 + min(0.32, issue["amount"] * 0.42))
            b = replace(b, h=max(b.h, font * 1.35))
        else:
            continue
        if b != n.box or font != n.font or "wrap" in data:
            data.update(box=asdict(b), font=font, align=n.align)
        if data:
            reasons.append(k)
            plan[n.id] = {**old, **data}
    if plan == moves:
        return []
    changes = [(plan, tuple(dict.fromkeys(reasons)))]
    color = deepcopy(moves)
    for uid, p in plan.items():
        for key in ("color", "runColors"):
            if key in p:
                color[uid] = {**color.get(uid, {}), key: p[key]}
    if color != moves and color != plan:
        changes.append((color, ("contrast",)))
    return changes


def _cost(original, t):
    """Prefer the author on ties. Penalize moving stable anchors for marginal gains."""
    delta = []
    for x, y in zip(original.scene.nodes, t.scene.nodes, strict=True):
        delta.append(
            hypot((x.box.cx - y.box.cx) / t.scene.width, (x.box.cy - y.box.cy) / t.scene.height)
        )
    m = t.evidence["metrics"]
    penalty = 0.0
    if t.moves and not original.auto:
        penalty = min(8, max(delta) * 10 + mean(delta) * 7) + 0.35
        # Protect a deliberate quiet zone when the only gain is geometric.
        before = original.evidence["metrics"]["min_contrast"]
        after = m["min_contrast"]
        if before and after and before >= 7 and after < 7:
            penalty += 4 * (7 - after) / 4
    if original.auto and len(t.scene.nodes) > 1:
        penalty += (100 - m["small"]) / 12
        if 0 < m["text_fill"] < 0.065:
            penalty += 6 * (1 - m["text_fill"] / 0.065)
    return -t.evidence["score"] + penalty


def _crossings(scene):
    """Track border lines cutting through independent art, including wide panels."""
    objects = [n for n in scene.nodes if n.role in ("visual", "brand") and n.box.area]
    crossed = set()
    for rule in scene.nodes:
        if not any(rule.borders) or rule.role in ("background", "decor"):
            continue
        b = rule.box
        for art in objects:
            if art.id == rule.id or (rule.group and rule.group == art.group):
                continue
            r = art.box
            for side, width in enumerate(rule.borders):
                if not width:
                    continue
                axis = (b.y, b.right, b.bottom, b.x)[side]
                if side % 2:
                    inside = r.x + 1 < axis < r.right - 1
                    span = min(b.bottom, r.bottom) - max(b.y, r.y)
                else:
                    inside = r.y + 1 < axis < r.bottom - 1
                    span = min(b.right, r.right) - max(b.x, r.x)
                if inside and span > max(3, width):
                    crossed.add((rule.id, art.id, side))
    return crossed


def _protected(original, t):
    if len(original.scene.nodes) != len(t.scene.nodes):
        return False
    if not original.auto and _crossings(t.scene) - _crossings(original.scene):
        return False
    for a, b in zip(original.scene.nodes, t.scene.nodes, strict=True):
        if (a.id, a.text, a.role, a.group) != (b.id, b.text, b.role, b.group):
            return False
        if a.locked and (
            a.box != b.box or a.ink != b.ink or a.color != b.color or a.font != b.font
        ):
            return False
        if a.box.area > 0 and not b.box.area:
            return False
        if a.role in {"visual", "brand"} and a.box.area:
            if abs((b.box.w * a.box.h) / (a.box.w * b.box.h) - 1) > 0.015:
                return False
            if b.box.area < a.box.area * 0.32:
                return False
        if a.font and b.font < a.font * 0.69 and not original.auto:
            return False
    return True


def select(trials):
    """Hard defects cannot be traded for aesthetics. Offer only distinct, feasible options."""
    original = trials[0]
    feasible = [t for t in trials if not t.auto and not any(t.faults) and _protected(original, t)]
    if not feasible:
        return original, [original], "unresolved"
    order = sorted(feasible, key=lambda t: _cost(original, t))
    winner = order[0]
    reason = (
        "original"
        if winner is original
        else ("layout" if original.auto else "hard" if any(original.faults) else "quality")
    )
    choices = [winner]
    for t in order[1:]:
        if len(choices) >= 3:
            break
        if all(_distance(signature(t.scene), signature(c.scene)) >= 0.12 for c in choices):
            choices.append(t)
    return winner, choices, reason
