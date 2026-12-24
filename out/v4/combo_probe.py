"""One-shot native OOXML combo edit + Impress render check, for this trusted test deck."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

import pypdfium2 as pdfium
from lxml import etree as ET
from PIL import ImageChops
from pptx import Presentation

from miyu.preview import _office, preview_native

SHEET = "xl/worksheets/sheet1.xml"
POINT = ".//{*}lineChart/{*}ser/{*}val/{*}numRef"
NEW = "2.25"


def check(value, msg):
    if not value:
        raise ValueError(msg)


def read_bundle(blob):
    with ZipFile(io.BytesIO(blob)) as z:
        return {name: z.read(name) for name in z.namelist()}


def rewrite(blob, edits):
    stream = io.BytesIO()
    with ZipFile(io.BytesIO(blob)) as src, ZipFile(stream, "w") as dst:
        for info in src.infolist():
            dst.writestr(info, edits.get(info.filename, src.read(info)))
        dst.comment = src.comment
    result = stream.getvalue()
    check(read_bundle(result) == read_bundle(blob) | edits, "Unrelated part changed")
    return result


def node(root, kind):
    if kind == "sheet":
        return root.find(".//{*}c[@r='D4']/{*}v")
    refs = [ref for ref in root.findall(POINT) if ref.findtext("{*}f") == "Sheet1!$D$2:$D$6"]
    check(len(refs) == 1, "Unexpected reference count")
    return refs[0].find("{*}numCache/{*}pt[@idx='2']/{*}v")


def edit_xml(raw, kind):
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    xml = ET.fromstring(raw, parser)
    point = node(xml, kind)
    check(point.text == "0.25", "Unexpected input value")
    point.text = NEW
    changed = ET.tostring(xml, encoding="UTF-8", xml_declaration=True, standalone=True)
    restored = ET.fromstring(changed, parser)
    node(restored, kind).text = "0.25"
    check(
        ET.tostring(restored, method="c14n")
        == ET.tostring(ET.fromstring(raw, parser), method="c14n"),
        "Additional XML changed",
    )
    return changed


def chart_from(p):
    charts = [sh for sh in p.slides[4].shapes if sh.has_chart]
    check(len(charts) == 1 and len(charts[0].chart.plots) == 2, "Expected a native combo chart")
    return charts[0]


def paint(pptx, n):
    out = preview_native(pptx, pptx.with_suffix(".pdf"), n)
    with pdfium.PdfDocument(out) as f:
        page = f[4]
        return page.render(scale=2).to_pil().convert("RGB")


def point_height(im, x):
    ys = []
    for y in range(im.height):
        for u in range(x - 2, x + 3):
            r, g, b = im.getpixel((u, y))
            if r > 160 and r - g > 85 and r - b > 85:
                ys.append(y)
    check(bool(ys), "No red line at the expected point")
    return sum(ys) / len(ys)


def measure(before, after, box):
    change = ImageChops.difference(before, after).getbbox()
    check(change is not None, "No visual change in rendered slide")
    check(
        change[0] >= box[0] and change[1] >= box[1] and change[2] <= box[2] and change[3] <= box[3],
        "Pixels outside the chart changed",
    )
    first, second = before.crop(box), after.crop(box)
    xs = []
    data = first.get_flattened_data() if hasattr(first, "get_flattened_data") else first.getdata()
    for i, (r, g, b) in enumerate(data):
        if r > 160 and r - g > 85 and r - b > 85:
            xs.append(i % first.width)
    start, end = min(xs), max(xs)
    centers = [round(start + i * (end - start) / 4) for i in range(5)]
    y0 = [point_height(first, x) for x in centers]
    y1 = [point_height(second, x) for x in centers]
    shifts = [round(a - b, 2) for a, b in zip(y0, y1)]
    check(
        shifts[2] > 40 and max(abs(shifts[k]) for k in (0, 1, 3, 4)) < 6,
        "Unexpected point displacement",
    )
    return {
        "render_scale": 2,
        "changed_rect_px": list(change),
        "chart_rect_px": list(box),
        "upward_shift_px_across_red_series": shifts,
    }


def run(source, folder):
    raw = source.read_bytes()
    deck = Presentation(io.BytesIO(raw))
    shape = chart_from(deck)
    c = shape.chart
    part = str(c.part.partname)[1:]
    book = str(c.part.chart_workbook.xlsx_part.partname)[1:]
    original = read_bundle(raw)
    old_book = original[book]
    tab = read_bundle(old_book)[SHEET]
    new_book = rewrite(old_book, {SHEET: edit_xml(tab, "sheet")})
    changed = rewrite(raw, {part: edit_xml(original[part], "chart"), book: new_book})
    with tempfile.TemporaryDirectory(dir=folder, prefix="combo-probe-") as tmp:
        a, b = (Path(tmp) / name for name in ("baseline.pptx", "synthetic.pptx"))
        a.write_bytes(raw)
        b.write_bytes(changed)
        reopened = chart_from(Presentation(b)).chart
        saved = read_bundle(reopened.part.chart_workbook.xlsx_part.blob)
        check(node(ET.fromstring(saved[SHEET]), "sheet").text == NEW, "Excel edit lost")
        expected = [list(s.values) for s in c.series]
        expected[2][2] = float(NEW)
        check([list(s.values) for s in reopened.series] == expected, "Series changed unexpectedly")
        before, after = paint(a, len(deck.slides)), paint(b, len(deck.slides))
        left, top, w, h = shape.left.pt, shape.top.pt, shape.width.pt, shape.height.pt
        box = tuple(round(2 * v) for v in (left, top, left + w, top + h))
        image_check = measure(before, after, box)
    check(source.read_bytes() == raw, "Source changed during test")
    return {
        "ok": True,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "slide": 5,
        "edits_on_temporary_copy_only": True,
        "method": "lxml OOXML edit of a single Excel cell and its numeric cache, reopened using python-pptx, then LibreOffice Impress rendered both copies. No PowerPoint UI automation.",
        "office": subprocess.check_output([_office(), "--version"], text=True, timeout=20).strip(),
        "chart": part,
        "workbook": book,
        "point": "Sheet1!D4",
        "before": 0.25,
        "synthetic_after": float(NEW),
        "other_parts_and_styles_unchanged": True,
        "workbook_and_cache_reopened": True,
        "visible_change": image_check,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "combo-check.json"
    check(not target.exists(), "Choose a fresh report directory")
    evidence = json.dumps(run(args.pptx, args.out), ensure_ascii=False, indent=2)
    with target.open("x", encoding="utf-8") as f:
        f.write(evidence + "\n")
    print(evidence)
