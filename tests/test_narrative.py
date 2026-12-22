"""Content-driven slide compilation, tested on a native in-memory example."""

import hashlib
import json
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt
from pydantic import ValidationError

from miyu.narrative import Narrative, inspect_source, read_plan, recompose
from miyu.typography import LayoutError


@pytest.fixture
def source(tmp_path):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    for i in range(2):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page.shapes.add_textbox(Pt(25), Pt(20), Pt(500), Pt(60)).text = f"原文 {i}"
        page.notes_slide.notes_text_frame.text = f"备注 {i}"
    data = CategoryChartData()
    data.categories = ["一月", "二月", "三月"]
    data.add_series("基准", [0, 1.25, None])
    data.add_series("报价", [1.2, 3.63, 8.8])
    page.shapes.add_chart(XL_CHART_TYPE.LINE, Pt(40), Pt(120), Pt(600), Pt(300), data)
    path = tmp_path / "source.pptx"
    deck.save(path)
    return path


def _text(value, box=(32, 24, 850, 80)):
    return {"kind": "text", "text": value, "box": box}


def _chart():
    return {"kind": "chart", "index": 1, "box": (40, 140, 520, 310)}


def _plan(source, layers, page=2):
    return {
        "version": "scene/1",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "scenes": [{"page": page, "purpose": "解释报价与基准的差值", "layers": layers}],
    }


def test_bind_across_pages_in_native_text_notes_and_table(source, tmp_path):
    info = inspect_source(source)
    chart = info["pages"][1]["charts"][0]
    assert chart["categories"] == [["一月", "二月", "三月"]]
    assert chart["series"][0] == {"name": "基准", "values": [0, 1.25, None]}
    table = {
        "kind": "table",
        "box": [50, 125, 610, 160],
        "widths": [1, 2],
        "rows": [["月份", "基准"], ["一月", "{{v:2:1:1:1}}%"], ["二月", "{{v:2:1:1:2}}%"]],
    }
    plan = _plan(source, [_text("相差 {{bp:2:1:2:2:1}} 个基点"), table], page=1)
    plan["scenes"][0]["notes"] = "反向计算为 {{bp:2:1:1:2:2}}，报价为 {{v:2:1:2:2}}%"
    path, output = tmp_path / "plan.json", tmp_path / "compiled.pptx"
    path.write_text(json.dumps(plan), encoding="utf-8")
    report = recompose(source, output, read_plan(path))
    assert report["changed"] == [1]
    assert report["source_sha256"] == info["source_sha256"] == plan["source_sha256"]
    assert report["charts"] == report["workbooks"] == 1
    with ZipFile(source) as old, ZipFile(output) as new:
        assert set(new.namelist()) == set(old.namelist())
        assert {p for p in old.namelist() if old.read(p) != new.read(p)} == {
            "ppt/slides/slide1.xml",
            "ppt/notesSlides/notesSlide1.xml",
        }
    slide = Presentation(output).slides[0]
    assert slide.shapes[0].text == "相差 238 个基点"
    assert slide.notes_slide.notes_text_frame.text == "反向计算为 -238，报价为 3.63%"
    cells = slide.shapes[1].table
    assert [cells.cell(i, 1).text for i in (1, 2)] == ["0%", "1.25%"]


def test_reanchored_plot_within_row_keeps_data_and_notes(source, tmp_path):
    row = {
        "kind": "row",
        "box": [48, 145, 864, 300],
        "gap": 24,
        "children": [
            _text("{{v:2:1:2:2}}%", (0, 0, 140, 100)),
            _chart(),
        ],
    }
    output = tmp_path / "adjusted.pptx"
    report = recompose(source, output, _plan(source, [row]))
    assert report["scene_metrics"]["2"]["chart_count"] == 1
    slide = Presentation(output).slides[1]
    label, plot = slide.shapes
    assert label.text == "3.63%"
    assert label.left == Pt(48)
    assert plot.left - (label.left + label.width) == pytest.approx(Pt(24), abs=2)
    assert plot.left + plot.width == pytest.approx(Pt(912), abs=2)
    assert plot.top == label.top == Pt(145)
    assert plot.chart.series[0].values == (0, 1.25, None)
    assert slide.notes_slide.notes_text_frame.text == "备注 1"


@pytest.mark.parametrize("long_index", [0, 1])
def test_row_moves_space_to_the_longer_statement(source, tmp_path, long_index):
    words = ["基准", "报价"]
    words[long_index] = "报价和基准之间的差距发生变化"
    row = {
        "kind": "row",
        "box": [56, 150, 500, 35],
        "gap": 20,
        "children": [dict(_text(w, (0, 0, 80, 35)), floor=22) for w in words],
    }
    output = tmp_path / "fitted.pptx"
    recompose(source, output, _plan(source, [row], page=1))
    shapes = Presentation(output).slides[0].shapes
    assert shapes[long_index].width > shapes[1 - long_index].width
    assert [s.text for s in shapes] == words
    assert all(s.text_frame.paragraphs[0].runs[0].font.size == Pt(22) for s in shapes)


@pytest.mark.parametrize(
    "reference",
    [
        "{{v:0:1:1:1}}",  # zero is not a valid page
        "{{v:3:1:1:1}}",
        "{{v:2:2:1:1}}",
        "{{v:2:1:3:1}}",
        "{{v:2:1:1:4}}",
        "{{v:2:1:1:3}}",  # blank is not zero
        "{{v:2:1:1:2:2}}",  # value doesn't take a baseline
        "{{bp:2:1:1:2}}",
        "{{bp:2:1:2:3:1}}",  # null baseline
        "{{bp:2:1:2:1:3}}",
        "{{eval(1)}}",
    ],
)
def test_bad_reference_never_publishes(source, tmp_path, reference):
    output = tmp_path / "bad.pptx"
    plan = _plan(source, [_text(reference), _chart()])
    with pytest.raises(LayoutError, match="第 2 页"):
        recompose(source, output, plan)
    assert not output.exists()


@pytest.mark.parametrize(
    "layers,reason",
    [
        ([_text("漏掉图表")], "每个源图表"),
        ([_text("重复图表"), _chart(), _chart()], "每个源图表"),
        ([_text("错误序号"), dict(_chart(), index=2)], "每个源图表"),
        ([_text("遮挡", (130, 200, 250, 60)), _chart()], "重叠"),
        ([_text("缩略图"), dict(_chart(), box=[45, 120, 50, 60])], "过小"),
        ([_text("没有空间", (22, 10, 80, 10)), _chart()], "无法排下"),
        ([_chart()], "缺少可编辑文字"),
    ],
)
def test_bad_geometry_fails_atomically(source, tmp_path, layers, reason):
    output = tmp_path / "bad.pptx"
    plan = _plan(source, [_text("可行")], page=1)
    plan["scenes"].extend(_plan(source, layers)["scenes"])
    with pytest.raises(LayoutError, match=reason):
        recompose(source, output, plan)
    assert not output.exists()


@pytest.mark.parametrize(
    "layer",
    [
        _text("右边界", (850, 300, 150, 75)),
        _text("下边界", (0, 530, 150, 75)),
        _text("无宽度", (45, 75, 0, 40)),
        dict(_text("参数"), href="https://example.org"),
        dict(_text("字体"), east="../file"),
        {"kind": "script", "box": [0, 0, 50, 50]},
        {
            "kind": "vector",
            "box": [0, 0, 10, 20],
            "color": "111111",
            "stroke": 1,
            "paths": [[[0, 0], [11, 20]]],
        },
        {
            "kind": "table",
            "box": [0, 0, 100, 100],
            "widths": [1, 1],
            "rows": [["列名", "值"], ["缺列"]],
        },
    ],
)
def test_schema_rejects_unbounded_or_unknown_content(source, layer):
    with pytest.raises(ValidationError):
        Narrative.model_validate(_plan(source, [layer]))


def test_reject_stale_or_ambiguous_plan(source, tmp_path):
    plan = _plan(source, [_text("新标题")], page=1)
    output = tmp_path / "bad.pptx"
    with pytest.raises(ValueError, match="摘要"):
        recompose(source, output, dict(plan, source_sha256="0" * 64))
    with pytest.raises(ValueError, match="超出原稿"):
        recompose(source, output, _plan(source, [_text("多余页")], page=3))
    with pytest.raises(ValidationError, match="多个重构计划"):
        Narrative.model_validate(dict(plan, scenes=plan["scenes"] * 2))
    assert not output.exists()


def test_only_bounded_plain_json(tmp_path):
    path = tmp_path / "input.json"
    path.write_bytes(b"{")
    link = tmp_path / "alias.json"
    link.symlink_to(path)
    with pytest.raises(ValueError, match="普通"):
        read_plan(link)
    with pytest.raises(ValidationError):
        read_plan(path)
    with path.open("wb") as file:
        file.truncate(8_388_609)
    with pytest.raises(ValueError, match="8 MiB"):
        read_plan(path)
