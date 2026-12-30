"""Safeguard signed native bars and verify their exported geometry independently."""

from __future__ import annotations

import ctypes
import re
from contextlib import closing
from itertools import zip_longest
from math import isfinite
from pathlib import Path
from statistics import median

import pypdfium2 as pdfium
from lxml import etree as ET
from pptx import Presentation
from pypdfium2 import raw

C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def _negative(series):
    for point in series.iterfind(f"{C}val//{C}pt/{C}v"):
        try:
            value = float(point.text or "")
        except ValueError:
            continue
        if isfinite(value) and value < 0:
            return True
    return False


def _set(node, key, value, after):
    tag = C + key
    item = node.find(tag)
    if item is None:
        item = ET.Element(tag)
        previous = {C + name for name in after}
        pos = next((i for i, e in enumerate(node) if e.tag not in previous), len(node))
        node.insert(pos, item)
    elif item.get("val") == value:
        return 0
    item.set("val", value)
    return 1


def guard_signed_bars(root):
    """Fix the drawing flags of negative 2-D bars, never the numeric payload.

    In some Impress builds the default 'invertIfNegative' reflects the entire
    bar about zero instead of just inverting the fill. Keep the original chart
    type, axes, caches, cell references, workbook and category order.
    """
    plot = root.find(f"{C}chart/{C}plotArea")
    if plot is None:
        return {}
    corrected = relocated = 0
    axes = set()
    for bars in plot.findall(C + "barChart"):
        for series in bars.findall(C + "ser"):
            if not _negative(series):
                continue
            axes.update(ax.get("val") for ax in bars.findall(C + "axId"))
            corrected += _set(series, "invertIfNegative", "0", ("idx", "order", "tx", "spPr"))
            for point in series.findall(C + "dPt"):
                # Point-specific fills may restore the unsafe default, even
                # when the enclosing series already has the safe flag.
                corrected += _set(point, "invertIfNegative", "0", ("idx",))
    # Category names beside zero may cross negative bars. Leave deliberate
    # high, low or suppressed tick labels alone. Touch only the matching axis.
    for axis in plot.findall(C + "catAx"):
        aid = axis.find(C + "axId")
        if aid is None or aid.get("val") not in axes:
            continue
        labels = axis.find(C + "tickLblPos")
        if labels is None or labels.get("val") == "nextTo":
            relocated += _set(
                axis,
                "tickLblPos",
                "low",
                (
                    "axId",
                    "scaling",
                    "delete",
                    "axPos",
                    "majorGridlines",
                    "minorGridlines",
                    "title",
                    "numFmt",
                    "majorTickMark",
                    "minorTickMark",
                ),
            )
    if not corrected and not relocated:
        return {}
    return {"invert_disabled": corrected, "labels_moved": relocated}


def _fills(page, rect, vertical):
    """Project actual PDF vector rectangles onto category and value axes in pt."""
    x, y, r, t = rect
    for path in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
        if raw.FPDFPath_CountSegments(path) not in (4, 5):
            continue
        left, bottom, right, top = path.get_bounds()
        if left < x - 1 or bottom < y - 1 or right > r + 1 or top > t + 1:
            continue
        if min(top - bottom, right - left) < 0.15 or (right - left) * (top - bottom) > 0.85 * (
            r - x
        ) * (t - y):
            continue
        fill, stroke = ctypes.c_int(), ctypes.c_int()
        if raw.FPDFPath_GetDrawMode(path, ctypes.byref(fill), ctypes.byref(stroke)) and fill.value:
            if vertical:
                yield (left + right) / 2, right - left, bottom, top
            else:
                yield (bottom + top) / 2, top - bottom, left, right


def _zero_ticks(page, rect, vertical):
    """Independent zero anchors from plain tick labels, if the PDF exposes any."""
    x, y, r, t = rect
    with closing(page.get_textpage()) as txt:
        # The page string may concatenate vertically aligned tick labels.
        # Keep the original PDF text objects separate to distinguish 0 and -10.
        for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            if not hasattr(obj, "extract"):
                return
            a, b, c, d = obj.get_bounds()
            if a >= x and b >= y and c <= r and d <= t:
                obj.textpage = txt
                if re.fullmatch(r"0(?:[.,]0+)?[%％]?", obj.extract().strip()):
                    yield (b + d) / 2 if vertical else (a + c) / 2


def _flags(plot, key):
    axis = plot.find(C + key)
    if axis is None:
        return False
    direction = axis.find(f"{C}scaling/{C}orientation")
    return direction is not None and direction.get("val") == "maxMin"


def _check(page, shape, plot, bars):
    """Check native clustered bars where a category/series maps to a rectangle."""
    grouping = bars.find(C + "grouping")
    if (grouping is not None and grouping.get("val") != "clustered") or len(shape.chart.plots) != 1:
        return {"status": "unverified", "reason": "非单一簇状图"}
    direction = bars.find(C + "barDir")
    if direction is None:
        return {"status": "unverified", "reason": "缺少柱形方向"}
    vertical = direction.get("val") == "col"
    x = shape.left.pt
    top = page.get_height() - shape.top.pt
    rect = (x, top - shape.height.pt, x + shape.width.pt, top)
    rows = list(zip_longest(*(s.values for s in shape.chart.series)))
    if _flags(plot, "catAx"):
        rows.reverse()
    values = [v for row in rows for v in row if v is not None and v != 0]
    if not values or any(not isfinite(v) for v in values):
        return {"status": "unverified", "reason": "数据不完整"}
    if _flags(plot, "valAx"):
        values = [-v for v in values]
    fills = sorted(_fills(page, rect, vertical))
    if not fills:
        return {"status": "mismatch", "reason": "未读到应有的柱形"}
    if len(fills) != len(values):
        # Ignore legend swatches with a different thickness from the plot.
        # Adjacent bars may vary by a fraction of a point after rounding.
        ordered = sorted(fills, key=lambda row: row[1])
        groups = []
        for row in ordered:
            if not groups or row[1] - groups[-1][0][1] > 0.3:
                groups.append([])
            groups[-1].append(row)
        eligible = [g for g in groups if len(g) == len(values)]
        if len(eligible) != 1:
            return {"status": "unverified", "reason": "柱形数量与数据点无法逐一对应"}
        fills = sorted(eligible[0])
    starts = [lo if v > 0 else hi for v, (_, _, lo, hi) in zip(values, fills, strict=True)]
    origin = median(starts)
    if max(starts) - min(starts) > 1.0:
        return {"status": "mismatch", "reason": "柱形方向与原生数据正负号不符"}
    # For equal bars both ends are shared. Disambiguate against zero ticks.
    anchors = list(_zero_ticks(page, rect, vertical))
    lengths = [hi - lo for _, _, lo, hi in fills]
    if max(lengths) - min(lengths) <= 1.0 and not any(abs(t - origin) < 4.5 for t in anchors):
        return {"status": "unverified", "reason": "无法独立识别零轴"}
    scale = max(lengths) / max(abs(v) for v in values)
    if any(abs(n - abs(v) * scale) > 1.0 for n, v in zip(lengths, values, strict=True)):
        return {"status": "mismatch", "reason": "柱形长度不符合数据比例"}
    return {
        "status": "verified",
        "orientation": "column" if vertical else "bar",
        "axis_pt": round(origin, 2),
        "bars": len(fills),
        "zero_label": any(abs(t - origin) < 4.5 for t in anchors),
    }


def verify_bar_directions(pptx: Path, pdf: Path):
    """Verify signed 2D bars in a trusted presentation and corresponding Impress PDF."""
    deck = Presentation(str(pptx))
    results, errors, warnings = [], [], []
    with pdfium.PdfDocument(Path(pdf)) as doc:
        if len(doc) != len(deck.slides):
            return {"ok": False, "charts": [], "errors": ["图表检查页数不符"], "warnings": []}
        for i, slide in enumerate(deck.slides):
            charts = [s for s in slide.shapes if s.has_chart]
            for j, s in enumerate(charts, 1):
                plot = s.chart._chartSpace.find(f"{C}chart/{C}plotArea")
                if plot is None:
                    continue
                for bars in plot.findall(C + "barChart"):
                    if not any(_negative(ser) for ser in bars.findall(C + "ser")):
                        continue
                    with closing(doc[i]) as page:
                        result = _check(page, s, plot, bars)
                    results.append({"page": i + 1, "chart": j, **result})
                    if result["status"] != "verified":
                        target = errors if result["status"] == "mismatch" else warnings
                        target.append(f"第 {i + 1} 页第 {j} 图 {result['reason']}")
    return {"ok": not errors, "charts": results, "errors": errors, "warnings": warnings}
