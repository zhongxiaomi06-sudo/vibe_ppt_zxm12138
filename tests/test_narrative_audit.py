"""Synthetic OOXML and PDF evidence for the presentation audit. No user fixtures."""

import json
import subprocess
import sys
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from miyu.preview import PreviewError, _office, preview_native

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "audit_narrative.py"
spec = spec_from_file_location("audit_narrative", SCRIPT)
audit_module = module_from_spec(spec)
spec.loader.exec_module(audit_module)
audit = audit_module.audit


def _pdf(path, mixed=False, blank_chart=False):
    # A second PDF can have exactly the same glyph counts with cells A and B swapped.
    doc = PdfWriter()
    page = doc.add_blank_page(960, 540)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    lines = [
        (62, 40, "HEAD"),
        (68, 150, "NEW"),
        (312, 320, "Q1"),
        (401, 320, "Q2"),
        (640, 212, "B" if mixed else "A"),
        (765, 212, "A" if mixed else "B"),
        (640, 276, "8"),
        (765, 276, "11"),
    ]
    if blank_chart:
        lines = [(x, y, s) for x, y, s in lines if s not in {"Q1", "Q2"}]
    stream = DecodedStreamObject()
    content = " ".join(f"BT /F1 14 Tf {x} {540 - y} Td ({s}) Tj ET" for x, y, s in lines)
    stream.set_data(content.encode())
    page.replace_contents(stream)
    doc.write(path)
    return path


def _decks(folder, combo=False):
    doc = Presentation()
    doc.slide_width, doc.slide_height = Pt(960), Pt(540)
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    slide.shapes.add_textbox(Pt(50), Pt(18), Pt(150), Pt(46)).text = "HEAD"
    body = slide.shapes.add_textbox(Pt(40), Pt(130), Pt(160), Pt(46))
    body.text = "OLD"
    series = CategoryChartData()
    series.categories = ["Q1", "Q2"]
    series.add_series("Sales", [8, 11])
    if combo:
        series.add_series("Forecast", [6, 9])
    obj = slide.shapes.add_chart(XL_CHART_TYPE.LINE, Pt(480), Pt(110), Pt(360), Pt(270), series)
    if combo:
        # Two native plot containers sharing their original source workbook.
        plot = obj.chart.part._element.xpath(".//c:lineChart")[0]
        second = deepcopy(plot)
        second.tag = second.tag.replace("lineChart", "areaChart")
        second.remove(second.xpath("./c:ser")[0])
        plot.remove(plot.xpath("./c:ser")[1])
        plot.addnext(second)
    grid = slide.shapes.add_table(2, 2, Pt(40), Pt(247), Pt(250), Pt(128))
    for cell, text in zip(grid.table.iter_cells(), ["A", "B", "8", "11"]):
        cell.text = text
    src = folder / "source.pptx"
    dst = folder / "out.pptx"
    doc.save(src)
    body.text = "NEW"
    obj.left = Pt(225)
    grid.left, grid.top = Pt(620), Pt(180)
    doc.save(dst)
    return src, dst, _pdf(folder / "render.pdf")


def _alter(path, mode):
    with ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    name = "ppt/charts/chart1.xml"
    if mode == "workbook":
        workbook = next(n for n in parts if n.endswith(".xlsx"))
        stream = BytesIO(parts[workbook])
        with ZipFile(stream, "a") as book:
            book.comment = b"changed"
        parts[workbook] = stream.getvalue()
    else:
        node = ET.fromstring(parts[name])
        selectors = {"names": "tx", "categories": "cat", "values": "val", "formulas": "val"}
        key = selectors[mode]
        el = "f" if mode == "formulas" else "v"
        original = node.find(f".//{{*}}ser/{{*}}{key}//{{*}}{el}")
        original.text = "69" if mode == "values" else "Changed"
        parts[name] = ET.tostring(node)
    with ZipFile(path, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)


def test_roundtrip_and_report_without_writing_original(tmp_path):
    paths = _decks(tmp_path)
    originals = [p.read_bytes() for p in paths]
    output = tmp_path / "audit.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, paths), "--json", str(output)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(output.read_text())
    assert report["ok"] and report["workbooks"]["byte_equal"]
    assert report["summary"]["chart_edits"] == report["summary"]["table_edits"] == 1
    assert report["summary"]["verified_blocks"] == 6
    assert report["pages"][0]["layout"]["major_change"]
    assert report["pages"][0]["layout"]["body_changed"]
    assert all(report["charts"][0]["checks"].values())
    assert originals == [p.read_bytes() for p in paths]


@pytest.mark.parametrize("mode", ["workbook", "names", "categories", "values", "formulas"])
def test_detect_independent_chart_changes(tmp_path, mode):
    src, dst, pdf = _decks(tmp_path)
    _alter(dst, mode)
    report = audit(src, dst, pdf)
    assert not report["ok"]
    if mode == "workbook":
        assert report["workbooks"]["different"]
    else:
        assert report["workbooks"]["byte_equal"]
        checks = report["charts"][0]["checks"]
        assert not checks[mode]
        if mode != "formulas":
            assert not checks["caches"]


def test_multiple_plots_retained_instead_of_replaced(tmp_path):
    report = audit(*_decks(tmp_path, combo=True))
    assert report["ok"], report["errors"]
    assert report["charts"][0]["series"] == 2
    assert report["summary"]["chart_edits"] == 0
    assert report["summary"]["combo_checks"] == 1


def test_geometry_ignores_title_shift(tmp_path):
    _, result, pdf = _decks(tmp_path)
    prior = Presentation(result)
    prior.slides[0].shapes[0].left = Pt(480)
    prior.save(tmp_path / "first.pptx")
    report = audit(tmp_path / "first.pptx", result, pdf)
    assert not report["ok"] and report["summary"]["major_changes"] == 0
    assert report["summary"]["body_changes"] == 0


def test_swapped_cells_are_not_hidden_by_matching_glyph_counts(tmp_path):
    src, dst, pdf = _decks(tmp_path)
    report = audit(src, dst, _pdf(pdf, mixed=True))
    assert report["pdf"]["ok"]
    assert not report["ok"]
    assert [m["cell"] for m in report["pages"][0]["text"]["failed"]] == ["1,1", "1,2"]


def test_chart_moved_to_another_slide(tmp_path):
    src, dst, pdf = _decks(tmp_path)
    doc = Presentation(dst)
    doc.slides.add_slide(doc.slide_layouts[6])
    order = doc.slides._sldIdLst
    order.insert(0, order[-1])
    doc.save(dst)
    report = audit(src, dst, pdf)
    assert not report["ok"]
    assert not report["charts"][0]["checks"]["same_page"]


def test_impress_roundtrip(tmp_path):
    try:
        _office()
    except PreviewError:
        pytest.skip("requires local LibreOffice")
    src, dst, pdf = _decks(tmp_path)
    preview_native(dst, pdf, 1)
    report = audit(src, dst, pdf)
    assert report["ok"], report["errors"]


def test_unrendered_chart_fails_even_with_the_workbook_present(tmp_path):
    src, dst, pdf = _decks(tmp_path)
    report = audit(src, dst, _pdf(pdf, blank_chart=True))
    assert report["workbooks"]["byte_equal"] and report["summary"]["chart_edits"] == 1
    assert not report["ok"]
    assert not report["pages"][0]["chart_regions"][0]["visible_marks"]
