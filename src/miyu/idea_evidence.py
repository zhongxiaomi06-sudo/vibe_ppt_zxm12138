"""Pairwise local review hints, never approval or grounds to discard work.

The text channel can miss paraphrases. The edge channel can confuse shared
outlines or recurring identity marks with a repeated idea. Both are advisory.
"""

import re
import unicodedata
from collections import Counter
from itertools import combinations, pairwise
from math import ceil, floor, isfinite, sqrt
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps

_SKIP_TERMS = (
    "a an the of with from in on at and or by for to style styled illustration vector poster "
    "minimalist minimal bold flat geometric linework watercolor watercolour gradient "
    "red orange yellow green blue purple pink white black gray grey monochrome"
)
_EN_SKIP = frozenset(_SKIP_TERMS.split())
_CN_STYLE = re.compile(
    r"黑白|单色|极简|简约|扁平|矢量|复古|水彩|油画|插画|海报|风格|配色|色调|渐变|"
    r"[红橙黄绿青蓝紫粉黑白灰]色"
)
_WORD = re.compile(r"[\u3400-\u9fff]|[a-z0-9]+", re.ASCII)


def _terms(idea):
    text = unicodedata.normalize("NFKC", idea).casefold()
    text = re.sub(r"#[a-f0-9]{3,8}\b", " ", text, flags=re.ASCII)
    words = [t for t in _WORD.findall(_CN_STYLE.sub(" ", text)) if t not in _EN_SKIP]
    # Adjacent terms preserve some relationships when the subject and object swap.
    return Counter(words) + Counter(pairwise(words))


def _edges(path, boxes):
    box = boxes.get("art") if isinstance(boxes, dict) else None
    if not (
        isinstance(box, (list, tuple))
        and len(box) == 4
        and all(type(v) in (int, float) and 0 <= v <= 4096 and isfinite(v) for v in box)
    ):
        raise ValueError("invalid artwork bounds")
    x, y, w, h = box
    with Image.open(path, formats=["PNG"]) as page:
        if (
            w < 1
            or h < 1
            or x + w > page.width
            or y + h > page.height
            or page.width * page.height > 8_500_000
        ):
            raise ValueError("invalid artwork bounds or proof size")
        image = page.crop((floor(x), floor(y), ceil(x + w), ceil(y + h))).convert("RGBA")
    image.thumbnail((320, 320), Image.Resampling.BOX)
    paper = Image.new("RGB", image.size, "white")
    paper.paste(image, mask=image.getchannel("A"))
    # Preserve both derivative axes. Blurring an unsigned edge sum can turn
    # horizontal and vertical stripes into the very same grey square.
    w, h = paper.size
    if w < 2 or h < 2:
        return None
    axes = []
    for dx, dy in ((1, 0), (0, 1)):
        high = paper.crop((dx, dy, w - 1 + dx, h - 1 + dy))
        low = paper.crop((0, 0, w - 1, h - 1))
        # RGB differences survive inversion and equal-luminance colors.
        r, g, b = ImageChops.difference(high, low).split()
        edges = ImageChops.lighter(r, ImageChops.lighter(g, b))
        axes.append(edges.point(lambda v: max(0, min(255, (v - 12) * 6))))
    bounds = ImageChops.lighter(*axes).getbbox()
    if not bounds:
        return None
    # Fit visible marks to a unit square. Center the intensities before
    # correlation to avoid treating the common ink density as shared detail.
    samples = bytearray()
    for axis in axes:
        crop = ImageOps.pad(axis.crop(bounds), (64, 64), method=Image.Resampling.BILINEAR)
        samples.extend(crop.filter(ImageFilter.GaussianBlur(1.5)).tobytes())
    mean = sum(samples) / len(samples)
    return [v - mean for v in samples]


def _signal(i, j, score, threshold, channel):
    risk = score is not None and score >= threshold
    return {
        "pair": [i + 1, j + 1],
        "risk": risk,
        "reason": ("insufficient_" if score is None else "similar_" if risk else "low_overlap_")
        + channel,
        "similarity": round(min(1.0, score or 0.0), 5),
    }


def plan_signals(ideas: list[str]) -> list[dict]:
    """Inspect three idea strings before illustration. Return no client text."""
    if len(ideas) != 3 or not all(isinstance(v, str) for v in ideas):
        raise ValueError("three idea strings required")
    terms = [_terms(text) for text in ideas]
    results = []
    for i, j in combinations(range(3), 2):
        a, b = terms[i], terms[j]
        dice = 2 * (a & b).total() / (a.total() + b.total()) if a and b else None
        results.append(_signal(i, j, dice, 0.70, "idea_terms"))
    return results


def render_signals(images: list[Path], boxes: list[dict]) -> list[dict]:
    """Compare normalized art-slot contours, separate from whole-page layout."""
    if len(images) != 3 or len(boxes) != 3:
        raise ValueError("three images and three artwork frames required")
    marks = [_edges(p, b) for p, b in zip(images, boxes, strict=True)]
    results = []
    for i, j in combinations(range(3), 2):
        a, b = marks[i], marks[j]
        score = None
        if a and b:
            scale = sqrt(sum(v * v for v in a) * sum(v * v for v in b))
            if scale:
                score = max(0.0, sum(x * y for x, y in zip(a, b, strict=True)) / scale)
        results.append(_signal(i, j, score, 0.82, "art_edges"))
    return results
