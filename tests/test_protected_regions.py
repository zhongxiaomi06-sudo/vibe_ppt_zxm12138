"""Exercise region protection through public compilation and native PowerPoint objects."""

from hashlib import sha256

import pytest
from pptx import Presentation
from pptx.util import Pt

from miyu import recompose


def _rule(y=532, *, bent=False):
    points = [[0, 1], [900, 1]]
    if bent:
        points.insert(1, [420, 0])
    return {
        "kind": "vector",
        "box": [30, y, 900, 2],
        "paths": [points],
        "color": "486173",
        "stroke": 2,
    }


def _arrows():
    def arrow(x, left):
        paths = [[[0, 13], [80, 13]], [[64, 0], [80, 13], [64, 26]]]
        return {
            "kind": "vector",
            "box": [x, 201, 80, 26],
            "paths": [[[80 - u if left else u, v] for u, v in path] for path in paths],
            "color": "117269",
            "stroke": 3,
        }

    return [arrow(596, False), arrow(284, True)]  # deliberately not in left-to-right order


def _cards():
    layers = [
        {
            "kind": "text",
            "box": [44, 38, 840, 68],
            "role": "headline",
            "size": 34,
            "text": "馆际借阅如何分发图书",
        }
    ]
    for x, dest, task in [
        (44, "西区馆", "取件签收"),
        (370, "中心馆", "分拣装箱"),
        (696, "东区馆", "扫码入库"),
    ]:
        layers += [
            {"kind": "rect", "box": [x, 132, 220, 162], "color": "142031"},
            {
                "kind": "text",
                "box": [x + 16, 144, 188, 48],
                "size": 21,
                "text": dest,
                "color": "FFFFFF",
            },
            {
                "kind": "text",
                "box": [x + 16, 203, 188, 64],
                "size": 12,
                "text": task,
                "color": "223449",
            },
        ]
    return layers


def _render(tmp_path, layers, *, adaptive):
    src = tmp_path / "library.pptx"
    if not src.exists():
        doc = Presentation()
        doc.slide_width, doc.slide_height = Pt(960), Pt(540)
        doc.slides.add_slide(doc.slide_layouts[6])
        doc.save(src)
    plan = {
        "source_sha256": sha256(src.read_bytes()).hexdigest(),
        "scenes": [{"page": 1, "purpose": "图书分发", "layers": layers}],
    }
    dest = tmp_path / f"library-{adaptive}.pptx"
    report = recompose(src, dest, plan, adaptive=adaptive)
    return Presentation(dest).slides[0], report["composition"]


def _box(shape):
    return tuple(v.pt for v in (shape.left, shape.top, shape.width, shape.height))


def _vectors(slide):
    """Read native path segments in paint order, including the start point of each subpath."""
    result = []
    for shape in slide.shapes:
        paths = shape._element.xpath(".//a:custGeom/a:pathLst/a:path")
        if paths:
            coords = [
                [[int(pt.get("x")) / 1000, int(pt.get("y")) / 1000] for pt in path.xpath(".//a:pt")]
                for path in paths
            ]
            result.append((_box(shape), coords, shape.line.width.pt, str(shape.line.color.rgb)))
    return result


def _assert_vectors(slide, vectors):
    assert _vectors(slide) == [
        (tuple(v["box"]), v["paths"], v["stroke"], v["color"]) for v in vectors
    ]


def _texts(slide):
    labels = [s for s in slide.shapes if s.has_text_frame and s.text]
    lookup = {s.text.replace("\n", ""): s for s in labels}
    assert len(lookup) == len(labels)
    return lookup


def _font(shape):
    return shape.text_frame.paragraphs[0].runs[0].font


def _luminance(rgb):
    channels = [c / 255 for c in rgb]
    r, g, b = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_exact_mode_preserves_unreadable_copy_and_every_original_box(tmp_path):
    vectors = [_rule(), *_arrows()]
    layers = _cards() + vectors
    slide, decisions = _render(tmp_path, layers, adaptive=False)
    assert not decisions
    assert [_box(s) for s in slide.shapes] == [tuple(layer["box"]) for layer in layers]
    _assert_vectors(slide, vectors)
    font = _font(_texts(slide)["分拣装箱"])
    assert font.size.pt == 12
    assert str(font.color.rgb) == "223449"


def test_footer_rule_does_not_block_recomposition(tmp_path):
    line = _rule()
    layers = [line, *_cards()]
    slide, decisions = _render(tmp_path, layers, adaptive=True)
    _assert_vectors(slide, [line])
    labels = _texts(slide)
    original = {t["text"]: tuple(t["box"]) for t in layers if t["kind"] == "text"}
    assert labels.keys() == original.keys()
    assert decisions[1]["candidates"] > 1
    assert any(_box(labels[t]) != box for t, box in original.items() if t.endswith("馆"))
    assert all(s.top.pt + s.height.pt <= 532 for s in labels.values())


def _assert_local_reading_order(slide, layers):
    labels = _texts(slide)
    assert set(labels) == {t["text"] for t in layers if t["kind"] == "text"}
    repaired = []
    for rect, task in zip(slide.shapes, layers, strict=True):
        if task["kind"] != "rect":
            continue
        assert _box(rect) == tuple(task["box"])
        x, y, w, h = _box(rect)
        previous_bottom = y
        for source in layers:
            if source["kind"] != "text" or not x < source["box"][0] < x + w:
                continue
            label = labels[source["text"]]
            a, b, c, d = _box(label)
            assert x <= a and a + c <= x + w and previous_bottom <= b and b + d <= y + h
            previous_bottom = b + d
            if source["size"] == 12:
                font = _font(label)
                ratio = (_luminance(font.color.rgb) + 0.05) / (
                    _luminance(rect.fill.fore_color.rgb) + 0.05
                )
                repaired.append(font.size.pt > 12 and ratio >= 4.5)
    return repaired


def test_arrow_order_and_directions_survive_local_typography_repairs(tmp_path):
    vectors = _arrows()
    layers = _cards() + vectors
    slide, _ = _render(tmp_path, layers, adaptive=True)
    _assert_vectors(slide, vectors)
    repaired = _assert_local_reading_order(slide, layers)
    assert any(repaired)


@pytest.mark.parametrize("line", [_rule(327), _rule(bent=True)], ids=["interior", "bent-edge"])
def test_only_straight_marginal_separators_allow_free_reflow(tmp_path, line):
    layers = _cards() + [line]
    slide, _ = _render(tmp_path, layers, adaptive=True)
    _assert_vectors(slide, [line])
    _assert_local_reading_order(slide, layers)


@pytest.mark.parametrize("vectors", [[_rule()], _arrows()], ids=["margin", "process"])
def test_table_keeps_native_cells_and_geometry_with_vectors(tmp_path, vectors):
    table = {
        "kind": "table",
        "box": [44, 342, 870, 144],
        "widths": [2, 1, 1],
        "rows": [["去向", "册数", "箱号"], ["西区馆", "40", "001"], ["东区馆", "30", "002"]],
    }
    layers = [*_cards(), *vectors, table]
    exact, _ = _render(tmp_path, layers, adaptive=False)
    adaptive, _ = _render(tmp_path, layers, adaptive=True)
    _assert_vectors(adaptive, vectors)
    (before,) = [s for s in exact.shapes if s.has_table]
    (after,) = [s for s in adaptive.shapes if s.has_table]
    assert _box(after) == _box(before) == tuple(table["box"])
    assert [[c.text for c in r.cells] for r in after.table.rows] == table["rows"]
    assert [c.width for c in after.table.columns] == [c.width for c in before.table.columns]
    assert [r.height for r in after.table.rows] == [r.height for r in before.table.rows]


def test_closed_freeform_is_not_reinterpreted_as_a_separator(tmp_path):
    # A filled map under the catalogue. Its meaning cannot be inferred from the bounding box.
    silhouette = {
        "kind": "vector",
        "box": [66, 329, 828, 163],
        "paths": [[[0, 0], [200, 43], [521, 14], [828, 102], [390, 163], [110, 142]]],
        "color": "71BEC1",
    }
    layers = [*_cards(), silhouette]
    exact, _ = _render(tmp_path, layers, adaptive=False)
    adaptive, _ = _render(tmp_path, layers, adaptive=True)
    assert [s._element.xml for s in adaptive.shapes] == [s._element.xml for s in exact.shapes]
