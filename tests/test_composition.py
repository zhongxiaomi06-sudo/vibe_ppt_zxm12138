"""Geometry and renderer regressions. No inference and no external processes beyond fc-match."""

from __future__ import annotations

import base64
import io
import sys
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

from miyu import Chart, Source, design, edit, export_pptx, studio
from miyu.composition import explain
from miyu.knowledge import RULES
from miyu.measure import _units, columns, fit_measured
from miyu.models import Selection
from miyu.typography import LayoutError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from examples.studio.run import run

sys.path.pop(0)


@pytest.fixture(autouse=True)
def planning(monkeypatch):
    def choose(name, brief, title, section, page):
        return Selection(
            page=page,
            sentences=section.sentences,
            lead=0,
            support=min(1, len(section.sentences) - 1),
            intent="explain",
            snippet="return 42" if section.asset and section.asset.label.endswith(".jsx") else "",
        )

    monkeypatch.setattr(studio, "_local_model", lambda name: "renderer-test")
    monkeypatch.setattr(studio, "_select", choose)


def test_solve():
    widths = columns(720, [1, 2], [285, 100], 42)
    assert sum(widths) == pytest.approx(678) and widths[0] >= 285
    with pytest.raises(LayoutError):
        columns(30, [1, 1], [15, 16])


def test_lexical_break_and_units():
    units = _units("增长 31.79 亿美元，约 41 公里。")
    assert any("31.79 亿美元" in item for item in units)
    assert any("41 公里" in item for item in units)
    _, lines = fit_measured(
        "下一轮，怎样判断稿子好不好讲？", 837, 206, 73, 25, 1.25, "PingFang SC", True
    )
    assert all(not line.endswith("判") for line in lines)
    with pytest.raises(LayoutError):
        fit_measured("过长" * 40, 50, 35, 36, 22, 1.3, "PingFang SC")


@pytest.mark.parametrize(
    "case,opening",
    [("science", "negative"), ("business", "curve"), ("code", "proof"), ("week", "index")],
)
def test_evidence_changes_composition(tmp_path, case, opening):
    deck = run(case, "renderer-test")
    trace = explain(deck)
    assert trace[0]["candidates"][0]["name"] == opening
    assert all(r["candidates"][0]["why"] for r in trace)
    path = export_pptx(deck, tmp_path / f"{case}.pptx")
    p = Presentation(path)
    assert len(p.slides) == len(deck.slides)
    assert all(s.has_notes_slide and s.notes_slide.notes_text_frame.text for s in p.slides)
    if case == "science":
        assert trace[-1]["candidates"][0]["name"] == "triangle"
        assert len(p.slides[-1].shapes) > 8
    if case == "business":
        assert sum(shape.has_chart for s in p.slides for shape in s.shapes) == 2
        assert trace[1]["candidates"][0]["name"] != trace[3]["candidates"][0]["name"]
    changed = edit(deck, "s2", title="只换本页")
    revised = explain(changed)
    assert trace[:1] + trace[2:] == revised[:1] + revised[2:]


def test_no_negative_space_on_bright_frame():
    f = io.BytesIO()
    Image.new("RGB", (320, 180), "white").save(f, format="PNG")
    deck = design(
        "课堂",
        [
            Source(id="doc", label="图", text="先看图片。"),
            Source(id="img", label="图像", image=base64.b64encode(f.getvalue()).decode()),
        ],
    )
    cover = explain(deck)[0]
    assert cover["candidates"][0]["name"] == "plate"
    assert "negative" in cover["rejected"]


@pytest.mark.parametrize(
    "labels,values",
    [(["甲", "乙"], [1, 2]), (["2023", "2024"], [2, 2]), (["2024", "2022"], [5, 3])],
)
def test_no_spurious_trend(labels, values):
    deck = design(
        "演示",
        [Source(id="csv", label="销售", chart=Chart(name="销售", labels=labels, values=values))],
    )
    assert "curve" not in [c["name"] for c in explain(deck)[0]["candidates"]]


def test_pinned_layout_must_remain_feasible():
    from miyu import revise

    deck = run("business", "renderer-test")
    pinned = revise(deck, "s2", "固定构图")
    assert pinned.slides[1].composition == explain(deck)[1]["chosen"]
    alternative = revise(pinned, "s2", "换个构图")
    assert alternative.slides[1].composition != pinned.slides[1].composition
    assert alternative.slides[2:] == deck.slides[2:]
    assert revise(alternative, "s2", "解除固定") == deck
    with pytest.raises(LayoutError):
        explain(edit(deck, "s2", composition="negative"))


def test_irregular_years_keep_original_chart():
    deck = design(
        "调查",
        [
            Source(
                id="series",
                label="时间",
                chart=Chart(name="人数", labels=["2015", "2023", "2024"], values=[10, 20, 30]),
            )
        ],
    )
    assert explain(deck)[0]["chosen"] != "curve"
    assert deck.slides[1].layout == "chart"


def test_discourse_and_duplicate_lead_do_not_hide_chart_evidence():
    decision = Selection(
        page="p1",
        sentences=["客流增加。", "全年新增 53 万人。", "这一项包括临时访客。"],
        lead=2,
        support=2,
        intent="explain",
    )
    assert studio.hierarchy(decision) == (0, 1)
    decision = Selection(
        page="p2",
        sentences=["照片中的物体投下长影。", "影长约 47 米。", "估计高度约 3 米。"],
        lead=1,
        support=1,
        intent="quantity",
    )
    assert studio.hierarchy(decision) == (1, 2)


def test_revision_anchor_can_override_an_unrelated_pick():
    assert (
        studio._anchor("正文改用重新分段这句", {"a": "原文。", "b": "重新分段后再核对。"}, "a")
        == "b"
    )
    assert studio._anchor("正文换一句", {"a": "原文。", "b": "重新分段后再核对。"}, "a") == "a"


def test_plain_material_supplies_a_quote_and_a_sequence():
    source = Source(
        id="notes",
        label="记录",
        text="观察到“侧光”。另有一次验证。\n\n实验流程。取样时，记录时间。观察时，区分光源。",
    )
    deck = design("实验报告", [source])
    assert explain(deck)[0]["chosen"] == "quotation"
    assert [i.label for i in deck.slides[2].items] == ["取样", "观察"]
    assert deck.slides[2].notes.count("区分光源") == 1


def test_rule_ids_are_unique():
    assert len({r.name for r in RULES}) == len(RULES)
    assert all(r.benefit and r.fail for r in RULES)
