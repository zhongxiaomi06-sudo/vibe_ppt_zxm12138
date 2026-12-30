"""Check actual glyph projections and rendered ink, not only intended text frames."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from math import isfinite
from pathlib import Path

import pypdfium2 as pdf
from PIL import Image, ImageChops, ImageStat
from pptx import Presentation
from pptx.util import Mm
from pypdf import PdfReader

from .identity import GUIDES, SCALE, Brief, Layout
from .preview import PreviewError


def compact(t):
    return "".join(t.split())


def _native(path: Path, plans, brief):
    prs = Presentation(path)
    if (prs.slide_width, prs.slide_height) != (Mm(180), Mm(90)) or len(prs.slides) != len(plans):
        raise PreviewError("面宽、面高或页数与名单不符")
    for i, (s, p) in enumerate(zip(prs.slides, plans, strict=True), 1):
        expected = {"Event": brief.event, "Edition": brief.edition, "Identity": p.main}
        if p.sub:
            expected["Secondary"] = p.sub
        actual = [(t.name, t.text) for t in s.shapes if t.has_text_frame and t.text]
        if (
            actual != list(expected.items())
            or s.notes_slide.notes_text_frame.text != p.identity.raw
        ):
            raise PreviewError(f"第 {i} 页原生文字与输入不一致")
        for t in s.shapes:
            if (
                min(t.left, t.top) < -100
                or t.left + t.width > prs.slide_width + 100
                or t.top + t.height > prs.slide_height + 100
            ):
                raise PreviewError(f"第 {i} 页 {t.name} 图层越界")


def _line(bitmap, boxes):
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, bottom = max(b[2] for b in boxes), max(b[3] for b in boxes)
    if not all(isfinite(s) for s in (x, y, right, bottom)) or right <= x or bottom <= y:
        raise PreviewError("字形边界无效")
    crop = bitmap.crop((int(x) - 3, int(y) - 3, int(right) + 4, int(bottom) + 4))
    ink = crop.point(lambda v: 255 if v > 210 else 0)
    actual = ink.getbbox()
    if actual is None:
        raise PreviewError("文字存在但投影中没有可见笔画")
    left, top, r, b = actual
    a = left + int(x) - 3
    c = r + int(x) - 3
    density = ImageStat.Stat(ink.crop(actual)).mean[0] / 255
    weights = list(ink.resize((ink.width, 1), Image.Resampling.BOX).tobytes())
    if not sum(weights):
        raise PreviewError("文字占用为空")
    mass = sum(j * w for j, w in enumerate(weights)) / sum(weights) + int(x) - 3
    # Cap the influence of naturally asymmetric glyphs on optical centering.
    center = 0.8 * (a + c) / 2 + 0.2 * mass
    return {
        "left": a,
        "right": c,
        "top": top + int(y) - 3,
        "bottom": b + int(y) - 3,
        "height": b - top,
        "ink_fraction": round(density, 4),
        "optical_dx": round(center - 600, 2),
    }


def inspect_page(page, plan: Layout, brief: Brief):
    with closing(page.get_textpage()) as text:
        chars = []
        scale = 1200 / page.get_width()
        for i in range(text.count_chars()):
            c = text.get_text_range(i, 1)
            if not c.strip():
                continue
            l, b, r, t = text.get_charbox(i)
            chars.append((c, (l * scale, 600 - t * scale, r * scale, 600 - b * scale)))
    observed = "".join(letter for letter, _ in chars)
    expected = compact(brief.event + brief.edition + plan.identity.raw)
    base = {"route": plan.route, "size_pt": round(plan.size * SCALE, 2), "issues": []}
    if observed != expected:
        return {**base, "issues": ["rendered-text"], "cost": None}
    start = len(compact(brief.event + brief.edition))
    mid = start + len(compact(plan.main))
    rects = [r for _, r in chars]
    with closing(page.render(scale=scale)) as pixels:
        bitmap = pixels.to_pil().convert("RGB").resize((1200, 600), Image.Resampling.LANCZOS)
    mono = bitmap.convert("L")
    metrics = _line(mono, rects[start:mid])
    second = _line(mono, rects[mid:]) if mid < len(chars) else None
    final = second or metrics
    brand_bottom = max(z[3] for z in rects[:start] if z[1] < 150)
    gap = metrics["top"] - brand_bottom
    baseline = plan.accent - 13 - final["bottom"]
    issues = base["issues"]
    if gap < 18 or baseline < 12:
        issues.append("clearance")
    if second and second["top"] - metrics["bottom"] < 16:
        issues.append("line-collision")
    for line in (metrics, second):
        if not line:
            continue
        if line["left"] < 94 or line["right"] > 1106:
            issues.append("margin")
        if not 0.042 < line["ink_fraction"] < 0.86 or line["height"] < 26:
            issues.append("legibility")
    # Check that all projected identity glyphs actually have foreground ink.
    min_light = 255
    for l, t, r, b in rects[start:]:
        patch = mono.crop((int(l), int(t), int(r) + 1, int(b) + 1))
        min_light = min(min_light, patch.getextrema()[1])
    surround = (
        mono.crop((320, round(brand_bottom) + 4, 880, metrics["top"] - 3)) if gap > 10 else mono
    )
    hist = surround.histogram()
    bg = next(i for i in range(256) if sum(hist[: i + 1]) >= sum(hist) / 2)

    def linear(k):
        return k / 3294.6 if k <= 10 else ((k / 255 + 0.055) / 1.055) ** 2.4

    ratio = (linear(min_light) + 0.05) / (linear(bg) + 0.05)
    if ratio < 4.5:
        issues.append("weak-ink")
    span = metrics["right"] - metrics["left"]
    # Costs are for comparing candidates of this one identity, not a taste score.
    target = 165 if second else 192
    penalties = {
        "primary": max(0, 1 - metrics["height"] / target),
        "byline": abs(0.39 - second["height"] / metrics["height"]) if second else 1,
        "continuous": max(0, (860 - span) / 360),
        "breathing": max(0, (span - 919) / 102)
        + max(0, (34 - gap) / 34)
        + max(0, (26 - baseline) / 26),
        "ink": min(1, abs(metrics["optical_dx"]) / 36),
    }
    active = {
        g.name: round(penalties[g.name] * g.weight, 3)
        for g in GUIDES
        if g.when == "all" or plan.identity.role in g.when.split()
    }
    return {
        **base,
        "main": metrics,
        "secondary": second,
        "contrast": round(ratio, 2),
        "upper_gap": round(gap, 2),
        "stroke_gap": round(baseline, 2),
        "penalties": active,
        "cost": round(sum(active.values()), 3) if not issues else None,
        "pixel_sha256": sha256(bitmap.tobytes()).hexdigest(),
    }


def review(deck, render, plans, brief):
    _native(deck, plans, brief)
    with pdf.PdfDocument(render) as doc:
        if len(doc) != len(plans):
            raise PreviewError("渲染页数不符")
        results = []
        for i, p in enumerate(plans):
            with closing(doc[i]) as page:
                try:
                    results.append(inspect_page(page, p, brief))
                except PreviewError as e:
                    results.append({"route": p.route, "cost": None, "issues": [str(e)]})
        return results


def corrected(plan: Layout, report):
    """Bound one feedback step by the space left on each side."""

    def shift(line):
        if not line or abs(line["optical_dx"]) <= 2:
            return 0
        return round(
            max(-12, 104 - line["left"], min(12, 1096 - line["right"], -line["optical_dx"])), 1
        )

    line = report["main"]
    span = line["right"] - line["left"]
    change = min(1, 912 / span) if span > 922 else 1
    if plan.identity.role == "handle" and span < 884 and plan.size < 146:
        change = min(1.10, 910 / span)
    return replace(
        plan,
        shift=shift(line),
        second_shift=shift(report["secondary"]),
        size=round(plan.size * change, 2),
        tracking=round(plan.tracking * change, 2),
    )


def verify_sheet(path, faces, names):
    """Compare the folded sides with the approved projection at equal physical scale."""
    checks = []
    # Read object order independently. PDFium sorts mixed rotated scripts visually.
    objects = PdfReader(path)
    with pdf.PdfDocument(path) as sheet, pdf.PdfDocument(faces) as src:
        if len(sheet) != len(names) or len(src) != len(names):
            raise PreviewError("缺少印刷面")
        for i, name in enumerate(names):
            with closing(sheet[i]) as p, closing(src[i]) as q:
                labels = compact(objects.pages[i].extract_text())
                with closing(p.render(scale=840 / p.get_width())) as raster:
                    canvas = raster.to_pil().convert("RGB").resize((840, 1188))
                with closing(q.render(scale=720 / q.get_width())) as raster:
                    approved = raster.to_pil().convert("RGB").resize((720, 360))
            top = canvas.crop((60, 234, 780, 594)).transpose(Image.Transpose.ROTATE_180)
            bottom = canvas.crop((60, 594, 780, 954))

            def diff(image, approved=approved):
                error = ImageStat.Stat(ImageChops.difference(image, approved)).mean
                return round(sum(error) / 3, 3)

            delta = [diff(top), diff(bottom)]
            if max(delta) > 9 or labels.count(compact(name)) < 2:
                raise PreviewError(f"第 {i + 1} 页双面身份或方向校验失败 {delta}")
            checks.append({"page": i + 1, "front_back_mae": delta[::-1]})
    return checks
