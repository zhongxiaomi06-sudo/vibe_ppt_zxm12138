"""Check a narrative rewrite against its original PPTX and rendered PDF. Trusted files only."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
from collections import Counter
from contextlib import closing
from io import BytesIO
from itertools import accumulate
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pypdfium2 as pdfium
from defusedxml.ElementTree import fromstring
from pptx import Presentation
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pypdfium2 import raw

from miyu.critique import _compact, critique

# Relative visual region. Margins correspond to 100 pt at the top, 32 pt below on 960 x 540.
_TOP, _BOTTOM = 100 / 540, 1 - 32 / 540
_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _workbooks(path):
    with ZipFile(path) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".xlsx")]
        if len(set(names)) != len(names):
            raise ValueError("工作簿包中存在重名项")
        return {n: archive.read(n) for n in names}


def _tree(node):
    # Ignore serialization, namespace prefixes and indentation. Preserve indexes, point
    # counts, sparse data, number formats, text whitespace, series order and formulae.
    if node is None:
        return None
    return (
        node.tag,
        tuple(sorted(node.attrib.items())),
        "" if len(node) else node.text,
        tuple(_tree(child) for child in node),
    )


def _parts(chart):
    root = fromstring(chart.part.blob)
    series = list(root.iter(_C + "ser"))
    book = chart.part.chart_workbook.xlsx_part
    data = {}
    for key, tags in (
        ("order", ("idx", "order")),
        ("names", ("tx",)),
        ("categories", ("cat", "xVal")),
        ("values", ("val", "yVal", "bubbleSize")),
    ):
        data[key] = [[_tree(ser.find(_C + t)) for t in tags] for ser in series]
    data["formulas"] = [_tree(node) for node in root.iter(_C + "f")]
    data["caches"] = [_tree(n) for n in root.iter() if n.tag.endswith(("Cache", "Lit"))]
    data["workbook"] = str(book.partname).lstrip("/") if book else None
    data["plot_series"] = [len(p.series) for p in chart.plots]
    return data


def _walk(shapes, transform=(0, 0, 1, 1)):
    """Resolve ordinary nested groups into absolute slide points."""
    dx, dy, kx, ky = transform
    for shape in shapes:
        x, y = dx + kx * shape.left.pt, dy + ky * shape.top.pt
        w, h = kx * shape.width.pt, ky * shape.height.pt
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            xfrm = shape.element.grpSpPr.xfrm
            if shape.rotation or xfrm.flipH or xfrm.flipV:
                raise ValueError("不支持旋转或翻转的嵌套组")
            a, b = w / xfrm.chExt.cx.pt, h / xfrm.chExt.cy.pt
            yield from _walk(shape.shapes, (x - a * xfrm.chOff.x.pt, y - b * xfrm.chOff.y.pt, a, b))
        else:
            yield shape, (x, y, x + w, y + h)


def _frames(deck):
    charts, tables = {}, {}
    for page, slide in enumerate(deck.slides, 1):
        for shape, box in _walk(slide.shapes):
            if shape.has_chart:
                name = str(shape.chart.part.partname).lstrip("/")
                if name in charts:
                    raise ValueError("一份图表部件被多张图共用，无法独立修改")
                charts[name] = (page, shape.chart, box)
            if shape.has_table:
                tables[(page, shape.shape_id)] = shape.table
    return charts, tables


def _probe_chart(chart):
    # Replace only in a throwaway in-memory presentation. Generated workbook B2
    # and the series cache must both reflect the synthetic measurement.
    kind = chart.plots[0].__class__.__name__
    if kind in {"XyPlot", "BubblePlot"}:
        data = BubbleChartData() if kind == "BubblePlot" else XyChartData()
        series = data.add_series("probe")
        for x in (1, 2):
            if kind == "BubblePlot":
                series.add_data_point(x, -91.125, 1)
            else:
                series.add_data_point(x, -91.125)
    else:
        data = CategoryChartData()
        data.categories = ["A", "B"]
        data.add_series("probe", [-91.125, 1.0])
    chart.replace_data(data)


def _read_probe(chart):
    with ZipFile(BytesIO(chart.part.chart_workbook.xlsx_part.blob)) as book:
        sheet = fromstring(book.read("xl/worksheets/sheet1.xml"))
        cell = sheet.find(".//{*}c[@r='B2']/{*}v")
        return (
            cell is not None
            and float(cell.text) == -91.125
            and chart.series[0].values[0] == -91.125
            and chart.series[0].name == "probe"
        )


def _native(source, result, report):
    errors = report["errors"]
    before, after = _workbooks(source), _workbooks(result)
    report["workbooks"] = {
        "source": len(before),
        "result": len(after),
        "byte_equal": before == after,
        "sha256": {name: hashlib.sha256(blob).hexdigest() for name, blob in after.items()},
        "different": [
            name
            for name in sorted(before.keys() | after.keys())
            if before.get(name) != after.get(name)
        ],
    }
    if before != after:
        errors.append("内嵌工作簿字节或部件名有变化")
    old, _ = _frames(Presentation(source))
    copy = Presentation(result)
    new, tables = _frames(copy)
    if old.keys() != new.keys():
        errors.append("可编辑图表的数量或关联部件发生变化")
    for name, (page, chart, bbox) in new.items():
        current = _parts(chart)
        raw = old.get(name)
        previous = _parts(raw[1]) if raw else {}
        checks = {k: current[k] == previous.get(k) for k in current}
        checks["same_page"] = raw is not None and raw[0] == page
        checks["linked"] = current["workbook"] in after and bool(
            current["formulas"] and current["values"]
        )
        checks["in_frame"] = (
            min(bbox[0], bbox[1], copy.slide_width.pt - bbox[2], copy.slide_height.pt - bbox[3])
            >= -1
            and bbox[0] < bbox[2]
            and bbox[1] < bbox[3]
        )
        record = {
            "part": name,
            "page": page,
            "series": len(current["names"]),
            "plots": len(chart.plots),
            "formulas": len(current["formulas"]),
            "caches": len(current["caches"]),
            "checks": checks,
            "source_rect_pt": raw[2] if raw else None,
            "result_rect_pt": bbox,
            "probe": "combination_preserved" if len(chart.plots) > 1 else "pending",
        }
        report["charts"].append(record)
        if failed := [k for k, v in checks.items() if not v]:
            errors.append(f"第 {page} 页图表校验失败，{', '.join(failed)}")
        if record["probe"] == "pending" and checks["linked"]:
            _probe_chart(chart)
    for (page, shape_id), table in tables.items():
        table.cell(0, 0).text = "Miyu probe"
        report["tables"].append(
            {"page": page, "shape": shape_id, "cells": len(table.rows) * len(table.columns)}
        )
    stream = BytesIO()
    copy.save(stream)
    stream.seek(0)
    restored, restored_tables = _frames(Presentation(stream))
    for item in report["charts"]:
        name = item["part"]
        out = restored[name][1]
        if item["probe"] == "pending":
            item["probe"] = "edited" if item["checks"]["linked"] and _read_probe(out) else "failed"
            if item["probe"] == "failed":
                errors.append(f"第 {item['page']} 页图表编辑后读回失败")
        elif _parts(out) != _parts(new[name][1]):
            errors.append(f"第 {item['page']} 页组合图二次打开时发生变化")
    for item in report["tables"]:
        table = restored_tables[(item["page"], item["shape"])]
        item["edited"] = table.cell(0, 0).text == "Miyu probe"
        if not item["edited"]:
            errors.append(f"第 {item['page']} 页表格编辑后读回失败")


def _cells(table, rect):
    x, y, r, b = rect
    widths = list(accumulate((col.width for col in table.columns), initial=0))
    heights = list(accumulate((row.height for row in table.rows), initial=0))
    xs = [x + (r - x) * u / widths[-1] for u in widths]
    ys = [y + (b - y) * v / heights[-1] for v in heights]
    for i, row in enumerate(table.rows):
        for j, cell in enumerate(row.cells):
            if not cell.is_spanned and _compact(cell.text):
                yield (
                    f"{i + 1},{j + 1}",
                    cell.text,
                    (xs[j], ys[i], xs[j + cell.span_width], ys[i + cell.span_height]),
                )


def _inventory(deck, slide):
    width, height = deck.slide_width.pt, deck.slide_height.pt
    objects, blocks, body = [], [], []
    for shape, rect in _walk(slide.shapes):
        values = []
        if shape.has_table:
            kind = "table"
            values = list(_cells(shape.table, rect))
        elif shape.has_chart:
            kind = "chart"
            root = fromstring(shape.chart.part.blob)
            values = [
                ("chart", n.text, rect) for n in root.iter(_A + "t") if n.text and _compact(n.text)
            ]
        elif shape.has_text_frame and _compact(shape.text):
            kind = "text"
            values = [("", shape.text, rect)]
        elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            kind = "picture"
        else:
            continue  # ornamental rules, shapes and frame outlines are not evidence of redesign
        blocks.extend((shape.shape_id, cell, text, box) for cell, text, box in values)
        x, y, r, b = rect
        if not _TOP <= (y + b) / (2 * height) <= _BOTTOM:
            continue
        objects.append((kind, (x / width, y / height, r / width, b / height)))
        body.extend(_compact(s) for _, s, _ in values)
    return objects, body, blocks


def _layout(before, after):
    # Match geometry independent of shape IDs, source sequence and rewritten copy.
    src, dst = before[0], after[0]
    pairs = sorted(
        (max(abs(a - b) for a, b in zip(left, right)), i, j)
        for i, (old, left) in enumerate(src)
        for j, (new, right) in enumerate(dst)
        if old == new
    )
    used, claimed = set(), set()
    moved = 0
    deltas = []
    significant = False
    for displacement, i, j in pairs:
        if i in used or j in claimed:
            continue
        used.add(i)
        claimed.add(j)
        deltas.append(displacement)
        moved += int(displacement >= 0.025)
        if src[i][0] != "text" and displacement >= 0.04:
            significant = True
    unmatched = max(len(src), len(dst)) - len(used)
    ratio = (moved + unmatched) / max(1, len(src), len(dst))
    return {
        "before_objects": len(src),
        "after_objects": len(dst),
        "moved": moved,
        "unmatched": unmatched,
        "max_edge_shift": round(max(deltas, default=0), 4),
        "changed_ratio": round(ratio, 4),
        "major_change": bool(dst) and (ratio >= 0.35 or significant),
        "body_changed": Counter("".join(before[1])) != Counter("".join(after[1])),
    }


def _reading_order(text, height, rect):
    # PDFium sometimes emits symbols in a separate font run at the very end
    # (e.g. Greek letters). Read the same local glyphs in baseline order.
    left, top, right, bottom = rect
    glyphs = []
    for index in range(text.count_chars()):
        char = chr(raw.FPDFText_GetUnicode(text, index))
        if not _compact(char):
            continue
        x, y, r, b = text.get_charbox(index)
        if not (
            left - 2 <= (x + r) / 2 <= right + 2 and top - 2 <= height - (y + b) / 2 <= bottom + 2
        ):
            continue
        origin_x, origin_y = ctypes.c_double(), ctypes.c_double()
        if raw.FPDFText_GetCharOrigin(text, index, origin_x, origin_y):
            glyphs.append((-origin_y.value, origin_x.value, char))
    rows = []
    for baseline, x, char in sorted(glyphs):
        if not rows or baseline - rows[-1][0] > 1.5:
            rows.append((baseline, []))
        rows[-1][1].append((x, char))
    return "".join(char for _, row in rows for _, char in sorted(row))


def _projected(text, height, blocks):
    missing = []
    spatial = 0
    for shape, cell, expected, (x, y, r, b) in blocks:
        extracted = text.get_text_bounded(x - 2, height - b - 2, r + 2, height - y + 2)
        if _compact(expected) not in _compact(extracted):
            if _compact(expected) in _compact(_reading_order(text, height, (x, y, r, b))):
                spatial += 1
            else:
                missing.append({"shape": shape, "cell": cell})
    return {
        "blocks": len(blocks),
        "verified": len(blocks) - len(missing),
        "spatial": spatial,
        "failed": missing,
    }


def _visible_charts(page, text, slide):
    charts = [(shape.chart, box) for shape, box in _walk(slide.shapes) if shape.has_chart]
    if not charts:
        return []
    records = []
    with closing(page.render(scale=1)) as bitmap:
        raster = bitmap.to_pil().convert("RGB")
    for chart, (x, y, r, b) in charts:
        height = page.get_height()
        contents = _compact(text.get_text_bounded(x - 2, height - b - 2, r + 2, height - y + 2))
        axis = fromstring(chart.part.blob).find(".//" + _C + "catAx")
        labels = []
        if axis is not None and all(
            n.get("val") not in ("1", "true", "none")
            for n in axis
            if n.tag in {_C + "delete", _C + "tickLblPos"}
        ):
            labels = [
                _compact(str(c.label)) for c in chart.plots[0].categories if c.label is not None
            ]
        if not (0 <= x < r <= raster.width + 1 and 0 <= y < b <= raster.height + 1):
            visible = False
        else:
            small = raster.crop(
                (int(x), int(y), min(round(r), raster.width), min(round(b), raster.height))
            )
            visible = (
                small.width > 0
                and small.height > 0
                and any(high - low >= 12 for low, high in small.getextrema())
            )
        records.append(
            {
                "visible_marks": visible,
                "axis_labels": len(labels),
                "labels_in_pdf": sum(s in contents for s in labels),
            }
        )
    return records


def audit(source, result, pdf):
    source, result, pdf = map(Path, (source, result, pdf))
    errors, warnings = [], []
    report = {
        "ok": False,
        "errors": errors,
        "warnings": warnings,
        "pages": [],
        "charts": [],
        "tables": [],
    }
    try:
        report["sha256"] = {
            label: _hash(path)
            for label, path in zip(("source", "result", "pdf"), (source, result, pdf))
        }
        _native(source, result, report)
        view = report["pdf"] = critique(pdf, result)
        errors.extend(view["errors"])
        warnings.extend(view["warnings"])
        old, new = Presentation(source), Presentation(result)
        with pdfium.PdfDocument(pdf) as rendered:
            if len(old.slides) != len(new.slides) or len(old.slides) != len(rendered):
                raise ValueError("原稿、成品、PDF 页数不一致")
            for index, (a, b) in enumerate(zip(old.slides, new.slides), 1):
                before, after = _inventory(old, a), _inventory(new, b)
                layout = _layout(before, after)
                with closing(rendered[index - 1]) as page, closing(page.get_textpage()) as text:
                    projection = _projected(text, page.get_height(), after[2])
                    charts = _visible_charts(page, text, b)
                report["pages"].append(
                    {"page": index, "layout": layout, "text": projection, "chart_regions": charts}
                )
                if any(not c["visible_marks"] for c in charts):
                    errors.append(f"第 {index} 页图表区域空白、越界或对比度过低")
                if any(c["labels_in_pdf"] < c["axis_labels"] for c in charts):
                    warnings.append(
                        f"第 {index} 页部分图表分类未在 PDF 中读到，请检查坐标轴省略或改写"
                    )

                if projection["failed"]:
                    errors.append(f"第 {index} 页部分文字或表格未在对应位置读到")
                if not layout["major_change"]:
                    errors.append(f"第 {index} 页主体位置未显著改变")
                if not layout["body_changed"]:
                    warnings.append(f"第 {index} 页正文文字未改写")
    except Exception as exc:  # noqa: BLE001 - incomplete evidence must fail the machine gate
        errors.append(f"检查中断，{type(exc).__name__} {exc}")
    report["summary"] = {
        "pages": len(report["pages"]),
        "major_changes": sum(p["layout"]["major_change"] for p in report["pages"]),
        "body_changes": sum(p["layout"]["body_changed"] for p in report["pages"]),
        "projected_blocks": sum(p["text"]["blocks"] for p in report["pages"]),
        "verified_blocks": sum(p["text"]["verified"] for p in report["pages"]),
        "native_charts": len(report["charts"]),
        "chart_edits": sum(c["probe"] == "edited" for c in report["charts"]),
        "combo_checks": sum(c["probe"] == "combination_preserved" for c in report["charts"]),
        "table_edits": sum(t.get("edited", False) for t in report["tables"]),
    }
    report["ok"] = not errors
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "result", "pdf"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = audit(args.source, args.result, args.pdf)
    if args.json:
        path = args.json
        if (
            path.suffix.lower() != ".json"
            or path.is_symlink()
            or path.resolve() in {p.resolve() for p in (args.source, args.result, args.pdf)}
        ):
            parser.error("报告须另存为独立的 .json 文件")
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder) / "report.json"
            temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp, path)
        print(
            json.dumps(
                {k: result[k] for k in ("ok", "errors", "warnings", "summary")}, ensure_ascii=False
            )
        )
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
