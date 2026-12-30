"""Reflow around protected native content without flattening or rerouting it."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from pydantic import ValidationError

from .narrative import Block, Drawing, H, Label, Matrix, Plot, Scene, W, _prepare
from .reading import connector, plain, readable, reference
from .typography import LayoutError


def _touches(a, b, pad=0):
    x, y, w, h = a
    i, j, u, v = b
    return min(x + w, i + u) + pad > max(x, i) and min(y + h, j + v) + pad > max(y, j)


def _inside(a, b):
    x, y, w, h = a
    i, j, u, v = b
    return i <= x and j <= y and x + w <= i + u and y + h <= j + v


def _margin(t):
    """Only one straight long stroke outside the main reading area can float."""
    if not 0 < t.stroke <= 4 or len(t.paths) != 1 or len(t.paths[0]) != 2:
        return False
    x, y, w, h = t.box
    (a, b), (c, d) = t.paths[0]
    return (
        h <= 6 and abs(b - d) < 0.01 and abs(a - c) >= W * 0.33 and (y + h <= 23 or y >= H - 29)
    ) or (w <= 6 and abs(a - c) < 0.01 and abs(b - d) >= H * 0.33 and (x + w <= 30 or x >= W - 30))


def release_margins(scene):
    rules = [n for n in scene.layers if isinstance(n, Drawing)]
    if not rules or not all(_margin(n) for n in rules):
        return scene, []
    layers = [n for n in scene.layers if not isinstance(n, Drawing)]
    if not layers or any(_touches(t.box, n.box, t.stroke / 2 + 1) for t in rules for n in layers):
        return scene, []
    return scene.model_copy(update={"layers": layers}), rules


def restore_margins(candidate, rules):
    if len(candidate.layers) + len(rules) > 145:
        return None
    if any(_touches(t.box, n.box, t.stroke / 2 + 1) for t in rules for n in candidate.layers):
        return None
    return candidate.model_copy(update={"layers": [*candidate.layers, *rules]})


@dataclass
class Local:
    scene: Scene
    colors: int = 0
    enlarged: int = 0
    groups: int = 0
    mode: str = "protected"


def _tune(t, paper, goal):
    # Never shrink a label, soften an authored contrast, or introduce extra lines.
    fg = readable(t.color, paper, 3.1 if t.size >= 25 else 4.5)
    safe = t.model_copy(update={"color": fg})
    if reference(t) or connector(t) or t.role in ("caption", "source") or goal <= t.size:
        return safe
    try:
        old, lines = _prepare(t, t.box)
    except LayoutError:
        return safe
    for size in range(goal, t.size, -1):
        trial = safe.model_copy(update={"size": size, "floor": size})
        try:
            actual, wrapped = _prepare(trial, t.box)
        except LayoutError:
            continue
        if actual > old and len(wrapped) <= len(lines):
            return trial
    return safe


def _stack(panel, ordered):
    """Use interior whitespace for a measured vertical stack, with fixed outer anchors."""
    x, y, w, h = panel.box
    if not 1 <= len(ordered) <= 6 or w < 110 or h < 58:
        return None
    if not all(
        _inside(t.box, panel.box) and not reference(t) and not connector(t) for t in ordered
    ):
        return None
    # Only a clear reading column with a shared left edge can be rearranged.
    if max(t.box[0] for t in ordered) - min(t.box[0] for t in ordered) > 12:
        return None
    if any(a.box[1] + a.box[3] > b.box[1] + 1 for a, b in pairwise(ordered)):
        return None
    if len({t.align for t in ordered}) != 1 or not any(t.size < 17 for t in ordered):
        return None
    if any(t.size > 40 or t.role in ("caption", "source") for t in ordered):
        return None
    gap = max(7, min(16, 0.065 * h))
    px = max(10, min(23, 0.07 * w))
    baseline = [_prepare(t, t.box) for t in ordered]
    for step in range(8):
        heights = []
        proposal = []
        for i, (t, (old, lines)) in enumerate(zip(ordered, baseline, strict=True)):
            headline = (
                t.bold
                or t.role in ("headline", "figure")
                or (i == 0 and len(ordered) > 1 and t.size > ordered[1].size)
            )
            target = max(t.size, (25 if headline else 20) - step)
            slot = (x + px, y, w - 2 * px, h)
            token = t.model_copy(
                update={
                    "box": slot,
                    "size": target,
                    "floor": target,
                    "color": readable(t.color, panel.color, 4.6),
                }
            )
            try:
                _, wrapped = _prepare(token, slot)
            except LayoutError:
                break
            # A tall panel can afford one more line, but never strand a single glyph.
            if (
                len(wrapped) > len(lines) + 1
                or target < old
                or (len(wrapped) > len(lines) and len(plain(wrapped[-1])) < 3)
            ):
                break
            heights.append(target * t.leading * len(wrapped) + 2)
            proposal.append(token)
        if len(proposal) != len(ordered):
            continue
        used = sum(heights) + gap * (len(ordered) - 1)
        if used > h - 20 or not any(
            t.size > u.size for t, u in zip(proposal, ordered, strict=True)
        ):
            continue
        pos = y + (h - used) / 2
        result = []
        for token, height in zip(proposal, heights, strict=True):
            box = (token.box[0], pos, token.box[2], height)
            _prepare(token, box)
            result.append(token.model_copy(update={"box": box}))
            pos += height + gap
        return result
    return None


def local_layout(scene):
    """Opaque panels act as independent containers. Shape geometry and z order stay fixed."""
    active = [t for t in scene.layers if isinstance(t, (Drawing, Matrix))]
    if not active:
        return None
    result = Local(scene)
    if not all(isinstance(t, (Block, Label, Drawing, Matrix, Plot)) for t in scene.layers):
        return result
    # Unlabelled broad traces can be plotted quantities. Do not reinterpret such artwork.
    if any(
        isinstance(t, Drawing)
        and not _margin(t)
        and (not t.stroke or (t.box[2] > 0.58 * W and any(len(path) > 2 for path in t.paths)))
        for t in active
    ):
        return result
    layers = list(scene.layers)
    modified = set()
    for index, frame in enumerate(layers):
        if (
            not isinstance(frame, Block)
            or frame.kind != "rect"
            or frame.box[2] * frame.box[3] > 0.60 * W * H
        ):
            continue
        members = [
            j
            for j, t in enumerate(layers)
            if j != index and _touches(frame.box, t.box, getattr(t, "stroke", 0) / 2)
        ]
        if not all(j > index and isinstance(layers[j], Label) for j in members):
            continue
        members.sort(key=lambda j: layers[j].box[1])
        try:
            new = _stack(frame, [layers[j] for j in members])
        except LayoutError:
            continue
        if new:
            for j, item in zip(members, new, strict=True):
                layers[j] = item
                modified.add(j)
            result.groups += 1
    for j, t in enumerate(layers):
        if j in modified or not isinstance(t, Label):
            continue
        paper = scene.background
        for i, s in enumerate(layers):
            if j == i or not _touches(t.box, s.box, getattr(s, "stroke", 0) / 2):
                continue
            if i < j and isinstance(s, Block) and s.kind == "rect" and _inside(t.box, s.box):
                paper = s.color
            else:
                break
        else:
            # Preserve a hierarchy for row keys without moving diagram anchors.
            strong = t.bold and t.box[1] > 0.12 * H and len(plain(t.text)) <= 16
            layers[j] = _tune(t, paper, max(t.size, 23 if strong else 18))
    for a, b in zip(scene.layers, layers, strict=True):
        if isinstance(a, Label):
            if not isinstance(b, Label) or a.text != b.text:
                raise LayoutError("局部排版没有完整保留原文")
            result.colors += int(a.color != b.color)
            result.enlarged += int(b.size > a.size)
    if result.colors or result.enlarged:
        try:
            result.scene = Scene.model_validate(
                {**scene.model_dump(), "layers": [t.model_dump() for t in layers]}
            )
        except ValidationError:
            return Local(scene)
        result.mode = "local"
    return result
