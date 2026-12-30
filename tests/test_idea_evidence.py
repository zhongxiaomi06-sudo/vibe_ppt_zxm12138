import json

import pytest
from PIL import Image, ImageDraw

from miyu.idea_evidence import plan_signals, render_signals


def assert_pairs(rows):
    assert [r["pair"] for r in rows] == [[1, 2], [1, 3], [2, 3]]
    for row in rows:
        assert set(row) == {"pair", "reason", "risk", "similarity"}
        assert 0 <= row["similarity"] <= 1 and row["reason"]
        assert isinstance(row["risk"], bool)


@pytest.mark.parametrize(
    "ideas",
    [
        [
            "Bold red vector poster of a bird pulling a kite through the clouds.",
            "A bird pulling a kite through clouds, blue watercolor illustration.",
            "Clouds pack a tiny puppet theatre.",
        ],
        [
            "蓝色极简海报，纸船从掌心起航",
            "黑白水彩插画：一艘纸船从掌心起航",
            "一只手折成山峰，纸船停在山脚。",
        ],
    ],
)
def test_style_only_changes_are_flagged_without_echoing_ideas(ideas):
    signals = plan_signals(ideas)
    assert_pairs(signals)
    assert [r["risk"] for r in signals] == [True, False, False]
    for idea in ideas:
        assert idea not in json.dumps(signals, ensure_ascii=False)
    reversed_pairs = plan_signals(ideas[::-1])
    assert [r["similarity"] for r in reversed_pairs] == [r["similarity"] for r in signals[::-1]]


def test_word_order_and_missing_evidence():
    rows = plan_signals(["Bird chases kite", "Kite chases bird", "Red, blue, bold."])
    assert not any(r["risk"] for r in rows)
    assert rows[1]["reason"] == rows[2]["reason"] == "insufficient_idea_terms"
    assert rows[1]["similarity"] == 0
    with pytest.raises(ValueError):
        plan_signals(["one", "two"])


def picture(tmp_path, n, box, mark):
    x, y, width, height = box
    canvas = Image.new("RGB", (520, 480), "orange")
    pen = ImageDraw.Draw(canvas)
    pen.rectangle((x, y, x + width - 1, y + height - 1), fill="#071632" if n == 1 else "white")
    if mark:
        mark(pen)
    path = tmp_path / f"{n}.png"
    canvas.save(path)
    return path


def test_art_comparison_ignores_page_frame_palette_and_scale(tmp_path):
    boxes = [[80, 80, 310, 370], [200, 10, 300, 150], [20, 140, 320, 250]]
    images = [
        picture(
            tmp_path,
            1,
            boxes[0],
            lambda p: p.polygon([(100, 410), (200, 210), (300, 410)], fill="yellow"),
        ),
        picture(
            tmp_path,
            2,
            boxes[1],
            lambda p: p.polygon([(360, 140), (410, 40), (460, 140)], fill="purple"),
        ),
        picture(tmp_path, 3, boxes[2], lambda p: p.ellipse((40, 160, 240, 360), fill="blue")),
    ]
    rows = render_signals(images, [{"art": box} for box in boxes])
    assert_pairs(rows)
    assert [r["risk"] for r in rows] == [True, False, False]
    assert str(tmp_path) not in json.dumps(rows)


def test_blank_art_and_invalid_bounds(tmp_path):
    box = [30, 30, 300, 300]
    blank = picture(tmp_path, 1, box, None)
    assert all(
        not r["risk"] and r["reason"] == "insufficient_art_edges"
        for r in render_signals([blank] * 3, [{"art": box}] * 3)
    )
    for bounds in ([], [{}] * 3, [{"art": [0, 0, 500, 481]}] * 3, [{"art": [0, 0, 0, 10]}] * 3):
        with pytest.raises(ValueError):
            render_signals([blank] * 3, bounds)


def test_dense_distinct_patterns_do_not_agree_just_because_ink_mass_is_even(tmp_path):
    box = [0, 0, 288, 288]

    def stripes(pen, horizontal):
        for i in range(4, 288, 8):
            line = (0, i, 287, i) if horizontal else (i, 0, i, 287)
            pen.line(line, fill="red", width=3)

    images = [
        picture(tmp_path, i, box, lambda p, direction=i: stripes(p, direction == 2))
        for i in range(3)
    ]
    rows = render_signals(images, [{"art": box}] * 3)
    assert [r["risk"] for r in rows] == [True, False, False]
