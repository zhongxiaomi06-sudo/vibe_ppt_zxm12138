"""Recover reading groups, without classifying by topic or generating new claims."""

from __future__ import annotations

import colorsys
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .narrative import Block, Label, Plot, Scene


def center(t):
    x, y, w, h = t.box
    return x + w * 0.5, y + h * 0.5


def contains(box, t):
    x, y, w, h = box
    a, b = center(t)
    return x <= a <= x + w and y <= b <= y + h


def envelope(items):
    x = min(item.box[0] for item in items)
    y = min(item.box[1] for item in items)
    return (
        x,
        y,
        max(t.box[0] + t.box[2] for t in items) - x,
        max(t.box[1] + t.box[3] for t in items) - y,
    )


@lru_cache(maxsize=1024)
def rgb(c):
    return tuple(int(c[i : i + 2], 16) / 255 for i in (0, 2, 4))


@lru_cache(maxsize=1024)
def brightness(c):
    def linear(x):
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    return sum(k * linear(x) for k, x in zip((0.2126, 0.7152, 0.0722), rgb(c), strict=True))


def contrast(a, b):
    x, y = sorted([brightness(a), brightness(b)])
    return (y + 0.05) / (x + 0.05)


def blend(c, d, t):
    return "".join(
        f"{round(255 * ((1 - t) * x + t * y)):02X}" for x, y in zip(rgb(c), rgb(d), strict=True)
    )


def readable(c, paper, target=4.5):
    if contrast(c, paper) >= target:
        return c
    end = max(("FFFFFF", "101419", "000000"), key=lambda v: contrast(v, paper))
    for j in range(1, 21):
        r = blend(c, end, j / 20)
        if contrast(r, paper) >= target:
            return r
    return end


def palette(scene):
    swatches = [s.color for s in scene.layers if isinstance(s, (Label, Block))]
    if not swatches:
        return ("17252C", "AD411D")

    def weight(c):
        _, light, sat = colorsys.rgb_to_hls(*rgb(c))
        return sat * (1 - abs(0.47 - light))

    ink = max(swatches, key=lambda c: contrast(c, scene.background))
    ig = readable(ink, scene.background, 8)
    accent = max(swatches, key=weight)
    if weight(accent) < 0.16:
        accent = ig
    return ig, readable(accent, scene.background, 3.2)


def plain(s):
    return re.sub(r"\s+", "", s)


def connector(t):
    return bool(re.fullmatch(r"[→←↓↑↔↕⟶⟵⇒⇐⇄⇌➜➝⟷＋+＝=×÷−&]+", plain(t.text)))


def reference(t):
    return t.role == "source" or (
        t.box[1] > 465
        and t.size <= 14
        and (
            len(plain(t.text)) < 9
            or re.search(r"(?i)^(来源|资料|数据出处|source|ref|https?://)", t.text.strip())
        )
    )


def numeral(t):
    s = plain(t.text)
    return (
        len(s) <= 23
        and re.search(r"\d", s)
        and t.size >= 28
        and (t.role == "figure" or sum(c.isdigit() for c in s) >= len(s) * 0.28)
    )


@dataclass
class Group:
    items: list
    box: tuple
    color: str | None = None

    @property
    def op(self):
        return (
            len(self.items) == 1 and isinstance(self.items[0], Label) and connector(self.items[0])
        )

    @property
    def chart(self):
        return isinstance(self.items[0], Plot)

    @property
    def peak(self):
        if self.chart:
            return 0
        return max(t.size for t in self.items)

    @property
    def volume(self):
        return sum(len(plain(t.text)) for t in self.items if isinstance(t, Label))


@dataclass
class Brief:
    raw: Scene
    head: Label
    kicker: list
    groups: list[Group]
    footer: list
    archived: list
    panels: int
    tight: int
    ink: str
    accent: str


def _pack(labels, regions):
    """Join by largest whitespace cuts within the original columns, then reading order."""
    items = []
    for panel in sorted(regions, key=lambda t: t.box[2] * t.box[3]):
        group = [t for t in labels if isinstance(t, Label) and contains(panel.box, t)]
        extent = (
            envelope(group)
            if group and any(isinstance(t, Plot) and contains(panel.box, t) for t in labels)
            else panel.box
        )
        if group:
            items.append(
                Group(sorted(group, key=lambda k: (k.box[1], k.box[0])), extent, panel.color)
            )
            labels = [t for t in labels if t not in group]
    for t in sorted(labels, key=lambda q: (q.box[1], q.box[0])):
        if isinstance(t, Label) and not connector(t):
            # Left aligned title plus its explanation without a backing rectangle.
            matches = [
                g
                for g in items
                if not (g.color or g.op or g.chart)
                and abs(g.box[0] - t.box[0]) < 30
                and abs(g.box[2] - t.box[2]) < max(70, t.box[2] * 0.28)
                and -2 <= t.box[1] - g.box[1] - g.box[3] <= 22
                and len(g.items) < 5
                and (t.size < g.peak or t.size >= 26 or g.peak < 17)
            ]
            if matches:
                g = matches[-1]
                g.items.append(t)
                g.box = envelope(g.items)
                continue
        items.append(Group([t], t.box))
    return items


def unpack(scene: Scene, can_archive: bool):
    # Curves, illustrations, matrices, typed relations and scales carry non-text
    # meaning. Leave them intact instead of mistaking them for card outlines.
    if any(not isinstance(t, (Block, Label, Plot)) for t in scene.layers):
        return None
    labels = [t for t in scene.layers if isinstance(t, Label)]
    plots = [t for t in scene.layers if isinstance(t, Plot)]
    if len(labels) < 4 or len(labels) > 65 or len(plots) > 1:
        return None
    heads = [t for t in labels if t.box[1] < 178 and t.size >= 23 and not connector(t)]
    if not heads:
        return None
    head = max(
        heads,
        key=lambda t: (
            t.size + (12 if t.role == "headline" else 0) + t.box[2] * 0.019 - t.box[1] * 0.09
        ),
    )
    if head.box[2] < 385 or head.box[1] + head.box[3] > 235:
        return None
    body = []
    kick = []
    footer = []
    archived = []
    rest = []
    for t in labels:
        if t is head:
            continue
        if reference(t):
            if (
                can_archive
                and len(plain(t.text)) > 12
                and ("http" in t.text or t.size < 13 or len(t.text) > 43)
            ):
                archived.append(t)
            else:
                footer.append(t)
        elif t.box[1] + t.box[3] * 0.5 < head.box[1] + head.box[3] * 0.42 and t.size <= 18:
            kick.append(t)
        else:
            rest.append(t)
    rects = [
        t
        for t in scene.layers
        if isinstance(t, Block)
        and t.kind == "rect"
        and t.box[2] >= 76
        and t.box[3] >= 32
        and t.box[2] * t.box[3] < 960 * 540 * 0.72
        and not contains(t.box, head)
        and any(contains(t.box, l) for l in rest)
    ]
    # Preserve bar arrays, plot guides, custom illustration silhouettes and networks.
    orphan = [
        b
        for b in scene.layers
        if isinstance(b, Block)
        and b.box[2] > 18
        and b.box[3] > 10
        and not any(contains(b.box, l) for l in labels)
    ]
    if len(orphan) >= 2 or any(o.kind == "oval" and o.box[3] > 55 for o in orphan):
        return None
    if any(t.kind == "oval" and t.box[2] > 70 and t.box[3] > 70 for t in scene.layers):
        return None
    for t in rest:
        # Only redundant prose already present verbatim in notes can be folded.
        if (
            can_archive
            and t.size < 16
            and len(plain(t.text)) >= 28
            and not re.search(r"\d", t.text)
            and plain(t.text) in plain(scene.notes or "")
        ):
            archived.append(t)
        else:
            body.append(t)
    groups = _pack([*body, *plots], rects)
    tight = sum(1 for t in body if t.size <= 15 and not connector(t))
    if not groups or len(groups) > 22 or len(kick) > 4 or len(footer) > 4:
        return None
    return Brief(scene, head, kick, groups, footer, archived, len(rects), tight, *palette(scene))


def fingerprint(scene):
    labels = [
        k
        for k in scene.layers
        if isinstance(k, Label) and k.size >= 23 and k.box[1] < 180 and k.box[2] >= 385
    ]
    return (
        tuple(int(v / 24) for v in max(labels, key=lambda k: k.box[2] * k.size).box[:2])
        if labels
        else None
    )


def pressure(scenes):
    counts = Counter(filter(None, (fingerprint(s) for s in scenes)))
    return {s.page: counts[fingerprint(s)] for s in scenes}
