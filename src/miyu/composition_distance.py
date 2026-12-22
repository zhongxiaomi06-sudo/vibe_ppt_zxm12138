"""Compare two finished compositions. Check deliverability before counting a pair.

This measures spatial difference, not design quality. Both the locked layout and
the rendered marks must move or change scale. A new illustration inside an
unchanged layout is deliberately treated as another treatment of that layout.
"""

from math import hypot, isfinite, sqrt
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter


def _unit(value):
    return min(1.0, max(0.0, value))


def _roles(boxes, size):
    width, height = size
    roles = {}
    for role, rect in boxes.items():
        x, y, w, h = rect
        if not all(map(isfinite, rect)) or min(w, h) < 0:
            raise ValueError(f"Invalid composition box for {role}")
        if w and h:
            roles[role] = ((x + w / 2) / width, (y + h / 2) / height, w / width, h / height)
    return roles


def _geometry(a, b):
    # Missing roles are a completeness issue. Never count a deletion as a new layout.
    changes = {}
    for key in sorted(a.keys() & b.keys()):
        x, y, w, h = a[key]
        u, v, rw, rh = b[key]
        weight = sqrt(max(w * h, rw * rh))
        # Ignore small alignment corrections. A third of a page is a major move.
        move = _unit((hypot(x - u, y - v) - 0.04) / 0.29)
        # Height proxies text scale. Include both dimensions to catch a wide
        # strip becoming a narrow column at fixed area and center.
        change = max(abs(w - rw) / max(w, rw), abs(h - rh) / max(h, rh))
        scale = _unit((change - 0.10) / 0.55)
        changes[key] = (weight, move, scale, move + scale - move * scale)
    if not changes:
        return 0.0, 0.0, 0.0, {}

    # Retain a pronounced change to one major block among many small labels.
    weights = [item[0] for item in changes.values()]

    def aggregate(index):
        values = [item[0] * item[index] for item in changes.values()]
        return 0.7 * sum(values) / sum(weights) + 0.3 * max(values) / max(weights)

    return aggregate(3), aggregate(1), aggregate(2), {k: c[3] for k, c in changes.items()}


def _edges(path):
    """Unsigned local contrast catches even isoluminant boundaries. Discard hue."""
    with Image.open(path) as image:
        size = image.size
        rgba = image.convert("RGBA").resize((160, 160), Image.Resampling.BOX)
    paper = Image.new("RGB", rgba.size, "white")
    paper.paste(rgba, mask=rgba.getchannel("A"))
    # Unlike a zero-padded convolution the rank filters add no fake frame.
    upper = paper.filter(ImageFilter.MaxFilter(3))
    lower = paper.filter(ImageFilter.MinFilter(3))
    r, g, b = ImageChops.subtract(upper, lower).split()
    edges = ImageChops.lighter(ImageChops.lighter(r, g), b)
    # Suppress weak noise and cap contrast, so a heavier palette buys little.
    edges = edges.point(lambda n: min(255, max(0, n - 6) * 8))
    return size, edges.filter(ImageFilter.GaussianBlur(2))


def _grid(edges, n):
    return edges.resize((n, n), Image.Resampling.BOX).tobytes()


def _difference(a, b):
    delta = sum(abs(x - y) for x, y in zip(a, b, strict=True))
    return delta / max(1, sum(a) + sum(b))


def _local_change(edges_a, edges_b, a, b, changes):
    """Changed text can be a small fraction of the ink next to detailed artwork.

    Compare the same padded region on both renders, without realigning the
    individual objects. A changed graphic in a fixed box earns no local credit.
    """
    best = 0.0
    for key, amount in changes.items():
        if not amount:
            continue
        x, y, w, h = a[key]
        u, v, rw, rh = b[key]
        bounds = (
            min(x - w / 2, u - rw / 2) - 0.03,
            min(y - h / 2, v - rh / 2) - 0.03,
            max(x + w / 2, u + rw / 2) + 0.03,
            max(y + h / 2, v + rh / 2) + 0.03,
        )
        rect = tuple(round(_unit(n) * edges_a.width) for n in bounds)
        if rect[0] < rect[2] and rect[1] < rect[3]:
            first = _grid(edges_a.crop(rect), 12)
            second = _grid(edges_b.crop(rect), 12)
            best = max(best, amount * _difference(first, second))
    return best


def _center(grid, n):
    total = sum(grid)
    if not total:
        return None
    return (
        sum((i % n + 0.5) * v for i, v in enumerate(grid)) / total / n,
        sum((i // n + 0.5) * v for i, v in enumerate(grid)) / total / n,
    )


def compare_designs(a: Path, b: Path, boxes_a: dict, boxes_b: dict) -> dict:
    """Compare role -> [x, y, width, height] boxes in each PNG's own pixels.

    Distances are symmetric, bounded heuristics. The harmonic mean prevents a
    strong match in one channel from masking lack of evidence in the other.
    """
    size_a, edges_a = _edges(a)
    size_b, edges_b = _edges(b)
    roles_a, roles_b = _roles(boxes_a, size_a), _roles(boxes_b, size_b)
    geometry, position, scale, changes = _geometry(roles_a, roles_b)
    grid_a, grid_b = _grid(edges_a, 16), _grid(edges_b, 16)
    center_a, center_b = _center(grid_a, 16), _center(grid_b, 16)
    reasons = []
    if center_a is None or center_b is None:
        reasons.append("insufficient_visible_marks")
        focus = edge = regions = local = visual = 0.0
    else:
        focus = _unit(hypot(center_a[0] - center_b[0], center_a[1] - center_b[1]) / 0.3)
        edge = _difference(grid_a, grid_b)
        regions = _difference(_grid(edges_a, 6), _grid(edges_b, 6))
        local = _local_change(edges_a, edges_b, roles_a, roles_b, changes)
        visual = 0.35 * edge + 0.25 * regions + 0.15 * focus + 0.25 * local
    distance = 2 * geometry * visual / (geometry + visual) if geometry and visual else 0.0
    if geometry < 0.20:
        reasons.append("similar_role_layout")
    if visual < 0.10:
        reasons.append("similar_edge_layout")
    if not reasons and distance < 0.20:
        reasons.append("weak_combined_change")
    return {
        "distinct": not reasons,
        "geometry": round(geometry, 5),
        "position": round(position, 5),
        "scale": round(scale, 5),
        "visual": round(visual, 5),
        "edge": round(edge, 5),
        "regions": round(regions, 5),
        "local": round(local, 5),
        "focus": round(focus, 5),
        "distance": round(distance, 5),
        "reasons": reasons or ["role_and_render_changed"],
    }
