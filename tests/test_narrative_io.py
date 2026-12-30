"""Synthetic native charts, speaker notes, and deliberately unsupported replacement nodes."""

import hashlib
import io
from copy import deepcopy
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt

from miyu.narrative_io import Rebuild
from miyu.sources import SourceError

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
INK, ACCENT, MUTED = "222233", "AA2233", "586675"


def _zip(parts):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
    return data.getvalue()


def _read(path):
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _delta(first, second):
    old, new = _read(first), _read(second)
    assert old.keys() == new.keys()
    return {n for n in old if old[n] != new[n]}


@pytest.fixture
def original(tmp_path):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    for i, kind in enumerate((XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.COLUMN_CLUSTERED)):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(Pt(50), Pt(50), Pt(400), Pt(56)).text = f"旧标题{i}"
        data = CategoryChartData()
        data.categories = ["甲", "乙"]
        data.add_series("指标", [3, 5])
        frame = slide.shapes.add_chart(kind, Pt(110), Pt(130), Pt(500), Pt(220), data)
        frame.chart.category_axis.tick_labels.font.size = Pt(9)
        frame.chart.category_axis.tick_labels.font.color.rgb = RGBColor.from_string("888888")
        if i:
            point = frame.chart.series[0].points[0]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = RGBColor.from_string("891A1A")
        slide.notes_slide.notes_text_frame.text = f"备注{i}"
    path = tmp_path / "source.pptx"
    deck.save(path)
    return path


def _rewrite(doc, page=1):
    fresh = deepcopy(doc.slides[page - 1])
    fresh.find(".//" + A + "t").text = "讲给第一次来的听众"
    chart = fresh.find(".//" + P + "graphicFrame")
    chart.find(P + "xfrm/" + A + "off").set("x", str(Pt(275)))
    return fresh


def _signature(data):
    root = ET.fromstring(data)
    return [
        ET.tostring(n, method="c14n", exclusive=True)
        for n in root.iter(C + "f", C + "tx", C + "val", C + "cat", C + "externalData")
    ]


def test_native_layout_and_exact_part_integrity(original, tmp_path):
    doc = Rebuild(original)
    assert doc.raw == original.read_bytes()
    assert doc.width == Pt(960) and doc.height == Pt(540)
    output = tmp_path / "edited" / "result.pptx"
    report = doc.publish(output, {1: (_rewrite(doc), "一段\n第二段 < & >")})
    assert report["pages"] == report["charts"] == report["workbooks"] == 2
    assert (
        report["source_sha256"] == doc.digest == hashlib.sha256(original.read_bytes()).hexdigest()
    )
    assert report["output_sha256"] == Rebuild(output).digest
    assert report["changed"] == [1]
    assert _delta(original, output) == {"ppt/slides/slide1.xml", "ppt/notesSlides/notesSlide1.xml"}
    result = Presentation(output)
    assert result.slides[0].notes_slide.notes_text_frame.text == "一段\n第二段 < & >"
    assert result.slides[1].notes_slide.notes_text_frame.text == "备注1"
    assert result.slides[0].shapes[1].left == Pt(275)
    assert tuple(result.slides[0].shapes[1].chart.series[0].values) == (3, 5)


def test_slide_order_and_none_notes(original, tmp_path):
    parts = _read(original)
    presentation = ET.fromstring(parts["ppt/presentation.xml"])
    order = presentation.find(P + "sldIdLst")
    order.insert(0, order[-1])
    parts["ppt/presentation.xml"] = ET.tostring(presentation)
    original.write_bytes(_zip(parts))
    doc = Rebuild(original)
    out = tmp_path / "new.pptx"
    assert doc.publish(out, {1: (_rewrite(doc), None)})["changed"] == [1]
    assert _delta(original, out) == {"ppt/slides/slide2.xml"}


def test_line_and_bar_styling_keeps_every_reference_and_cell(original, tmp_path):
    doc = Rebuild(original)
    out = tmp_path / "out.pptx"
    for i in (1, 2):
        doc.polish(i, INK, ACCENT, MUTED)
    report = doc.publish(out, {i: (doc.slides[i - 1], None) for i in (1, 2)})
    assert report["changed"] == [1, 2]
    expected = {f"ppt/charts/chart{i}.xml" for i in (1, 2)}
    assert _delta(original, out) == expected
    before, after = _read(original), _read(out)
    for name in expected:
        assert _signature(before[name]) == _signature(after[name])
        labels = ET.fromstring(after[name]).findall(".//" + C + "catAx//" + A + "defRPr")
        assert labels and all(int(n.get("sz")) >= 1100 for n in labels)
    line = ET.fromstring(after["ppt/charts/chart1.xml"]).find(".//" + C + "ser")
    stroke = line.find(C + "spPr/" + A + "ln")
    assert int(stroke.get("w")) == Pt(2.25)
    assert stroke.find(".//" + A + "srgbClr").get("val") == INK
    assert line.find(C + "marker/" + C + "symbol").get("val") == "circle"
    assert line.find(C + "marker//" + A + "srgbClr").get("val") == ACCENT
    bar = ET.fromstring(after["ppt/charts/chart2.xml"]).find(".//" + C + "ser")
    assert bar.find(C + "spPr//" + A + "srgbClr").get("val") == MUTED
    assert bar.find(C + "dPt//" + A + "srgbClr").get("val") == ACCENT


def test_native_table_allowed(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(Pt(3), Pt(3), Pt(300), Pt(50)).text = "标题"
    original = tmp_path / "before.pptx"
    deck.save(original)
    matrix = slide.shapes.add_table(2, 2, Pt(30), Pt(100), Pt(500), Pt(200)).table
    matrix.cell(1, 0).text = "可编辑数据"
    out = tmp_path / "table.pptx"
    doc = Rebuild(original)
    doc.publish(out, {1: (slide._element, None)})
    assert Presentation(out).slides[0].shapes[-1].table.cell(1, 0).text == "可编辑数据"
    with pytest.raises(SourceError, match="备注"):
        doc.publish(tmp_path / "unsupported.pptx", {1: (slide._element, "没有备注部件")})


def test_only_hide_helper_band_preserving_combo_data(tmp_path):
    doc = Presentation()
    page = doc.slides.add_slide(doc.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["一月", "二月"]
    for name, readings in [("base", [2, 2]), ("gap", [4, 5]), ("甲", [2, 2]), ("乙", [6, 7])]:
        data.add_series(name, readings)
    page.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Pt(40), Pt(40), Pt(540), Pt(320), data)
    source = tmp_path / "combo.pptx"
    doc.save(source)
    parts = _read(source)
    name = "ppt/charts/chart1.xml"
    chart = ET.fromstring(parts[name])
    line = chart.find(".//" + C + "lineChart")
    band = ET.Element(C + "areaChart")
    ET.SubElement(band, C + "grouping", val="stacked")
    line.addprevious(band)
    for s in line.findall(C + "ser")[:2]:
        for prop in s.findall(C + "marker") + s.findall(C + "smooth"):
            s.remove(prop)
        band.append(s)
    for axis in line.findall(C + "axId"):
        band.append(deepcopy(axis))
    parts[name] = ET.tostring(chart)
    source.write_bytes(_zip(parts))
    out = tmp_path / "clean.pptx"
    edit = Rebuild(source)
    edit.polish(1, INK, ACCENT, MUTED)
    edit.publish(out, {1: (edit.slides[0], None)})
    assert _delta(source, out) == {name}
    after = _read(out)[name]
    assert _signature(after) == _signature(parts[name])
    root = ET.fromstring(after)
    areas = root.findall(".//" + C + "areaChart/" + C + "ser/" + C + "spPr")
    assert len(areas) == 2 and all(area.find(A + "noFill") is not None for area in areas)
    colors = root.findall(
        ".//" + C + "lineChart/" + C + "ser/" + C + "spPr/" + A + "ln//" + A + "srgbClr"
    )
    assert [c.get("val") for c in colors] == [ACCENT, INK]
    # Arbitrary real area series are not eligible for the same treatment.
    band.find(".//" + C + "tx//" + C + "v").text = "产量"
    parts[name] = ET.tostring(chart)
    source.write_bytes(_zip(parts))
    edit = Rebuild(source)
    edit.polish(1, INK, ACCENT, MUTED)
    with pytest.raises(SourceError, match="面积"):
        edit.publish(tmp_path / "rejected.pptx", {1: (edit.slides[0], None)})


def test_reject_cross_page_chart_style_side_effect(original, tmp_path):
    parts = _read(original)
    name = "ppt/slides/_rels/slide2.xml.rels"
    rels = ET.fromstring(parts[name])
    chart = next(r for r in rels if r.get("Type").endswith("/chart"))
    chart.set("Target", "../charts/chart1.xml")
    parts[name] = ET.tostring(rels)
    original.write_bytes(_zip(parts))
    doc = Rebuild(original)
    doc.polish(1, INK, ACCENT, MUTED)
    out = tmp_path / "shared.pptx"
    with pytest.raises(SourceError, match="共享"):
        doc.publish(out, {1: (_rewrite(doc), None)})
    assert not out.exists()


@pytest.mark.parametrize(
    "bad",
    [
        "missing",
        "duplicate",
        "rebound",
        "timing",
        "transition",
        "macro",
        "picture",
        "foreign",
        "href",
        "action",
        "unknown",
    ],
)
def test_reject_lost_or_unknown_objects(original, tmp_path, bad):
    doc = Rebuild(original)
    page = _rewrite(doc)
    chart = page.find(".//" + C + "chart")
    tree = page.find(".//" + P + "spTree")
    frame = tree.find(P + "graphicFrame")
    if bad == "missing":
        tree.remove(frame)
    elif bad == "duplicate":
        repeated = deepcopy(frame)
        repeated.find(".//" + P + "cNvPr").set("id", "42")
        tree.append(repeated)
    elif bad == "rebound":
        chart.set(R + "id", "rId900")
    elif bad == "macro":
        ET.SubElement(tree, P + "oleObj")
    elif bad == "picture":
        ET.SubElement(tree, P + "pic")
    elif bad == "foreign":
        ET.SubElement(tree, "{urn:extra}sp")
    elif bad == "href":
        ET.SubElement(tree, A + "hlinkClick").set(R + "id", "rId900")
    elif bad == "action":
        chart.set("action", "unsupported")
    elif bad == "unknown":
        ET.SubElement(tree, P + "groupedObject")
    else:
        ET.SubElement(page, P + bad)
    out = tmp_path / "bad.pptx"
    with pytest.raises(SourceError):
        doc.publish(out, {1: (page, None)})
    assert not out.exists() and original.read_bytes() == doc.raw


def test_atomicity_bounds_and_no_output_clobber(original, tmp_path):
    doc = Rebuild(original)
    out = tmp_path / "out.pptx"
    edit = (_rewrite(doc), None)
    for page in [0, 3, True, "1"]:
        with pytest.raises(SourceError):
            doc.publish(out, {page: edit})
    with pytest.raises(SourceError):
        doc.polish(1, "bad", ACCENT, MUTED)
    doc.polish(2, INK, ACCENT, MUTED)
    with pytest.raises(SourceError):
        doc.publish(out, {1: edit})
    assert not out.exists()
    edits = {2: (_rewrite(doc, 2), None)}
    out.write_bytes(b"prior")
    with pytest.raises(FileExistsError):
        doc.publish(out, edits)
    assert out.read_bytes() == b"prior"
    with pytest.raises(FileExistsError):
        doc.publish(original, edits)
    assert original.read_bytes() == doc.raw
    original.write_bytes(b"external edit")
    with pytest.raises(SourceError):
        doc.publish(tmp_path / "later.pptx", edits)
    assert not (tmp_path / "later.pptx").exists()
