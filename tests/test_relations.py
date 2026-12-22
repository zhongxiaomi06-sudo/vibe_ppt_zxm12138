"""Adaptive content is part of the compiler, independent of any inference service."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest
from mcp import Client
from pptx import Presentation
from pptx.util import Pt
from pydantic import ValidationError

from miyu import Narrative, recompose
from miyu.bridge import create_server
from miyu.marks import place_marks
from miyu.narrative import Label, Link, Relation, Scale
from miyu.relations import apply_links, place
from miyu.typography import LayoutError

PALETTE = ["147361", "C63D26"]
BRANCHES = [
    {"when": "价格上涨", "why": "需求增加", "result": "销量或增加"},
    {"when": "供给减少", "why": "生产中断", "result": "销量或降低"},
]
FLOW = {
    "kind": "relation",
    "origin": "价格信号",
    "links": BRANCHES,
    "palette": PALETTE,
    "box": [45, 120, 865, 330],
    "host_editable": True,
}
PLAN = {
    "source_sha256": "a" * 64,
    "scenes": [{"page": 1, "purpose": "说明不同方向", "layers": [FLOW]}],
}
SCALES = {
    "kind": "bars",
    "box": [40, 90, 515, 282],
    "marks": [{"value": "5.00"}, {"value": "10.00"}],
}


def test_contract():
    schema = Path(__file__).parents[1] / "specs/004-narrative-layout/contracts/scene.schema.json"
    assert json.loads(schema.read_text()) == Narrative.model_json_schema()


def test_host_content_not_persisted_and_cannot_read_values():
    spec = Narrative.model_validate(PLAN)
    edited = apply_links(spec, [Link(**(b | {"result": "新结论"})) for b in BRANCHES])
    assert spec.scenes[0].layers[0].links[0].result == "销量或增加"
    assert edited.scenes[0].layers[0].links[0].result == "新结论"
    with pytest.raises(ValidationError):
        Link(when="{{v:2:1:1:1}}", why="示例", result="测试")
    with pytest.raises(ValueError):
        apply_links(spec, BRANCHES[:1])
    for layers in [[FLOW, FLOW], [FLOW | {"host_editable": False}]]:
        spec = Narrative.model_validate(PLAN | {"scenes": [PLAN["scenes"][0] | {"layers": layers}]})
        with pytest.raises(ValueError):
            apply_links(spec, BRANCHES)


def test_free_and_common_origins_change_the_reading_order():
    fork = place(Relation.model_validate(FLOW))
    line = place(Relation.model_validate(FLOW | {"origin": None}))

    def results(items):
        return [i.box for i in items if isinstance(i, Label) and i.role == "headline"]

    assert results(fork)[0][0] == results(fork)[1][0]
    assert results(line)[0][0] < results(line)[1][0]
    with pytest.raises(LayoutError):
        place(Relation.model_validate(FLOW | {"box": [40, 40, 220, 95]}))


def test_marks_zero_origin_and_precision():
    nodes = place_marks(Scale.model_validate(SCALES))
    assert nodes[0].box[0] == nodes[1].box[0]
    assert nodes[0].box[2] * 2 == nodes[1].box[2]
    assert nodes[-2].text == "5.00"
    data = Scale.model_validate(
        SCALES
        | {
            "kind": "intervals",
            "ticks": ["0", "10", "20"],
            "marks": [{"value": "8", "interval": ["3", "13"]}, {"value": "18"}],
        }
    )
    points = [p for p in place_marks(data) if p.kind == "oval"]
    assert points[1].box[0] - points[0].box[0] == pytest.approx((515 - 76) / 2)


@pytest.mark.parametrize(
    "invalid",
    [
        {"marks": [{"value": "0"}, {"value": "0"}]},
        {"marks": [{"value": "1"}, {"value": "-1"}]},
        {"kind": "intervals", "ticks": ["1", "2"]},
        {"kind": "intervals", "ticks": ["0", "5", "5", "10"]},
        {
            "kind": "intervals",
            "ticks": ["0", "10"],
            "marks": [{"value": "5", "interval": ["6", "8"]}, {"value": "9"}],
        },
    ],
)
def test_never_draw_outside_the_scale(invalid):
    with pytest.raises(ValidationError):
        Scale.model_validate(SCALES | invalid)


def test_mcp_revision_only_changes_enabled_page(tmp_path):
    server = create_server(tmp_path)
    source = tmp_path / "inbox/source.pptx"
    plan = source.with_name("plan.json")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    for n in range(2):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page.shapes.add_textbox(Pt(20), Pt(20), Pt(500), Pt(100)).text = str(n)
    deck.save(source)
    data = PLAN | {"source_sha256": sha256(source.read_bytes()).hexdigest()}
    plan.write_text(json.dumps(data))

    async def run():
        outputs = []
        async with Client(server) as client:
            for patch in [{}, {"links": [BRANCHES[0], BRANCHES[1] | {"result": "库存回落"}]}]:
                result = await client.call_tool(
                    "miyu_recompose", {"filename": source.name, "plan_filename": plan.name} | patch
                )
                assert not result.is_error and "库存回落" not in str(result)
                outputs.append(tmp_path / result.structured_content["pptx"])
        return outputs

    first, second = asyncio.run(run())
    with ZipFile(first) as a, ZipFile(second) as b:
        assert [k for k in a.namelist() if a.read(k) != b.read(k)] == ["ppt/slides/slide1.xml"]
        assert "库存回落" in b.read("ppt/slides/slide1.xml").decode()
    data["scenes"] = [
        {
            "page": 2,
            "purpose": "遮挡阻断",
            "layers": [
                {"kind": "text", "text": "不得覆盖", "box": [30, 30, 250, 90]},
                {"kind": "rect", "color": "FFFFFF", "box": [0, 0, 600, 300]},
            ],
        }
    ]
    with pytest.raises(LayoutError, match="遮住"):
        recompose(source, tmp_path / "bad.pptx", data)
