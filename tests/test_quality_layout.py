"""Geometric invariants for generated alternatives, independent of visual scoring."""

from dataclasses import replace
from itertools import combinations

import pytest

from miyu.quality_layout import propose
from miyu.quality_types import Box, Node, Scene

EMPTY = Box(0, 0, 0, 0)


def article():
    return Scene(
        1280,
        720,
        (
            Node("a", "title", EMPTY, text="潮汐如何影响岩岸", bold=True),
            Node("b", "subtitle", EMPTY, text="从微观到宏观"),
            Node("c", "body", EMPTY, text="潮水退去时，一些生物会将海水留在壳内。"),
            Node("d", "visual", Box(0, 0, 520, 340)),
            Node("e", "meta", EMPTY, text="Field notes"),
            Node("f", "source", EMPTY, text="观察记录"),
        ),
    )


def verify(source, variants):
    assert variants
    assert len({c.name for c in variants}) == len(variants)
    for c in variants:
        assert c.reasons
        nodes = c.scene.nodes
        for before, n in zip(source.nodes, nodes, strict=True):
            assert replace(n, box=before.box, font=before.font, align=before.align) == before
            if before.locked or before.role == "background":
                assert n == before
                continue
            b = n.box
            assert b.area and b.x >= 0 and b.y >= 0
            assert b.right <= source.width + 0.0001 and b.bottom <= source.height + 0.0001
            if n.role in {"visual", "brand", "decor"} and before.box.area:
                assert b.w / b.h == pytest.approx(before.box.w / before.box.h)
            elif n.text:
                assert n.font > 0
        for n, m in combinations(nodes, 2):
            if "background" in (n.role, m.role):
                continue
            a, b = n.box, m.box
            assert a.right <= b.x or a.bottom <= b.y or b.bottom <= a.y or b.right <= a.x


def test_layout_diversity_is_geometric_not_color_or_jitter():
    source = article()
    result = propose(source)
    verify(source, result)
    assert len(result) >= 4
    assert propose(source, limit=3) == result[:3]
    signatures = set()
    for c in result[:4]:
        title, sub, body, *_ = c.scene.nodes
        assert title.font > sub.font > body.font
        signatures.add(tuple(a.box.right <= b.box.x for a, b in combinations(c.scene.nodes, 2)))
    assert len(signatures) >= 3
    assert any(c.name.startswith("columns") for c in result)
    assert any(c.name.startswith("stack") for c in result)
    assert propose(source) == result


def test_measured_content_and_aspect_drive_reflow():
    source = article()
    wide = propose(source)[0].scene.nodes
    tall = replace(source, width=720, height=1280)
    portrait = propose(tall)
    verify(tall, portrait)
    narrow = portrait[0].scene.nodes
    # The preferred wide cut can run before the title or between copy and
    # artwork depending on which CJK font is installed on the host.
    assert any(n.box.right <= wide[3].box.x for n in wide[:3])
    assert all(n.box.bottom <= narrow[3].box.y for n in narrow[:3])
    changed = replace(
        source,
        nodes=(
            replace(source.nodes[0], text="A sentence with many long identifiers and qualifiers"),
            *source.nodes[1:],
        ),
    )
    assert propose(changed)[0].scene.nodes[0].box != wide[0].box


def test_explicit_semantic_groups_keep_internal_seams():
    nodes = tuple(
        Node(str(i), role, EMPTY, text=t, group=g)
        for i, (role, t, g) in enumerate(
            [
                ("metric", "12%", "a"),
                ("label", "上期", "a"),
                ("metric", "27%", "b"),
                ("label", "本期", "b"),
            ]
        )
    )
    scene = Scene(1080, 720, nodes)
    alternatives = propose(scene)
    verify(scene, alternatives)
    for c in alternatives:
        assert c.name.split("-")[1] == "2"
        a, b, d, e = c.scene.nodes
        assert max(a.box.right, b.box.right) <= min(d.box.x, e.box.x) or max(
            a.box.bottom, b.box.bottom
        ) <= min(d.box.y, e.box.y)
        assert a.font == d.font > b.font == e.font


def test_locked_foreground_decoration_and_background_are_distinct():
    lock = Node("L", "brand", Box(2, 0, 300, 100), locked=True)
    bg = Node("BG", "background", Box(0, 0, 1280, 720), locked=True)
    decoration = Node("D", "decor", Box(600, 360, 29, 19))
    nodes = (lock, bg, *article().nodes, decoration)
    scene = Scene(1280, 720, nodes)
    variants = propose(scene)
    verify(scene, variants)
    assert any(c.scene.nodes[-1].box != decoration.box for c in variants)
    assert propose(replace(scene, nodes=(replace(lock, box=bg.box), *nodes[1:]))) == []
    assert propose(replace(scene, nodes=(bg, lock))) == []


def test_without_coordinates_and_steps_order():
    scene = Scene(
        920,
        700,
        tuple(Node(str(i), "step", EMPTY, text=t) for i, t in enumerate(("取样", "分析", "复查"))),
    )
    variants = propose(scene)
    verify(scene, variants)
    for c in variants:
        for a, b in combinations(c.scene.nodes, 2):
            assert a.box.right <= b.box.x or a.box.bottom <= b.box.y
    assert not propose(scene, limit=0)
    assert not propose(replace(scene, nodes=(scene.nodes[0],) * 2))


def test_no_duplicate_nudge_and_no_room():
    single = Scene(960, 540, (Node("only", "title", EMPTY, text="One title"),))
    assert len(propose(single)) == 1
    assert propose(replace(single, nodes=(replace(single.nodes[0], text="LongWord" * 300),))) == []
    assert (
        propose(Scene(400, 400, tuple(Node(str(i), "step", EMPTY, text="x") for i in range(65))))
        == []
    )
