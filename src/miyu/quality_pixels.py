"""Rendered evidence. An object rectangle is not an opaque silhouette."""

import re
from collections import Counter
from math import ceil, floor

from PIL import Image, ImageChops, ImageFilter

from .quality_types import Box
from .reading import contrast, readable


def _change(first, second):
    r, g, b = ImageChops.difference(first, second).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def pixel_weight(image):
    """Coarse visual mass from local colour contrast, including non-text marks."""
    small = (
        image.copy()
        if max(image.size) <= 96
        else image.resize(
            tuple(max(1, round(v * 96 / max(image.size))) for v in image.size), Image.Resampling.BOX
        )
    )
    energy = _change(small, small.filter(ImageFilter.GaussianBlur(2)))
    w, h = small.size
    values = energy.tobytes()
    # Ignore raster noise. Bound the influence of very bright isolated pixels.
    weights = [min(96, max(0, v - 4)) for v in values]
    total = sum(weights)
    if not total:
        return None, 0.0
    x = sum((i % w + 0.5) * v for i, v in enumerate(weights)) / total / w
    y = sum((i // w + 0.5) * v for i, v in enumerate(weights)) / total / h
    return (x, y), sum(v >= 14 for v in weights) / len(values)


def _quantile(samples, fg):
    """Weakest decile of local colour contrast, not a page average."""
    ranked = sorted((contrast(fg, bg), bg) for bg in samples)
    return ranked[len(ranked) // 10]


def _best_color(fg, bg, samples, target):
    choices = {fg, readable(fg, bg, target), "000000", "FFFFFF"}
    viable = [c for c in choices if _quantile(samples, c)[0] >= target]
    if viable:
        return "#" + min(viable, key=lambda c: (c != readable(fg, bg, target), c))
    improved = max(choices, key=lambda c: (_quantile(samples, c)[0], c))
    if _quantile(samples, improved)[0] > _quantile(samples, fg)[0] + 0.1:
        return "#" + improved
    return None


class Evidence:
    """Scores belong to this render only. Scaling a proof for a high-DPI export is valid."""

    def __init__(self, scene, image, backdrop):
        self.mass = None
        self.detail = None
        self.base = None
        self.checked = 0
        self.worst = None
        self.art = [n for n in scene.nodes if n.role in {"visual", "decor", "brand"}]
        if backdrop is not None and (image is None or image.size != backdrop.size):
            raise ValueError("文字和底图必须使用同一投影尺寸")
        if image is None:
            return
        rgb = image.convert("RGB") if image.mode != "RGB" else image
        self.sx = rgb.width / scene.width
        self.sy = rgb.height / scene.height
        if min(self.sx, self.sy) <= 0 or abs(self.sx - self.sy) > max(
            1 / scene.width, 1 / scene.height
        ):
            raise ValueError("投影宽高比与画幅不符")
        self.mass, self.detail = pixel_weight(rgb)
        if backdrop is not None:
            self.base = backdrop.convert("RGB") if backdrop.mode != "RGB" else backdrop
            self.delta = _change(rgb, self.base).point(lambda d: 255 if d > 6 else 0)

    def _rect(self, box):
        x = max(0, floor(box.x * self.sx))
        y = max(0, floor(box.y * self.sy))
        end_x = min(self.base.width, ceil(box.right * self.sx))
        end_y = min(self.base.height, ceil(box.bottom * self.sy))
        return (x, y, end_x, end_y) if x < end_x and y < end_y else None

    def _cover(self, art, line, rect, ink):
        """Flag a local drop in glyph coverage only over a visible graphic."""
        b = art.box
        x, y = max(line.x, b.x), max(line.y, b.y)
        w, h = min(line.right, b.right) - x, min(line.bottom, b.bottom) - y
        if w < max(3, 0.36 * line.h) or h < 0.45 * line.h:
            return None
        cut = self._rect(Box(x, y, w, h))
        if not cut:
            return None
        visible = self.delta.crop(cut)
        coverage = visible.histogram()[255] / (visible.width * visible.height)
        fraction = (visible.width * visible.height) / ((rect[2] - rect[0]) * (rect[3] - rect[1]))
        if fraction > 0.85 or ink < 0.025 or coverage > 0.12 * ink:
            return None  # An entire artboard under text is not an obstruction.
        patch = self.base.crop(cut).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        mean = self.base.crop(rect).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
        if max(abs(a - b) for a, b in zip(patch, mean, strict=True)) < 24:
            return None
        return fraction

    def inspect(self, node, issue):
        if self.base is None or not node.ink or not node.text.strip():
            return
        fg = node.color.lstrip("#").upper()
        known = bool(re.fullmatch("[A-F0-9]{6}", fg))
        swatches = Counter()
        pixels = glyphs = 0
        obstructed = {}
        for line in node.ink:
            rect = self._rect(line)
            if not rect:
                continue
            visible = self.delta.crop(rect)
            area = visible.width * visible.height
            count = visible.histogram()[255]
            pixels += area
            glyphs += count
            for art in self.art:
                if art.id != node.id and (amount := self._cover(art, line, rect, count / area)):
                    obstructed[art.id] = amount
            if not known:
                continue
            under = self.base.crop(rect)
            # Sample behind painted glyphs; for invisible ink, also sample the line.
            sz = (min(48, visible.width), min(12, visible.height))
            shade = under.resize(sz, Image.Resampling.BOX).tobytes()
            mask = visible.resize(sz, Image.Resampling.BOX).tobytes()
            for i, v in enumerate(mask):
                if v >= 4 or count == 0:
                    swatches[shade[3 * i : 3 * i + 3].hex().upper()] += 1
        for uid, amount in obstructed.items():
            issue("occlusion", [node.id, uid], amount)
        if pixels and not glyphs and not swatches:
            issue("missing", [node.id], 1)
        if not pixels or not swatches:
            return
        self.checked += 1
        samples = list(swatches.elements())
        ratio, bg = _quantile(samples, fg)
        self.worst = ratio if self.worst is None else min(self.worst, ratio)
        target = 3.0 if node.font >= 24 or (node.bold and node.font >= 18.67) else 4.5
        if ratio + 0.001 < target:
            chosen = _best_color(fg, bg, samples, target)
            issue(
                "contrast",
                [node.id],
                target - ratio,
                ratio=round(ratio, 3),
                target=target,
                **({"suggested_color": chosen} if chosen else {}),
            )
        elif not glyphs:
            issue("missing", [node.id], 1)

    def annotation(self, frag, box, issue):
        """Check for a high-contrast foreground stroke behind SVG annotation ink."""
        if self.base is None or not frag.get("svg") or not frag["color"]:
            return
        rect = self._rect(box)
        if not rect or box.w < 12 or box.h < 5:
            return
        # Bounded sampling. Only a clearly dominant flat surface is suitable
        # for a local text outline. Gradients and textured art stay untouched.
        region = self.base.crop(rect)
        sz = (min(region.width, 120), min(region.height, 36))
        region = region.resize(sz, Image.Resampling.BOX)
        mask = self.delta.crop(rect).resize(sz, Image.Resampling.BOX)
        rgb = list(
            region.get_flattened_data()
            if hasattr(region, "get_flattened_data")
            else region.getdata()
        )
        # A lightly dithered or antialiased background is still one tone.
        mode, _ = Counter(rgb).most_common(1)[0]
        matches = sum(max(abs(p[j] - mode[j]) for j in range(3)) <= 15 for p in rgb)
        if matches / len(rgb) < 0.52:
            return
        base = bytes(mode).hex().upper()
        fg = frag["color"][1:]
        if contrast(fg, base) < 3:
            return
        sampled = [px for px, v in zip(rgb, mask.tobytes(), strict=True) if v > 16]
        bad = sum(
            contrast(bytes(px).hex(), base) > 2.1 and contrast(bytes(px).hex(), fg) < 2.6
            for px in sampled
        )
        if bad >= max(3, len(sampled) * 0.022):
            issue(
                "occlusion",
                [frag["id"]],
                bad / max(1, len(sampled)),
                owner=frag["owner"],
                halo="#" + base,
            )
