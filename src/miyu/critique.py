"""Offline, reproducible checks on actual slides rendered by Office or Impress."""

from __future__ import annotations

import argparse
import hashlib
import json
import unicodedata
from collections import Counter
from contextlib import closing
from itertools import combinations
from math import ceil, floor
from pathlib import Path
from statistics import median
from zipfile import BadZipFile

import pypdfium2 as pdfium
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.exc import PythonPptxError
from pypdfium2 import raw


def _compact(value):
    return "".join(unicodedata.normalize("NFKC", value).split()).replace("\u00ad", "")


def _occupancy(raster):
    """Record local variation irrespective of the direction of contrast."""
    image = raster.resize((480, 270), Image.Resampling.BILINEAR)
    mask = 0
    for y in range(0, 270, 15):
        for x in range(0, 480, 15):
            tile = image.crop((x, y, x + 15, y + 15))
            active = any(high - low >= 22 for low, high in tile.getextrema())
            mask = (mask << 1) | active
    return f"{mask:0144x}", round(1 - mask.bit_count() / 576, 4)


def _similarity(first, second):
    """Dice similarity on the occupied tiles. Two blank slides have no evidence."""
    a, b = (int(page["occupancy"], 16) for page in (first, second))
    return round(2 * (a & b).bit_count() / max(1, a.bit_count() + b.bit_count()), 4)


def _collisions(boxes):
    # Sweep by left edge so dense text doesn't require comparing all pairs.
    active, count, examples = [], 0, []
    for box in sorted(boxes):
        x, y, r, b = box
        active = [other for other in active if other[2] > x + 1]
        for u, v, s, t in active:
            area = (min(r, s) - x) * max(0, min(t, b) - max(y, v))
            if area > min((s - u) * (t - v), (r - x) * (b - y)) * 0.6:
                count += 1
                if len(examples) < 3:
                    examples.append([x, max(y, v), min(r, s), min(t, b)])
        active.append(box)
    return count, examples


def _glyphs(text, raster, height):
    chars, sizes, boxes = [], [], []
    flat = outside = 0
    examples = {"outside": [], "flat": []}
    for i in range(text.count_chars()):
        char = chr(raw.FPDFText_GetUnicode(text, i))
        if not _compact(char):
            continue
        chars.append(char)
        size = raw.FPDFText_GetFontSize(text, i)
        if size > 0:
            sizes.append(size)
        x, y, r, b = text.get_charbox(i)
        y, b = height - b, height - y
        if min(x, y, raster.width - r, height - b) < -1:
            outside += 1
            if outside <= 3:
                examples["outside"].append([x, y, r, b])
            continue
        # Ignore whitespace markers and very small punctuation in visibility tests.
        if min(r - x, b - y) < 1 or max(r - x, b - y) < 3:
            continue
        boxes.append((x, y, r, b))
        region = (
            max(0, floor(x) - 1),
            max(0, floor(y) - 1),
            min(raster.width, ceil(r) + 1),
            min(raster.height, ceil(b) + 1),
        )
        if all(high - low < 12 for low, high in raster.crop(region).getextrema()):
            flat += 1
            if flat <= 3:
                examples["flat"].append([x, y, r, b])
    collisions, examples["collisions"] = _collisions(boxes)
    mid = median(sizes) if sizes else 0
    largest = max(sizes, default=0)
    return "".join(chars), {
        "text_chars": len(chars),
        "median_pt": round(mid, 1),
        "largest_pt": round(largest, 1),
        "hierarchy": round(largest / mid, 2) if mid else None,
        "outside_glyphs": outside,
        "flat_glyphs": flat,
        "collision_pairs": collisions,
        "issue_boxes_pt": {
            name: [[round(coord, 1) for coord in box] for box in rects]
            for name, rects in examples.items()
            if rects
        },
    }


def _leaves(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _leaves(shape.shapes)
        else:
            yield shape


def _native(slide, actual):
    leaves = list(_leaves(slide.shapes))
    texts = [_compact(shape.text) for shape in leaves if shape.has_text_frame]
    for shape in leaves:
        if shape.has_table:
            texts.extend(_compact(c.text) for c in shape.table.iter_cells())
    expected = Counter("".join(texts))
    return {
        "editable_text_boxes": sum(bool(t) for t in texts),
        "charts": sum(s.has_chart for s in leaves),
        "pictures": sum(s.shape_type == MSO_SHAPE_TYPE.PICTURE for s in leaves),
        "missing_chars": (expected - Counter(_compact(actual))).total(),
    }


def _measure(page, number, slide, errors, warnings):
    width, height = page.get_size()
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 16_000_000):
        raise ValueError("页面尺寸超出检查范围")
    with closing(page.get_textpage()) as text, closing(page.render(scale=1)) as bitmap:
        if text.count_chars() > 5000:
            raise ValueError("单页超过 5000 个字符，请缩小检查范围")
        image = bitmap.to_pil().convert("RGB")
        actual, stats = _glyphs(text, image, height)
    mask, quiet = _occupancy(image)
    # Use the same projection as the character checks. A blank raster has
    # no optical centre; do not silently call it balanced.
    from .quality_pixels import pixel_weight

    center, detail = pixel_weight(image)
    stats["visual_center"] = [round(v, 5) for v in center] if center else None
    stats["detail_density"] = round(detail, 5)
    digest = hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
    stats.update(page=number, occupancy=mask, pixel_sha256=digest, quiet_ratio=quiet)
    prefix = f"第 {number} 页"
    if all(high - low < 12 for low, high in image.getextrema()):
        errors.append(f"{prefix} 整页空白或对比度极低")
    if slide is not None:
        stats.update(_native(slide, actual))
        if stats["missing_chars"]:
            errors.append(f"{prefix} PDF 相对可编辑文字缺少 {stats['missing_chars']} 个字符")
        if not stats["editable_text_boxes"]:
            warnings.append(f"{prefix} 未检测到可编辑文本框或表格文字")
    if stats["outside_glyphs"]:
        errors.append(f"{prefix} 发现 {stats['outside_glyphs']} 个字形超出画布")
    for field, message in (
        ("flat_glyphs", "个字形区域近乎纯色，请检查遮挡或低对比度"),
        ("collision_pairs", "对字形大面积重合，请检查行距及文字叠放"),
    ):
        count = stats[field]
        if count:
            (errors if count >= 2 else warnings).append(f"{prefix} {count} {message}")
    if quiet < 0.2:
        warnings.append(f"{prefix} 平静区域较少，请检查主视觉是否干扰阅读")
    if stats["text_chars"] > 120 and stats["median_pt"] < 15:
        warnings.append(f"{prefix} 字多且字号中位数偏小，请检查投影可读性")
    if stats["text_chars"] > 60 and (stats["hierarchy"] or 0) < 1.25:
        warnings.append(f"{prefix} 字号接近，请检查能否迅速找到重点")
    return stats


def critique(pdf: str | Path, pptx: str | Path | None = None) -> dict:
    """Inspect trusted local exports, returning a JSON-ready report with 1-based page numbers."""
    errors, warnings, pages, repeated = [], [], [], []
    extra = {}
    try:
        deck = Presentation(str(pptx)) if pptx is not None else None
        with pdfium.PdfDocument(Path(pdf)) as document:
            if not 1 <= len(document) <= 256:
                raise ValueError("支持一次检查 1 到 256 页")
            if deck is not None and len(deck.slides) != len(document):
                raise ValueError("PDF 与 PPTX 页数不一致")
            for i in range(len(document)):
                slide = deck.slides[i] if deck is not None else None
                with closing(document[i]) as page:
                    if deck is not None:
                        size = (deck.slide_width.pt, deck.slide_height.pt)
                        if any(abs(a - b) > 1 for a, b in zip(size, page.get_size())):
                            errors.append(f"第 {i + 1} 页 PDF 与 PPTX 的页面尺寸不一致")
                    pages.append(_measure(page, i + 1, slide, errors, warnings))
        for a, b in combinations(pages, 2):
            score = _similarity(a, b)
            if score >= 0.88 and min(a["quiet_ratio"], b["quiet_ratio"]) > 0.1:
                repeated.append({"pages": [a["page"], b["page"]], "similarity": score})
        if pptx is not None and deck is not None:
            from .chart_guard import verify_bar_directions
            from .design_audit import assess
            from .quantity_audit import screen_claims

            extra["design"] = assess(pptx)
            extra["claims"] = screen_claims(Path(pptx))
            extra["bar_directions"] = verify_bar_directions(Path(pptx), Path(pdf))
            errors.extend(extra["bar_directions"]["errors"])
            warnings.extend(extra["bar_directions"]["warnings"])
            warnings.extend(extra["design"]["warnings"])
            warnings.extend(f"第 {r['page']} 页 " + r["reason"] for r in extra["claims"])
        if repeated:
            warnings.append(f"{len(repeated)} 对页面构图接近，请检查重复是否服务于连续讲解")
    except (
        BadZipFile,
        OSError,
        PythonPptxError,
        RuntimeError,
        ValueError,
        LookupError,
        SyntaxError,
    ) as exc:
        errors.append(f"检查中断，{type(exc).__name__} {exc}")
    return {
        "ok": not errors,
        "pages": pages,
        "repeated": repeated,
        **extra,
        "errors": errors,
        "warnings": warnings,
    }


def compare(before: dict, after: dict, *, changed_pages=None) -> dict:
    """Compare reports by page position. Only enforce an edit boundary if one was supplied."""
    old, new = before["pages"], after["pages"]
    allowed = None if changed_pages is None else set(changed_pages)
    errors, pages, drift = [], [], []
    if not (before["ok"] and after["ok"]):
        errors.append("存在未通过检查的输入，请先核对报告")
    if allowed is not None:
        if len(old) != len(new):
            errors.append("局部修改前后页数不一致")
        if any(type(i) is not int or not 1 <= i <= len(old) for i in allowed):
            raise ValueError("修改页码须为原稿中从 1 开始的页号")
    for i, (a, b) in enumerate(zip(old, new), 1):
        same = a["pixel_sha256"] == b["pixel_sha256"]
        pages.append({"page": i, "same_pixels": same, "similarity": _similarity(a, b)})
        if not same and allowed is not None and i not in allowed:
            drift.append(i)
    if drift:
        errors.append(f"未选页面的渲染发生变化，页码 {drift}")
    return {
        "ok": not errors,
        "page_counts": [len(old), len(new)],
        "pages": pages,
        "drifted_pages": drift,
        "errors": errors,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--pptx", type=Path)
    args = parser.parse_args()
    report = critique(args.pdf, args.pptx)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    raise SystemExit(0 if report["ok"] else 1)
