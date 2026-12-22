"""Use real PDF text operators so clipping and occlusion pass through PDFium."""

import json
import shutil

import pytest
from pptx import Presentation
from pptx.util import Pt
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from miyu import compose, export_pptx, preview
from miyu.critique import compare, critique


def _document(path, *pages):
    doc = PdfWriter()
    for content in pages:
        page = doc.add_blank_page(320, 180)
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
        stream = DecodedStreamObject()
        stream.set_data(content.encode())
        page.replace_contents(stream)
    doc.write(path)
    return path


TITLE = "BT /F1 24 Tf 55 90 Td (HELLO) Tj ET"
OTHER = "BT /F1 36 Tf 162 29 Td (ABC) Tj ET"
RECOLOR = "0.1 0.2 0.8 rg " + TITLE


def test_visible_and_recolored_pages(tmp_path):
    report = critique(_document(tmp_path / "slide.pdf", TITLE, RECOLOR, OTHER))
    assert report["ok"]
    assert report["pages"][0]["text_chars"] == 5
    assert report["pages"][0]["largest_pt"] == pytest.approx(24)
    assert 0 < report["pages"][0]["quiet_ratio"] < 1
    assert [pair["pages"] for pair in report["repeated"]] == [[1, 2]]
    assert report["warnings"]
    assert json.loads(json.dumps(report)) == report


def test_rendered_errors(tmp_path):
    report = critique(
        _document(
            tmp_path / "errors.pdf",
            "",
            TITLE + " 1 g 0 0 240 180 re f 0 g 250 20 40 10 re f",
            TITLE + " BT /F1 24 Tf 55 90 Td (HERRO) Tj ET",
            TITLE.replace("55 90", "-5 90"),
        )
    )
    assert not report["ok"]
    assert "空白" in report["errors"][0]
    assert report["pages"][1]["flat_glyphs"] == 5
    assert report["pages"][2]["collision_pairs"] >= 2
    assert report["pages"][3]["outside_glyphs"] > 0
    assert len(report["pages"][1]["issue_boxes_pt"]["flat"]) == 3
    assert report["pages"][2]["issue_boxes_pt"]["collisions"]
    assert report["pages"][3]["issue_boxes_pt"]["outside"][0][0] < 0


def test_edit_boundaries_and_visual_similarity(tmp_path):
    before = critique(_document(tmp_path / "before.pdf", TITLE, OTHER))
    after = critique(_document(tmp_path / "after.pdf", RECOLOR, OTHER))
    verified = compare(before, after, changed_pages=[1])
    assert verified["ok"]
    assert verified["pages"][0]["similarity"] > 0.9
    assert [p["same_pixels"] for p in verified["pages"]] == [False, True]
    assert compare(before, after, changed_pages=[2])["drifted_pages"] == [1]
    with pytest.raises(ValueError):
        compare(before, after, changed_pages=[0])
    one = critique(_document(tmp_path / "one.pdf", TITLE))
    assert not compare(before, one, changed_pages=[2])["ok"]
    assert compare(before, one)["page_counts"] == [2, 1]


def test_native_text_accounting_and_invalid_inputs(tmp_path):
    native = tmp_path / "original.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(Pt(55), Pt(66), Pt(130), Pt(30)).text = "HELLO"
    deck.slide_width, deck.slide_height = Pt(320), Pt(180)
    deck.save(native)
    ok = critique(_document(tmp_path / "same.pdf", TITLE), native)
    assert ok["ok"]
    assert ok["pages"][0]["editable_text_boxes"] == 1
    assert not critique(_document(tmp_path / "different.pdf", OTHER), native)["ok"]
    assert not critique(_document(tmp_path / "longer.pdf", TITLE, TITLE), native)["ok"]
    assert not critique(tmp_path / "missing.pdf")["ok"]
    assert not critique(native)["ok"]
    deck.slide_height = Pt(240)
    deck.save(native)
    assert "页面尺寸" in critique(tmp_path / "same.pdf", native)["errors"][0]


@pytest.mark.skipif(not shutil.which("soffice"), reason="requires local Impress")
def test_impress_pdf_and_native_chinese(tmp_path):
    deck = compose("# 数据解读\n## 基准\n先确定比较年份，再计算差额。")
    pptx = export_pptx(deck, tmp_path / "data.pptx")
    report = critique(preview(pptx), pptx)
    assert report["ok"], report["errors"]
    assert len(report["pages"]) == 2
    assert all(not page["missing_chars"] for page in report["pages"])
