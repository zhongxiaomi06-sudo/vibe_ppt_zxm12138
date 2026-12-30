"""Read-only audit for Miyu's native PPTX and its Impress PDF. Exit 1 on failed checks."""

import argparse
import json
import math
import unicodedata
from contextlib import closing
from io import BytesIO
from itertools import combinations
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pypdfium2 as pdfium
from defusedxml.ElementTree import fromstring
from pptx import Presentation
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE, MSO_SHAPE_TYPE


def compact(text):
    return "".join(unicodedata.normalize("NFKC", text).split()).replace("\u00ad", "")


def bounds(shape):
    """Bounding box in slide points, including rotation of decorative ellipses."""
    x, y, w, h = (n.pt for n in (shape.left, shape.top, shape.width, shape.height))
    angle = math.radians(shape.rotation)
    c, s = abs(math.cos(angle)), abs(math.sin(angle))
    oval = shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and (
        shape.auto_shape_type == MSO_AUTO_SHAPE_TYPE.OVAL
    )
    width = math.hypot(w * c, h * s) if oval else w * c + h * s
    height = math.hypot(w * s, h * c) if oval else w * s + h * c
    x, y = x + (w - width) / 2, y + (h - height) / 2
    return x, y, x + width, y + height


def check_chart(chart):
    """Miyu emits single-series category charts backed by one two-column worksheet."""
    if len(chart.series) != 1 or len(chart.plots) != 1:
        raise ValueError("不支持多系列图表")
    book = chart.part.chart_workbook.xlsx_part
    if book is None:
        raise ValueError("缺少嵌入工作簿")
    with ZipFile(BytesIO(book.blob)) as xlsx:
        if sum(f.file_size for f in xlsx.infolist()) > 16 * 1024**2:
            raise ValueError("工作簿超过审计范围")
        strings = fromstring(xlsx.read("xl/sharedStrings.xml"))
        shared = ["".join(si.itertext()) for si in strings]
        sheet = fromstring(xlsx.read("xl/worksheets/sheet1.xml"))
    cells = {}
    for cell in sheet.iterfind(".//{*}c"):
        value = cell.findtext("{*}v")
        if cell.find("{*}f") is not None or value is None:
            raise ValueError("工作簿含公式或空单元格")
        cells[cell.get("r")] = shared[int(value)] if cell.get("t") == "s" else float(value)

    series = chart.series[0]
    labels = [category.label for category in chart.plots[0].categories]
    n = len(labels)
    if n < 2 or len(series.values) != n or len(cells) != 2 * n + 1 or cells["B1"] != series.name:
        raise ValueError("工作簿与图表缓存的表头或行数不符")
    # A matching cache alone is insufficient if Office would refresh the wrong cells.
    links = fromstring(chart.part.blob).iterfind(".//{*}ser//{*}f")
    refs = [link.text.replace("$", "").replace("'", "") for link in links]
    if refs != ["Sheet1!B1", f"Sheet1!A2:A{n + 1}", f"Sheet1!B2:B{n + 1}"]:
        raise ValueError("图表引用的单元格范围与工作簿不符")
    for row, (label, value) in enumerate(zip(labels, series.values), 2):
        if cells[f"A{row}"] != label or not math.isclose(cells[f"B{row}"], value, rel_tol=1e-14):
            raise ValueError(f"工作簿第 {row} 行与图表缓存不符")
    return labels


def check_page(number, slide, page, width, height, errors, warnings):
    prefix = f"第 {number} 页"
    stats = {
        "page": number,
        "text_boxes": 0,
        "verified_text_boxes": 0,
        "pictures": 0,
        "charts": 0,
        "chart_points": 0,
    }
    if any(abs(a - b) > 0.5 for a, b in zip(page.get_size(), (width, height))):
        errors.append(f"{prefix} PDF 与原稿尺寸不符")
        return stats
    if width * height > 16_000_000:
        raise ValueError("页面过大，无法安全栅格化")
    boxes = []
    with closing(page.get_textpage()) as text, closing(page.render(scale=1)) as bitmap:
        raster = bitmap.to_pil().convert("L")
        for shape in slide.shapes:
            name = f"{prefix} {shape.name}"
            left, top, right, bottom = box = bounds(shape)
            if min(left, top, width - right, height - bottom) < -0.5:
                errors.append(f"{name} 超出画布")
                continue
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                stats["pictures"] += 1
            if not shape.has_chart and not (shape.has_text_frame and compact(shape.text)):
                continue
            # PDF coordinates start at bottom left. Allow a small font overhang.
            region = text.get_text_bounded(
                left - 2, height - bottom - 2, right + 2, height - top + 2
            )
            actual = compact(region)
            if shape.has_chart:
                stats["charts"] += 1
                try:
                    labels = check_chart(shape.chart)
                    stats["chart_points"] += len(labels)
                    if not all(compact(label) in actual for label in labels):
                        errors.append(f"{name} PDF 缺少图表分类")
                except (ValueError, TypeError, LookupError, BadZipFile) as exc:
                    errors.append(f"{name} 图表校验失败，{exc}")
                continue
            stats["text_boxes"] += 1
            boxes.append((shape.name, box))
            # Extraction alone can pass even for entirely blank, covered text.
            low, high = raster.crop(box).getextrema()
            if compact(shape.text) not in actual:
                errors.append(f"{name} 对应 PDF 区域的文字缺失、错位或乱码")
            elif high - low < 12:
                errors.append(f"{name} PDF 区域空白或对比度过低")
            else:
                stats["verified_text_boxes"] += 1
            lines = shape.text.splitlines()
            if len(lines) > 1 and any(len(compact(line)) == 1 for line in lines):
                warnings.append(f"{name} 出现单字行，请检查断行")
    if not boxes:
        errors.append(f"{prefix} 没有可编辑文本")
    for (name, a), (other, b) in combinations(boxes, 2):
        dx = min(a[2], b[2]) - max(a[0], b[0])
        dy = min(a[3], b[3]) - max(a[1], b[1])
        if dx > 2 and dy > 2:
            errors.append(f"{prefix} {name} 与 {other} 文本框重叠 {dx:.1f} × {dy:.1f} pt")
    return stats


def audit(path, pdf_path):
    errors, warnings, pages = [], [], []
    report = {
        "pptx": str(path),
        "pdf": str(pdf_path),
        "pages": pages,
        "errors": errors,
        "warnings": warnings,
    }
    try:
        deck = Presentation(path)
        with pdfium.PdfDocument(pdf_path) as pdf:
            report.update(slides=len(deck.slides), pdf_pages=len(pdf))
            if len(pdf) != len(deck.slides) or not len(pdf):
                errors.append("PPTX 和 PDF 页数不一致或文稿为空")
            for index, slide in enumerate(deck.slides):
                if index >= len(pdf):
                    break
                with closing(pdf[index]) as page:
                    pages.append(
                        check_page(
                            index + 1,
                            slide,
                            page,
                            deck.slide_width.pt,
                            deck.slide_height.pt,
                            errors,
                            warnings,
                        )
                    )
    except Exception as exc:  # noqa: BLE001 - preserve JSON output for reader failures
        errors.append(f"检查中断，{type(exc).__name__} {exc}")
    return {"ok": not errors, **report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx", type=Path)
    parser.add_argument("--pdf", type=Path, help="默认使用 PPTX 同目录下的同名 PDF")
    args = parser.parse_args()
    result = audit(args.pptx, args.pdf or args.pptx.with_suffix(".pdf"))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["ok"] else 1)
