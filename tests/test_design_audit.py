"""Synthetic slide decks. No authoring examples or pre-existing decks are needed."""

import json

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt

from miyu.design_audit import assess


def _deck():
    doc = Presentation()
    doc.slide_width = Pt(960)
    doc.slide_height = Pt(540)
    return doc


def _word(page, box, text, size=20, ink="17202A"):
    shape = page.shapes.add_textbox(*map(Pt, box))
    r = shape.text_frame.paragraphs[0].add_run()
    r.text = text
    r.font.size = Pt(size)
    if ink:
        r.font.color.rgb = RGBColor.from_string(ink)
    return r


def _panel(page, box, color="DFEDEF"):
    shape = page.shapes.add_shape(MSO_SHAPE.RECTANGLE, *map(Pt, box))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    return shape


def _page(doc):
    slide = doc.slides.add_slide(doc.slide_layouts[6])
    _word(slide, [60, 50, 810, 58], f"林区第 {len(doc.slides)} 个样本", 34)
    return slide


def _assess(doc, tmp_path):
    file = tmp_path / "source.pptx"
    doc.save(file)
    raw = file.read_bytes()
    report = assess(str(file))
    assert report == json.loads(json.dumps(report, ensure_ascii=False))
    assert file.read_bytes() == raw
    assert "林区" not in json.dumps(report, ensure_ascii=False)
    return report


def test_detect_panel_reliance_when_inside_geometry_and_palette_change(tmp_path):
    doc = _deck()
    for j in range(4):
        page = _page(doc)
        n = 2 + j % 2
        width = 840 / n
        for i in range(n):
            x = 60 + i * width
            _panel(page, (x, 135, width - 30, 290), "D0DDD7" if j % 2 else "F9DBDA")
            _word(page, (x + 12, 150, width - 60, 44), f"树林密度变化 {i}", 24)
            _word(page, (x + 12, 243, width - 60, 100), f"样本区的海拔高度为 {j * 100} 米")
    report = _assess(doc, tmp_path)
    summary = report["summary"]
    assert summary["panel_count"] == 10
    assert summary["panel_pages"] == summary["max_title_run"] == summary["max_panel_run"] == 4
    assert any("色块" in w for w in report["warnings"])
    assert not any(s["warning"] for s in report["runs"] if s["kind"] == "title")


def test_fixed_header_with_different_bodies_has_no_repetition_warning(tmp_path):
    doc = _deck()
    for placements in [
        [(32, 160), (32, 247), (32, 320)],
        [(58, 260), (365, 262), (664, 259)],
        [(620, 185)],
        [(62, 330), (318, 200)],
    ]:
        page = _page(doc)
        for i, (x, y) in enumerate(placements):
            _word(page, (x, y, 200, 60), f"样本编号 {i}")
    report = _assess(doc, tmp_path)
    assert report["summary"]["max_title_run"] == 4
    assert report["warnings"] == []
    assert len(report["summary"]["flows"]) >= 3


def test_continuous_charts_exempt_and_panels_only_count_when_backing_text(tmp_path):
    doc = _deck()
    for i in range(5):
        page = _page(doc)
        for x in [30, 260]:
            _panel(page, (x, 145, 190, 68))
            _word(page, (x + 15, 160, 150, 41), "地区指标")
        _panel(page, (500, 145, 250, 68))
        data = CategoryChartData()
        data.categories = ["往返", "单程"]
        data.add_series("车票数量", [i, 22])
        page.shapes.add_chart(XL_CHART_TYPE.LINE, Pt(80), Pt(230), Pt(710), Pt(245), data)
    report = _assess(doc, tmp_path)
    assert report["summary"]["panel_count"] == 10
    assert report["summary"]["flows"] == {"chart": 5}
    assert report["warnings"] == []


def test_identical_body_flow_without_panels_and_interruption(tmp_path):
    doc = _deck()
    for n in range(6):
        page = _page(doc)
        if n == 3:
            _word(page, (150, 245, 500, 110), "保护区调查", 46)
        else:
            for i in reversed(range(3)) if n % 2 else range(3):
                _word(page, (50 + i * 290 + n, 220, 242, 70), "样本平均湿度")
    result = _assess(doc, tmp_path)
    flows = [run for run in result["runs"] if run["kind"] == "flow"]
    assert [(run["start"], run["end"]) for run in flows] == [(1, 3)]
    assert any("正文阅读" in s for s in result["warnings"])


def test_dense_and_low_contrast_body_but_not_footnotes(tmp_path):
    doc = _deck()
    page = _page(doc)
    _word(page, (75, 130, 700, 200), "秋季生物多样性调查记录" * 16, 13, "BABABA")
    _word(page, (60, 503, 840, 20), "资料索引" * 8, 10)
    page = _page(doc)
    _word(page, (60, 503, 840, 20), "会议记录" * 80, 9)
    report = _assess(doc, tmp_path)
    a, b = report["pages"]
    assert set(a["signals"]) == {"dense", "small", "contrast"}
    assert a["body_median_pt"] == 13 and a["small_body_chars"] == a["body_chars"]
    assert a["min_contrast"] < 3
    assert b["body_median_pt"] is None and b["signals"] == []
    assert report["summary"]["dense_pages"] == 1


def test_use_theme_and_actual_overlap_to_check_foreground(tmp_path):
    doc = _deck()
    page = _page(doc)
    _panel(page, (100, 175, 530, 150), "141414")
    bad = _word(page, (130, 205, 370, 42), "模型返回结果", 18)
    bad.font.color.theme_color = MSO_THEME_COLOR.DARK_1
    _word(page, (130, 255, 370, 42), "另一项正确示例", 18, "FFFFFF")
    _word(page, (671, 305, 220, 65), "继承未知颜色", 17, None)
    report = _assess(doc, tmp_path)
    p = report["pages"][0]
    assert len(p["low_contrast_shape_ids"]) == 1
    assert p["contrast_checked_chars"] > 12
    assert p["panel_count"] == 1


def test_dark_background_with_bright_fill_and_theme_text(tmp_path):
    doc = _deck()
    page = doc.slides.add_slide(doc.slide_layouts[6])
    page.background.fill.solid()
    page.background.fill.fore_color.rgb = RGBColor.from_string("0D1930")
    _word(page, (50, 45, 825, 66), "产能变化", 34, "FAF9FA")
    _panel(page, (80, 190, 405, 160), "FFFFFA")
    r = _word(page, (110, 215, 170, 32), "监测指标", 20)
    r.font.color.theme_color = MSO_THEME_COLOR.DARK_1
    _word(page, (570, 315, 200, 54), "年度变化", 24, "FFFFFF")
    result = _assess(doc, tmp_path)
    assert result["warnings"] == []
    assert result["pages"][0]["min_contrast"] > 10


def test_streak_across_intervening_graphic_and_unresolved_objects(tmp_path):
    doc = _deck()
    for i in range(5):
        page = _page(doc)
        if i == 2:
            group = page.shapes.add_group_shape()
            group.shapes.add_textbox(Pt(40), Pt(150), Pt(450), Pt(100)).text = "未转换坐标"
        else:
            for x in (70, 490):
                frame = _panel(page, (x, 200, 340, 165))
                tx = frame._element.find("{*}txBody")
                frame._element.remove(tx)
                _word(page, (x + 25, 238, 280, 36), "巡护记录")
    report = _assess(doc, tmp_path)
    assert report["summary"]["unresolved_objects"] == 1
    assert report["summary"]["panel_pages"] == 4
    assert len(report["runs"]) == 1
    assert report["runs"][0]["panel_pages"] == [1, 2, 4, 5]
    assert any("4 页使用多组载文色块" in msg for msg in report["warnings"])


def test_no_contrast_claim_about_translucent_fills_or_unknown_text(tmp_path):
    from pptx.oxml.xmlchemy import OxmlElement

    doc = _deck()
    page = _page(doc)
    shape = _panel(page, (80, 190, 410, 175), "070707")
    alpha = OxmlElement("a:alpha")
    alpha.set("val", "12000")
    shape._element.find("{*}spPr/{*}solidFill/{*}srgbClr").append(alpha)
    _word(page, (100, 218, 205, 50), "记录分布", 22, "090909")
    _word(page, (510, 218, 205, 50), "术语", 22, None)
    result = _assess(doc, tmp_path)
    assert result["warnings"] == []
    assert result["summary"]["contrast_unknown_chars"] == 6


def test_shifted_heading_and_irregular_three_column_body(tmp_path):
    doc = _deck()
    for i in range(4):
        page = _page(doc)
        title = page.shapes[0]
        title.left += Pt(4 * i)
        for j in range(3):
            _word(
                page,
                (40 + j * 305, 225 + j * 3, 280, 104),
                "地质公园年度野生动物监测情况与研究小结",
                19,
            )
    r = _assess(doc, tmp_path)
    assert r["summary"]["max_title_run"] == 4
    assert r["summary"]["flat_pages"] == 4
    assert r["summary"]["max_flow_run"] == 4


def test_empty_input_rejected(tmp_path):
    doc = _deck()
    with pytest.raises(ValueError, match="256"):
        _assess(doc, tmp_path)
