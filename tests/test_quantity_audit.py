"""Synthetic, non-financial claim checks, including true negatives."""

from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Pt

from miyu.quantity_audit import screen_claims


def deck(path: Path, *pages):
    doc = Presentation()
    for page in pages:
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        for n, label in enumerate(page):
            slide.shapes.add_textbox(Pt(10), Pt(85 * n), Pt(670), Pt(72)).text = label
        slide.notes_slide.notes_text_frame.text = "预计已完成80%"
    doc.save(path)
    return path


@pytest.mark.parametrize(
    ("claim", "code"),
    [
        ("吞吐量从 80 到 120，增长 33.3%", "inverse_ratio"),
        ("处理速率上升25%，其倒数耗时下降25%", "inverse_ratio"),
        ("耗时120→80，下降50%", "inverse_ratio"),
        ("亮度 100 → 150，下降 20%", "direction"),
        ("温度指数从80提升至100，增加30%", "relative_change"),
        ("响应时间由120毫秒下降至90毫秒，下降了20%", "relative_change"),
        ("命中率从４０％提高至５０％，提高１０％", "percentage_points"),
        ("完成率20%→30%，增长50个百分点", "percentage_points"),
        ("新增记录从0到12，增长100%", "zero_base"),
        ("累计降幅高达68%", "missing_base"),
        ("预计已完成80%", "forecast_context"),
        ("模拟已实现120次发车", "forecast_context"),
    ],
)
def test_finds_numeric_ambiguities(tmp_path, claim, code):
    path = deck(tmp_path / "test.pptx", [claim])
    before = path.read_bytes()
    results = screen_claims(path)
    assert [x["code"] for x in results] == [code]
    assert results[0]["page"] == 1 and results[0]["reason"]
    assert path.read_bytes() == before


def test_no_flag_for_supported_or_unrelated_figures(tmp_path):
    path = deck(
        tmp_path / "ok.pptx",
        ["开放率从20%提高至30%，提高10个百分点"],
        ["开放率20%→30%，相对增长50%"],
        ["单位耗时120→80，下降约33.3%"],
        ["每小时生产件数从80到120，增加50%"],
        ["任务量同比下降75%"],
        ["每分钟产量提高25%，倒数即单位耗时下降20%"],
        ["制品合格率提高到95%"],
        ["预计达标率为90%，实际完成率为85%"],
        ["蓝色占比84%", "增长率4%"],
        ["15个工位，目标达成率65%"],
        ["人数20→30", "增长5%"],
        ["2020年到2024年，增长30%"],
    )
    assert screen_claims(path) == []


def test_detached_figure_and_table(tmp_path):
    path = deck(tmp_path / "native.pptx", ["大于60%", "本月累计变化幅度"], ["结论"])
    doc = Presentation(path)
    t = doc.slides[1].shapes.add_table(2, 1, Pt(50), Pt(54), Pt(400), Pt(100)).table
    for row in t.rows:
        row.cells[0].text = "入馆人数100→120，增长10%"
    doc.save(path)
    results = screen_claims(path)
    assert [(x["page"], x["code"]) for x in results] == [
        (1, "missing_base"),
        (2, "relative_change"),
    ]
