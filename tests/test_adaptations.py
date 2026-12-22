import json
import shutil
from hashlib import sha256

import pytest
from lxml import html
from PIL import Image

from miyu.adaptations import _fit_bleed, adapt_artwork
from miyu.composition_mcp import Session


@pytest.fixture(scope="module")
def master(tmp_path_factory):
    t = Session(tmp_path_factory.mktemp("master"), (900, 840), required=["Open day"])
    slots = t.plan(
        [
            {
                "idea": name,
                "title": "Open day",
                "lead": "Meet the makers",
                "paper": "#FFFFFF",
                "ink": "#15151A",
                "accent": "#4F126A",
                "align": "center",
                "bleed": name == "Eclipse",
            }
            for name in ("Eclipse", "Sail", "Window")
        ]
    )
    w, h = slots[0]["frame"][2:]
    # No viewBox in this fragment. The original frame supplies its coordinates.
    t.draw(1, f'<circle cx="{w // 2}" cy="{h // 2}" r="{min(w, h) // 3}" fill="#1864E0"/>')
    t.draw(
        2,
        '<svg viewBox="-10 0 130 50"><path d="M0 0 L115 48 L0 48Z"/>'
        '<text x="62" y="13" font-size="8" fill="#BEBEBE">Studio</text></svg>',
    )
    t.draw(3, '<rect width="100%" height="100%" fill="#FFFFFF"/>')
    t.finish()
    return t.folder


@pytest.mark.parametrize(
    ("slot", "sizes"),
    [
        (True, [(800, 800)]),
        (4, [(800, 800)]),
        (1, []),
        (1, [(800, 640), (800, 640)]),
        (1, [(20, 100)]),
        (1, [(4000, 4000)]),
    ],
)
def test_bad_inputs_do_not_touch_files(tmp_path, slot, sizes):
    with pytest.raises(ValueError):
        adapt_artwork(tmp_path / "missing", slot, sizes, tmp_path / "result")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("frame", "expected"),
    [
        ([0, 0, 500, 510], [0, 0, 500, 500]),
        ([0, 290, 500, 510], [0, 300, 500, 500]),
        ([0, 0, 500, 320], [90, 0, 320, 320]),
        ([0, 100, 500, 700], [0, 200, 500, 500]),
        ([0, 50, 220, 210], [0, 50, 210, 210]),
        ([280, 50, 220, 210], [290, 50, 210, 210]),
    ],
)
def test_viewport_contains_all_drawing_without_leaking_into_gutters(frame, expected):
    assert _fit_bleed(frame, (500, 800), 1) == expected


def test_only_verified_art_is_adapted(tmp_path, master):
    altered = shutil.copytree(master, tmp_path / "altered")
    img = altered / "art-2.svg"
    img.chmod(0o600)
    img.write_text('<rect width="5" height="7"/>')
    with pytest.raises(ValueError, match="changed"):
        adapt_artwork(altered, 1, [(640, 640)], tmp_path / "proof")
    assert not (tmp_path / "proof").exists()
    with pytest.raises(FileExistsError):
        adapt_artwork(master, 1, [(600, 600)], tmp_path)


def test_one_design_three_outputs(tmp_path, master):
    output = tmp_path / "sizes"
    sizes = [(800, 800), (800, 1000), (720, 1280)]
    plans = json.loads((master / "plans.json").read_text())
    plan = plans[0]
    w, h = plan["boxes"]["art"][2:]
    result = adapt_artwork(master, 1, sizes, output)
    assert result == json.loads((output / "adaptations.json").read_text())
    assert result["source"]["passed"]
    assert result["technical_pass"] and result["usable_count"] == 3
    assert result["creative_count"] == 1
    assert result["artwork_sha256"] == sha256((master / "art-1.svg").read_bytes()).hexdigest()
    for row, size in zip(result["sizes"], sizes, strict=True):
        assert row["passed"] and row["size"] == list(size)
        assert row["file"] == f"{size[0]}x{size[1]}/index.png"
        assert row["sha256"] == sha256((output / row["file"]).read_bytes()).hexdigest()
        with Image.open(output / row["file"]) as image:
            assert image.size == size
        page = html.fromstring((output / row["html"]).read_text())
        svg = page.xpath("//figure/svg")[0]
        assert svg.get("viewbox") == f"0 0 {w} {h}"
        assert svg.get("preserveaspectratio") == "xMidYMid meet"
        assert svg.xpath("./circle")[0].get("fill") == "#1864E0"
        _, _, width, height = row["preflight"]["boxes"]["art"]
        assert abs(width * h - height * w) <= max(w, h)
        assert plan["type"]["display"] in row["preflight"]["loadedFaces"]
        assert page.xpath("//main/div[@data-role='title']")[0].text_content() == "Open day"
        assert page.xpath("//main/div[@data-role='subtitle']")[0].text_content() == plan["lead"]
        assert not page.xpath("//script|//img|//iframe")


def test_source_and_adaptations_must_pass_the_same_checks(tmp_path, master):
    output = tmp_path / "partial"
    result = adapt_artwork(master, 2, [(1000, 600)], output, brief="标注 Missing Mark。")
    assert not result["technical_pass"] and not result["creative_count"]
    assert result["source"]["selected"].startswith("paint-")
    paint = []
    for row in (result["source"], result["sizes"][0]):
        assert ["missing_required_copy", "Missing Mark"] in row["preflight"]["problems"]
        assert not row["passed"]
        doc = html.fromstring((output / row["html"]).read_text())
        assert doc.xpath("//figure/svg")[0].get("viewbox") == "-10 0 130 50"
        paint.append(doc.xpath("//figure/svg/text")[0].get("style"))
    assert paint[0] and paint[0] == paint[1]


def test_failed_measurement_cannot_be_credited(tmp_path, master, monkeypatch):
    monkeypatch.setattr("miyu.adaptations._reflow", lambda *args: None)
    result = adapt_artwork(master, 1, [(130, 4000)], tmp_path / "infeasible")
    assert result["source"]["passed"] and not result["technical_pass"]
    assert result["sizes"][0]["preflight"]["problems"] == [["no_feasible_layout"]]
    assert not result["usable_count"] and not result["creative_count"]


def test_empty_master_never_gets_creative_credit(tmp_path, master):
    result = adapt_artwork(master, 3, [(800, 1000)], tmp_path / "failed")
    assert ["empty_picture"] in result["source"]["preflight"]["problems"]
    assert not result["technical_pass"] and result["creative_count"] == 0
