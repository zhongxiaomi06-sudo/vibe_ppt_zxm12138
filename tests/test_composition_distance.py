"""Synthetic marks isolate layout, palette, position and hierarchy independently."""

import json

import pytest
from PIL import Image, ImageDraw

from miyu.composition_distance import compare_designs

SIDE = {
    "title": [24, 50, 142, 54],
    "lead": [24, 136, 112, 24],
    "art": [216, 30, 160, 240],
    "note": [24, 270, 50, 8],
}
STACK = {
    "title": [24, 20, 340, 52],
    "lead": [24, 82, 180, 22],
    "art": [24, 118, 352, 140],
    "note": [24, 270, 50, 8],
}


def render(path, boxes, colors=("white", "black"), scale=1):
    image = Image.new("RGB", (400 * scale, 300 * scale), colors[0])
    draw = ImageDraw.Draw(image)
    for role, rect in boxes.items():
        x, y, w, h = (n * scale for n in rect)
        if role == "art":
            draw.ellipse((x, y, x + w - 1, y + h - 1), fill=colors[1])
        else:
            draw.rectangle((x, y, x + w - 1, y + h - 1), fill=colors[1])
    image.save(path)
    return path


@pytest.mark.parametrize("palette", [("black", "white"), ("#f2ae33", "#7199ff")])
def test_recolor_and_small_nudges_are_one_design(tmp_path, palette):
    a = render(tmp_path / "a.png", SIDE)
    b = render(tmp_path / "b.png", SIDE, palette)
    result = compare_designs(a, b, SIDE, SIDE)
    assert not result["distinct"] and result["distance"] == 0
    # Even shifting in both axes and changing the palette is still a small edit.
    shifted = {key: [x + 12, y + 9, w, h] for key, (x, y, w, h) in SIDE.items()}
    b = render(b, shifted, palette)
    assert not compare_designs(a, b, SIDE, shifted)["distinct"]


def test_resolution_and_moving_just_a_small_note_do_not_count(tmp_path):
    a = render(tmp_path / "a.png", SIDE)
    b = render(tmp_path / "b.png", SIDE, scale=2)
    double = {key: [v * 2 for v in values] for key, values in SIDE.items()}
    assert not compare_designs(a, b, SIDE, double)["distinct"]
    changed = {**SIDE, "note": [300, 12, 50, 8]}
    assert not compare_designs(a, render(b, changed), SIDE, changed)["distinct"]


@pytest.mark.parametrize(
    "changed",
    [
        STACK,  # columns to rows
        {key: [400 - x - w, y, w, h] for key, (x, y, w, h) in SIDE.items()},
        {**SIDE, "art": [256, 90, 80, 120]},  # fixed center, a quarter of the area
        {**SIDE, "title": [24, 68, 142, 18]},  # change type scale without moving center
    ],
)
def test_visible_recomposition_is_symmetric_and_serializable(tmp_path, changed):
    # The two colours have nearly equal luminance. Their boundary is still visible.
    colors = ("#ff0000", "#008200")
    a = render(tmp_path / "a.png", SIDE, colors)
    b = render(tmp_path / "b.png", changed, colors)
    result = compare_designs(a, b, SIDE, changed)
    assert result["distinct"], result
    assert result == compare_designs(b, a, changed, SIDE)
    assert result["reasons"] and json.loads(json.dumps(result, allow_nan=False)) == result
    assert all(0 < result[k] <= 1 for k in ("geometry", "visual", "distance"))


def test_both_sources_of_evidence_are_required(tmp_path):
    a = render(tmp_path / "a.png", SIDE)
    b = render(tmp_path / "b.png", STACK)
    assert not compare_designs(a, a, SIDE, STACK)["distinct"]  # metadata alone
    assert not compare_designs(a, b, SIDE, SIDE)["distinct"]  # graphic replacement alone
    assert not compare_designs(a, b, {}, {})["distinct"]
    # Fully transparent pixels cannot provide evidence, even if the RGB channels differ.
    with Image.open(b) as image:
        image.putalpha(0)
        image.save(tmp_path / "empty.png")
    assert not compare_designs(a, tmp_path / "empty.png", SIDE, STACK)["distinct"]


def test_title_scale_survives_detailed_neighboring_art(tmp_path):
    smaller = {**SIDE, "title": [24, 68, 142, 18]}
    a = render(tmp_path / "a.png", SIDE)
    b = render(tmp_path / "b.png", smaller)
    for path in (a, b):
        with Image.open(path) as source:
            image = source.copy()
        draw = ImageDraw.Draw(image)
        for x in range(216, 376, 6):
            draw.rectangle((x, 30, x + 2, 269), fill="black")
        image.save(path)
    result = compare_designs(a, b, SIDE, smaller)
    assert result["position"] == 0 and result["scale"] > 0
    assert result["local"] > result["edge"] and result["distinct"]


def test_invalid_dimensions_never_enter_json(tmp_path):
    a = render(tmp_path / "a.png", SIDE)
    for width in (-5, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="title"):
            compare_designs(a, a, SIDE, {**SIDE, "title": [0, 0, width, 1]})
