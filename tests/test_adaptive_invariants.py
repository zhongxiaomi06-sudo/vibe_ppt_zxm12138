"""End-to-end contracts on synthetic field notes, with no model or Office dependency."""

import hashlib
from copy import deepcopy
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt
from pydantic import ValidationError

from miyu import Narrative, recompose
from miyu.design_audit import assess
from miyu.typography import LayoutError

VALUES = (-4.75, 0, 2.125)
CATEGORIES = ["河岸", "林缘", "岩坡"]
CITATION = "来源  气象记录开放样本  https://example.org/stations?region=west&year=2018"
DETAIL = "清晨记录取样区内三个独立传感器的读数，避免把单次异常误判为持续变化。"


def _source(tmp_path, count, chart=None, notes=True):
    pptx = Presentation()
    pptx.slide_width, pptx.slide_height = Pt(960), Pt(540)
    for i in range(1, count + 1):
        page = pptx.slides.add_slide(pptx.slide_layouts[6])
        page.shapes.add_textbox(Pt(20), Pt(25), Pt(500), Pt(65)).text = f"保留观测记录 {i}"
        if notes:
            page.notes_slide.notes_text_frame.text = f"原始注释 {i}"
        if i == chart:
            data = CategoryChartData()
            data.categories = CATEGORIES
            data.add_series("相对温差（℃）", VALUES)
            page.shapes.add_chart(XL_CHART_TYPE.LINE, Pt(300), Pt(150), Pt(510), Pt(270), data)
    path = tmp_path / "field-study.pptx"
    pptx.save(path)
    return path


def _text(value, box, size=20, role="body", color="233048"):
    return {"kind": "text", "text": value, "box": box, "size": size, "role": role, "color": color}


def _rect(box, color="E3EEED"):
    return {"kind": "rect", "color": color, "box": box}


def _cards(number, annotate=True):
    layers = [
        _text(f"观测站报告 {number}", [42, 14, 370, 24], 13, "caption"),
        _text("山坡微气候的空间差异", [42, 48, 810, 73], 37, "headline"),
    ]
    for j, (name, value) in enumerate(zip(CATEGORIES, VALUES, strict=True)):
        x = 42 + j * 297
        layers.extend(
            [
                _rect([x, 145, 270, 213]),
                _text(name, [x + 16, 161, 237, 40], 18, color="E0E9E8"),
                _text(f"{value:+.3f} ℃", [x + 16, 211, 238, 66], 41, "figure"),
                _text(f"H{j + 1} · 样点 {number}-{j + 1}", [x + 16, 300, 238, 35], 14),
            ]
        )
    layers.extend(
        [_text(DETAIL, [42, 390, 856, 45], 14), _text(CITATION, [42, 490, 803, 32], 11, "source")]
    )
    scene = {"page": number, "purpose": "按地形解释温差", "layers": layers}
    if annotate:
        scene["notes"] = f"讲者备注 {number}\n" + DETAIL
    return scene


def _mixed_chart(page, shared):
    layers = [
        _text("哪种地形的表面温差更大？", [44, 32, 824, 56], 36, "headline"),
        _rect([46, 125, 254, 286]),
        _text("岩坡读数", [62, 166, 222, 36], 14),
        _text("{{v:" + str(page) + ":1:1:3}} ℃", [62, 213, 222, 69], 45, "figure"),
        _text("本地实测", [62, 309, 222, 45], 14),
    ]
    if shared:
        layers.append(_rect([320, 122, 590, 336]))
    layers.extend(
        [
            _text("各站偏离基准温度的幅度", [339, 136, 532, 32], 15),
            {"kind": "chart", "box": [338, 178, 548, 222]},
            _text("各地貌采用同一基准气温", [339, 404, 506, 41], 14),
            _text(CITATION, [42, 490, 803, 32], 11, "source"),
        ]
    )
    return {
        "page": page,
        "purpose": "用实测记录解释温度差别",
        "notes": "样本包含负值与零。",
        "layers": layers,
    }


def _plan(path, *scenes):
    return {
        "version": "scene/1",
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "scenes": list(scenes),
    }


def _compact(text):
    return "".join(text.split())


def _verify_labels(slide, scene):
    projected = [_compact(s.text) for s in slide.shapes if s.has_text_frame and s.text.strip()]
    notes = _compact(slide.notes_slide.notes_text_frame.text) if slide.has_notes_slide else ""
    if scene.get("notes"):
        assert _compact(scene["notes"]) in notes
    for layer in scene["layers"]:
        if layer["kind"] != "text":
            continue
        value = _compact(layer["text"]).replace("{{v:" + str(scene["page"]) + ":1:1:3}}", "2.125")
        if value in (_compact(CITATION), _compact(DETAIL)):
            assert value in projected or value in notes
        else:
            assert projected.count(value) == 1
    return projected


def _parts(path):
    with ZipFile(path) as package:
        return {part: package.read(part) for part in package.namelist()}


@pytest.mark.parametrize("adaptive", [False, True])
def test_mixed_evidence_replay_preserves_facts_and_plan(tmp_path, adaptive):
    path = _source(tmp_path, 6, chart=2)
    source_before = path.read_bytes()
    scenes = [_cards(5), _cards(3), _cards(1), _mixed_chart(2, False), _cards(4)]
    request = _plan(path, *scenes)
    backup = deepcopy(request)
    validated = Narrative.model_validate(request)
    snapshot = validated.model_dump_json()
    a, b = tmp_path / "first.pptx", tmp_path / "second.pptx"
    result = recompose(path, a, request, adaptive=adaptive)
    assert request == backup
    second = recompose(path, b, validated, adaptive=adaptive)
    assert validated.model_dump_json() == snapshot
    assert path.read_bytes() == source_before
    assert _parts(a) == _parts(b)
    assert result["composition"] == second["composition"]
    assert sorted(result["changed"]) == [1, 2, 3, 4, 5]
    if adaptive:
        choices = list(result["composition"].values())
        assert any(c["topology"] != "source" for c in choices)
        assert any(c["folded_into_notes"] for c in choices)
        assert len({c["region"] for c in choices}) > 1
    slides = Presentation(a).slides
    for scene in scenes:
        _verify_labels(slides[scene["page"] - 1], scene)
    assert slides[5].shapes[0].text == "保留观测记录 6"
    before, after = _parts(path), _parts(a)
    untouched = [
        k
        for k in before
        if k.startswith("ppt/embeddings/")
        or k in ("ppt/slides/slide6.xml", "ppt/notesSlides/notesSlide6.xml")
    ]
    assert any(k.endswith(".xlsx") for k in untouched)
    assert all(before[k] == after[k] for k in untouched)
    (chart,) = [s.chart for s in slides[1].shapes if s.has_chart]
    assert tuple(chart.series[0].values) == VALUES
    assert [c.label for c in chart.plots[0].categories] == CATEGORIES


def test_shared_background_for_caption_and_plot(tmp_path):
    path = _source(tmp_path, 1, chart=1)
    scene = _mixed_chart(1, True)
    dest = tmp_path / "chart.pptx"
    recompose(path, dest, _plan(path, scene), adaptive=True)
    page = Presentation(dest).slides[0]
    _verify_labels(page, scene)
    assert [tuple(obj.chart.series[0].values) for obj in page.shapes if obj.has_chart] == [VALUES]


def test_compare_exact_and_adaptive_contrast_on_plain_page(tmp_path):
    path = _source(tmp_path, 1)
    scene = {
        "page": 1,
        "purpose": "提示操作",
        "layers": [
            _rect([115, 130, 620, 140], "171A21"),
            _text("请先校准测量设备", [140, 158, 530, 65], 28, color="212329"),
        ],
    }
    plan = _plan(path, scene)
    raw, fixed = tmp_path / "exact.pptx", tmp_path / "fixed.pptx"
    recompose(path, raw, plan, adaptive=False)
    recompose(path, fixed, plan, adaptive=True)
    assert assess(raw)["summary"]["low_contrast_pages"] == 1
    assert assess(fixed)["summary"]["low_contrast_pages"] == 0
    assert Presentation(fixed).slides[0].shapes[1].text == "请先校准测量设备"


def test_no_notes_part_must_keep_small_print_on_slide(tmp_path):
    path = _source(tmp_path, 1, notes=False)
    scene = _cards(1, annotate=False)
    dest = tmp_path / "all-visible.pptx"
    recompose(path, dest, _plan(path, scene), adaptive=True)
    slide = Presentation(dest).slides[0]
    assert not slide.has_notes_slide
    projected = _verify_labels(slide, scene)
    assert _compact(CITATION) in projected and _compact(DETAIL) in projected


def test_preserve_custom_path_and_exact_positions(tmp_path):
    path = _source(tmp_path, 1)
    scene = _cards(1)
    scene["layers"].insert(
        0,
        {
            "kind": "vector",
            "box": [22, 112, 900, 26],
            "paths": [[[0, 10], [386, 16], [510, 4], [900, 19]]],
            "color": "012345",
            "stroke": 2,
        },
    )
    plan = _plan(path, scene)
    a, b = tmp_path / "exact.pptx", tmp_path / "adaptive.pptx"
    recompose(path, a, plan, adaptive=False)
    recompose(path, b, plan, adaptive=True)
    assert _parts(a) == _parts(b)
    assert b"custGeom" in _parts(b)["ppt/slides/slide1.xml"]


@pytest.mark.parametrize("connector", ["→", "←"])
def test_preserve_explicit_direction_on_process_pages(tmp_path, connector):
    path = _source(tmp_path, 1)
    blocks = ["初次登记", "人工复查", "发送通告"]
    scene = {
        "page": 1,
        "purpose": "讲解任务流转",
        "layers": [_text("告警单如何提交到终端？", [45, 30, 810, 60], 35, "headline")],
    }
    for i, stage in enumerate(blocks):
        x = 48 + 305 * i
        scene["layers"].extend(
            [
                _rect([x, 190, 230, 116]),
                _text(stage, [x + 12, 213, 206, 49], 21),
            ]
        )
        if i < 2:
            scene["layers"].append(_text(connector, [x + 251, 215, 38, 45], 26))
    dest = tmp_path / "process.pptx"
    recompose(path, dest, _plan(path, scene), adaptive=True)
    page = Presentation(dest).slides[0]
    visible = [(_compact(s.text), s.left) for s in page.shapes if s.has_text_frame and s.text]
    left_to_right = sorted(
        [item for item in visible if item[0] in [*blocks, connector]], key=lambda v: v[1]
    )
    assert [a for a, _ in left_to_right] == [blocks[0], connector, blocks[1], connector, blocks[2]]


def test_archive_does_not_discard_source_that_prefixes_another(tmp_path):
    path = _source(tmp_path, 1)
    scene = _cards(1)
    # Two distinct observations. One URL is a prefix of the other.
    scene["notes"] = CITATION + "0"
    dest = tmp_path / "similar-sources.pptx"
    recompose(path, dest, _plan(path, scene), adaptive=True)
    slide = Presentation(dest).slides[0]
    notes = slide.notes_slide.notes_text_frame.text.splitlines()
    projected = [_compact(shape.text) for shape in slide.shapes if shape.has_text_frame]
    assert scene["notes"] in notes
    assert CITATION in notes or _compact(CITATION) in projected


def test_full_notes_do_not_truncate_or_discard_competing_source(tmp_path):
    path = _source(tmp_path, 1)
    scene = _cards(1)
    scene["notes"] = "保留原有逐字讲稿" * 500
    dest = tmp_path / "long-notes.pptx"
    recompose(path, dest, _plan(path, scene), adaptive=True)
    slide = Presentation(dest).slides[0]
    assert _compact(CITATION) in _verify_labels(slide, scene)
    assert slide.notes_slide.notes_text_frame.text == scene["notes"]


def test_plan_order_does_not_steer_layout(tmp_path):
    path = _source(tmp_path, 4)
    scenes = [_cards(i) for i in range(1, 5)]
    a, b = tmp_path / "forward.pptx", tmp_path / "reverse.pptx"
    recompose(path, a, _plan(path, *scenes), adaptive=True)
    recompose(path, b, _plan(path, *reversed(scenes)), adaptive=True)
    assert _parts(a) == _parts(b)


@pytest.mark.parametrize("invalid", ["duplicate", "out_of_range", "unknown_link"])
def test_invalid_multislide_plan_does_not_publish_partial_work(tmp_path, invalid):
    path = _source(tmp_path, 2)
    first, second = _cards(1), _cards(2)
    if invalid == "duplicate":
        second["page"] = 1
    elif invalid == "out_of_range":
        second["page"] = 7
    else:
        second["layers"][4]["text"] = "{{v:1:1:1:1}}"
    dest = tmp_path / "bad.pptx"
    with pytest.raises((ValidationError, LayoutError, ValueError)):
        recompose(path, dest, _plan(path, first, second), adaptive=True)
    assert not dest.exists()
