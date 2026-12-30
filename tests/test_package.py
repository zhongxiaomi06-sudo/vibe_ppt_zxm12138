"""Synthetic packages only. Do not put user presentations into the repository."""

import hashlib
import io
from copy import deepcopy
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from miyu.package import Package
from miyu.sources import SourceError

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
SLIDE = "ppt/slides/slide2.xml"
RELS = "ppt/_rels/presentation.xml.rels"


def _zip(parts):
    data = io.BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as out:
        for name, payload in parts.items():
            out.writestr(name, payload)
    return data.getvalue()


def _read(data):
    with ZipFile(io.BytesIO(data)) as arc:
        return {name: arc.read(name) for name in arc.namelist()}


@pytest.fixture
def parts():
    deck = Presentation()
    for title in ["资料对照", "数据解释"]:
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text = title
        slide.notes_slide.notes_text_frame.text = "只在讲稿显示"
    chart = CategoryChartData()
    chart.categories = ["甲", "乙"]
    chart.add_series("指标", [8, 11])
    slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(3), Inches(5), Inches(3), chart
    )
    data = io.BytesIO()
    deck.save(data)
    originals = _read(data.getvalue())
    # Actual display order differs from physical slide part order.
    doc = ET.fromstring(originals["ppt/presentation.xml"])
    order = doc.find(P + "sldIdLst")
    order.insert(0, order[-1])
    originals["ppt/presentation.xml"] = ET.tostring(doc)
    page = ET.fromstring(originals[SLIDE])
    ET.SubElement(page, P + "transition", spd="slow")
    ET.SubElement(ET.SubElement(page, P + "timing"), P + "animEffect", filter="fade")
    originals[SLIDE] = ET.tostring(page)
    originals["customXml/item42.xml"] = b'<item value="retain"/>'
    return originals


@pytest.fixture
def source(tmp_path, parts):
    path = tmp_path / "original.pptx"
    path.write_bytes(_zip(parts))
    return path


def test_part_preservation_order_and_metrics(source, tmp_path, parts):
    before = source.read_bytes()
    doc = Package(source)
    assert doc.width == Inches(10) and doc.height == Inches(7.5)
    assert [s.find(".//" + A + "t").text for s in doc.slides] == ["数据解释", "资料对照"]
    run = doc.slides[0].find(".//" + A + "r")
    tail = deepcopy(run)
    run.find(A + "t").text = "数据"
    tail.find(A + "t").text = "解释"
    run.addnext(tail)
    run.addnext(ET.Element(A + "br"))
    output = tmp_path / "copies" / "new.pptx"
    report = doc.save(output)
    assert report["changed"] == [1]
    assert report["pages"] == report["notes"] == 2
    assert report["charts"] == report["workbooks"] == report["animations"] == 1
    assert report["animated_pages"] == 1
    assert report["preserved_parts"] == len(parts) - 1
    assert source.read_bytes() == before
    assert report["source_sha256"] == hashlib.sha256(before).hexdigest() == doc.digest
    assert report["output_sha256"] == Package(output).digest
    copy = _read(output.read_bytes())
    assert copy.keys() == parts.keys()
    assert [k for k in parts if parts[k] != copy[k]] == [SLIDE]
    assert len(Presentation(output).slides) == 2


def test_exclusive_destination_and_conflicts(source, tmp_path):
    doc = Package(source)
    output = tmp_path / "copy.pptx"
    result = doc.save(output)
    assert result["changed"] == []
    assert output.read_bytes() == source.read_bytes()
    for existing in [source, output]:
        with pytest.raises(FileExistsError):
            doc.save(existing)
    link = tmp_path / "link.pptx"
    link.symlink_to(source)
    with pytest.raises(SourceError):
        Package(link)
    with pytest.raises(FileExistsError):
        doc.save(link)
    source.write_bytes(b"later change")
    with pytest.raises(SourceError, match="已变化"):
        doc.save(tmp_path / "late.pptx")
    assert not (tmp_path / "late.pptx").exists()


def test_abort_if_untouched_part_changed_on_disk(source, tmp_path, monkeypatch):
    before = source.read_bytes()
    doc = Package(source)
    doc.slides[0].find(".//" + A + "r").set("test", "force rewrite")
    normal_write = ZipFile.writestr

    def broken_copy(archive, member, payload):
        if member.filename == "customXml/item42.xml":
            payload = b"<edited/>"
        normal_write(archive, member, payload)

    monkeypatch.setattr(ZipFile, "writestr", broken_copy)
    with pytest.raises(SourceError, match="成品部件"):
        doc.save(tmp_path / "bad-copy.pptx")
    assert list(tmp_path.iterdir()) == [source]
    assert source.read_bytes() == before


def test_check_paragraphs_even_if_total_text_matches(tmp_path, parts):
    page = ET.fromstring(parts[SLIDE])
    paragraph = page.find(".//" + A + "p")
    paragraph.addnext(deepcopy(paragraph))
    parts[SLIDE] = ET.tostring(page)
    path = tmp_path / "original.pptx"
    path.write_bytes(_zip(parts))
    doc = Package(path)
    first, second = list(doc.slides[0].iter(A + "t"))[:2]
    first.text, second.text = first.text + second.text, ""
    with pytest.raises(SourceError, match="文字"):
        doc.save(tmp_path / "changed.pptx")


@pytest.mark.parametrize(
    "change", ["text", "slide_order", "transition", "timing", "id", "refs", "remove", "new_id"]
)
def test_reject_content_drift(source, tmp_path, change):
    doc = Package(source)
    page = doc.slides[0]
    shape = page.find(".//" + P + "sp")
    if change == "text":
        page.find(".//" + A + "t").text += "新增"
    elif change == "slide_order":
        doc.slides.reverse()
    elif change == "transition":
        page.find(P + "transition").set("spd", "fast")
    elif change == "timing":
        page.remove(page.find(P + "timing"))
    elif change == "id":
        shape.find(".//" + P + "cNvPr").set("id", "1")
    elif change == "refs":
        page.find(".//{*}chart").set(
            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "rId9"
        )
    elif change == "remove":
        shape.getparent().remove(shape)
    elif change == "new_id":
        shape.find(".//" + P + "cNvPr").set("id", "999")
    with pytest.raises(SourceError):
        doc.save(tmp_path / "other.pptx")
    assert not (tmp_path / "other.pptx").exists()


def test_allow_only_empty_generated_decoration_replacement(source, tmp_path):
    doc = Package(source)
    tree = doc.slides[0].find(".//" + P + "spTree")
    shape = ET.Element(P + "sp")
    props = ET.SubElement(shape, P + "nvSpPr")
    ET.SubElement(props, P + "cNvPr", id="99", name="Miyu Print • 99")
    ET.SubElement(ET.SubElement(shape, P + "spPr"), A + "custGeom")
    tree.insert(2, shape)
    output = tmp_path / "decorated.pptx"
    doc.save(output)
    copy = Package(output)
    tree = copy.slides[0].find(".//" + P + "spTree")
    tree.remove(tree[2])
    assert copy.save(tmp_path / "clean.pptx")["changed"] == [1]
    ET.SubElement(shape, P + "txBody")
    with pytest.raises(SourceError):
        doc.save(tmp_path / "bad.pptx")


@pytest.mark.parametrize(
    "variant",
    [
        "macro",
        "external",
        "dtd",
        "zip-bomb",
        "traversal",
        "ole",
        "duplicate",
        "symlink",
        "signature",
        "missing",
        "external-in-workbook",
        "relationship-id",
        "escape",
    ],
)
def test_reject_unsupported_packages(tmp_path, parts, variant):
    if variant == "macro":
        parts["ppt/vbaProject.bin"] = b"unsupported"
    elif variant == "external":
        rels = ET.fromstring(parts[RELS])
        rels[0].set("TargetMode", "External")
        parts[RELS] = ET.tostring(rels)
    elif variant == "dtd":
        parts[SLIDE] = b"<!DOCTYPE sld>" + parts[SLIDE]
    elif variant == "zip-bomb":
        parts["customXml/repeat.xml"] = b"x" * 200_000
    elif variant == "traversal":
        parts["../parent.xml"] = b"<bad/>"
    elif variant == "ole":
        parts["ppt/embeddings/oleObject1.bin"] = b"unsupported"
    elif variant == "duplicate":
        parts[SLIDE.upper()] = parts[SLIDE]
    elif variant == "symlink":
        link = ZipInfo("customXml/link.xml")
        link.external_attr = 0o120777 << 16
        parts[link] = b"target"
    elif variant == "signature":
        parts["_xmlsignatures/sig1.xml"] = b"<Signature/>"
    elif variant == "missing":
        del parts[SLIDE]
    elif variant == "external-in-workbook":
        name = next(p for p in parts if p.endswith(".xlsx"))
        book = _read(parts[name])
        rels = ET.fromstring(book["_rels/.rels"])
        rels[0].set("TargetMode", "External")
        book["_rels/.rels"] = ET.tostring(rels)
        parts[name] = _zip(book)
    elif variant == "relationship-id":
        rels = ET.fromstring(parts[RELS])
        rels[0].set("Id", rels[1].get("Id"))
        parts[RELS] = ET.tostring(rels)
    elif variant == "escape":
        rels = ET.fromstring(parts[RELS])
        rels[0].set("Target", "../../ppt/slides/slide1.xml")
        parts[RELS] = ET.tostring(rels)
    path = tmp_path / "unsupported.pptx"
    path.write_bytes(_zip(parts))
    with pytest.raises(SourceError):
        Package(path)
