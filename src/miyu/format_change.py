"""Classify measured adaptations of one source, without awarding creative credit."""

import re
from itertools import combinations
from math import hypot


def _rect(box, size):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return False
    if not all(type(n) in (float, int) and 0 <= n <= max(size) for n in box):
        return False
    x, y, w, h = box
    return min(w, h) > 0 and x + w <= size[0] and y + h <= size[1]


def _valid(row):
    if not isinstance(row, dict):
        return False
    digest, size = row.get("artwork_sha256"), row.get("size")
    boxes, text = row.get("boxes"), row.get("text")
    return (
        isinstance(digest, str)
        and re.fullmatch("[0-9a-f]{64}", digest)
        and isinstance(size, (list, tuple))
        and len(size) == 2
        and all(type(n) is int and 1 <= n <= 1_000_000 for n in size)
        and _rect(row.get("window"), (1, 1))
        and isinstance(boxes, dict)
        and "art" in boxes
        and all(
            isinstance(k, str) and k and _rect(v, size) and min(v[2:]) >= 1
            for k, v in boxes.items()
        )
        and isinstance(text, dict)
        and text.keys() == boxes.keys() - {"art"}
        and all(isinstance(t, str) and t.strip() for t in text.values())
    )


def _relation(a, b):
    """Compare only unambiguous row/column placements. Ignore diagonal pairs."""
    x, y, w, h = a
    u, v, s, t = b
    horizontal = "left" if x + w <= u else "right" if u + s <= x else None
    vertical = "above" if y + h <= v else "below" if v + t <= y else None
    return None if horizontal and vertical else horizontal or vertical


def _offset(row, a, b):
    x, y, w, h = row["boxes"][a]
    u, v, s, t = row["boxes"][b]
    width, height = row["size"]
    return ((x - u + (w - s) / 2) / width, (y - v + (h - t) / 2) / height)


def _similarity(a, b):
    """Check one uniform scale and translation, allowing canvas padding."""
    role, axis = max(((key, j) for key in a for j in (2, 3)), key=lambda pair: a[pair[0]][pair[1]])
    scale = b[role][axis] / a[role][axis]
    x, y = (b[role][j] - a[role][j] * scale for j in (0, 1))
    residual = max(
        abs(a[key][j] * scale + offset - b[key][j])
        for key in a
        for j, offset in enumerate((x, y, 0, 0))
    )
    return scale, [x, y], residual <= max(1.0, scale)


def classify_format_change(source, target):
    """Compare two observations from a verified source, never infer asset lineage.

    Callers supply the *original* artwork_sha256, canvas size, measured xywh
    boxes keyed by role (including art), text keyed by each non-art role,
    and window, a normalized xywh rectangle in original artwork coordinates.
    A supplied hash is a reference, not authentication. Crop describes a change
    of the visible source window, independent of whether text was also reflowed.
    """

    def unknown(reason):
        return {"kind": "unknown", "evidence": {"reason": reason}}

    if not _valid(source) or not _valid(target):
        return unknown("incomplete_or_invalid_measurements")
    if source["artwork_sha256"] != target["artwork_sha256"]:
        return unknown("different_artwork")
    if source["text"] != target["text"]:
        return unknown("different_copy_or_roles")

    windows = [list(r["window"]) for r in (source, target)]
    changed = windows[0] != windows[1]
    roles = sorted(source["boxes"])
    a, b = source["boxes"], target["boxes"]
    scale, translation, alike = _similarity(a, b)
    relations = []
    resized = []
    shift = 0.0
    for x, y in combinations(roles, 2):
        before, after = _relation(a[x], a[y]), _relation(b[x], b[y])
        if before and after and before != after:
            relations.append([x, y, before, after])
        ax, ay = _offset(source, x, y)
        bx, by = _offset(target, x, y)
        shift = max(shift, hypot(ax - bx, ay - by))
        # Relative scale has to change substantially, beyond pixel rounding.
        for j, label in ((2, "width"), (3, "height")):
            sx, sy = b[x][j] / a[x][j], b[y][j] / a[y][j]
            delta = abs(sx - sy) / max(sx, sy)
            if delta > 0.10 and delta * min(a[x][j], a[y][j], b[x][j], b[y][j]) > 2:
                resized.append([x, y, label])

    # Use the same 4% dead zone as composition_distance. A change in aspect
    # alone proves neither a reflow nor a crop.
    evidence = {
        "windows": windows,
        "window_changed": changed,
        "relations": relations,
        "relative_resize": resized,
        "max_relative_shift": round(shift, 6),
        "roles": roles,
    }
    if not alike and (relations or resized or shift > 0.04):
        kind = "reflow"
    elif changed:
        kind = "crop"
    elif alike:
        kind = "scale"
        evidence["scale"] = scale
        evidence["translation"] = translation
    else:
        kind = "unknown"
        evidence["reason"] = "no_clear_reflow_or_uniform_scale"
    return {"kind": kind, "evidence": evidence}
