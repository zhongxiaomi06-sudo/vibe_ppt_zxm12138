from dataclasses import replace
from types import SimpleNamespace

from miyu.quality_eval import _fineprint
from miyu.quality_repair import _crossings, _protected
from miyu.quality_types import Box, Node, Scene


def test_never_gain_margin_by_moving_a_rule_through_a_separate_figure():
    plot = Node("map", "visual", Box(40, 45, 740, 460))
    line = Node("note", "source", Box(40, 524, 740, 32), text="Source", borders=(1, 0, 0, 0))

    def trial(*nodes):
        return SimpleNamespace(auto=(), scene=Scene(820, 560, nodes))

    first = trial(plot, line)
    moved = trial(plot, replace(line, box=replace(line.box, y=500)))
    assert not _protected(first, moved)
    assert _protected(moved, first) and _protected(moved, moved)
    assert _protected(first, trial(plot, replace(line, box=replace(line.box, y=512))))


def test_vertical_separator_honors_group_and_original_overlay():
    image = Node("photo", "visual", Box(220, 60, 280, 330), group="column")
    line = Node("copy", "label", Box(30, 75, 210, 150), text="Label", borders=(0, 2, 0, 0))
    assert _crossings(Scene(520, 400, (image, line))) == {("copy", "photo", 1)}
    assert not _crossings(Scene(520, 400, (image, replace(line, group="column"))))


def test_annotation_load_counts_length_not_dom_splits():
    def score(pieces, length, size):
        return _fineprint(
            [{"id": "diagram", "font": size, "box": {"w": length / pieces, "h": size * 1.2}}]
            * pieces,
            1000,
            lambda *_, **kw: None,
        )

    assert score(4, 600, 10) == score(1, 600, 10) > score(1, 600, 26)
    assert score(5, 70, 10) == 0
