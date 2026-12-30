"""Paired, content-independent counterexamples for the quality judge."""

import json
from dataclasses import replace

import pytest
from PIL import Image

from miyu.quality_eval import evaluate
from miyu.quality_types import Box, Node, Scene


def label(uid, x, y, w=160, h=30, **opts):
    b = Box(x, y, w, h)
    return Node(uid, opts.pop("role", "body"), b, text="private", ink=(b,), font=h, **opts)


def test_ink_not_sizing_boxes_and_hard_priority():
    title = label("a", 60, 60, 250, 48, role="title")
    other = replace(label("b", 60, 145), box=Box(5, 10, 320, 180))
    scene = Scene(640, 360, (title, other))
    report = evaluate(scene)
    assert sum(report["hard"].values()) == 0
    assert "private" not in json.dumps(report)
    bad = evaluate(
        Scene(
            640,
            360,
            (
                title,
                label("b", 40, 80),
                label("c", -8, 190, overflow=7),
                Node("none", "brand", Box(0, 0, 0, 0), locked=True),
            ),
        )
    )
    assert [bad["hard"][k] for k in ("collision", "outside", "overflow", "missing")] == [1] * 4
    assert 0 <= bad["score"] <= 100 and report == evaluate(scene)


def test_alignment_rhythm_and_hierarchy_are_separate_from_errors():
    h = label("h", 180, 40, 240, 50, role="title")
    rows = [label(str(i), 180, 120 + i * 54, 240, 24) for i in range(4)]
    good = evaluate(Scene(640, 360, (h, *rows)))
    assert good["score"] > evaluate(Scene(640, 360, (replace(h, font=24), *rows)))["score"]
    displaced = [
        label(str(i), 160 + 29 * i, y, 240, 24) for i, y in enumerate((120, 156, 190, 296))
    ]
    off = evaluate(Scene(640, 360, (h, *displaced)))
    assert not sum(off["hard"].values())
    assert good["score"] > off["score"]
    assert any(
        q["kind"] == "rhythm"
        for q in evaluate(
            Scene(
                640, 360, (h, *[label(str(i), 180, y) for i, y in enumerate((120, 156, 190, 296))])
            )
        )["issues"]
    )


def test_nearby_evidence_and_optical_weight():
    def grouped(tags):
        return evaluate(
            Scene(
                640,
                360,
                tuple(
                    label(str(i), 220, y, 200, 22, group=g)
                    for i, (g, y) in enumerate(zip(tags, (72, 106, 228, 262), strict=True))
                ),
            )
        )

    assert grouped("aabb")["score"] > grouped("abab")["score"]
    balanced = evaluate(Scene(640, 360, (label("x", 240, 160),)))
    offset = evaluate(Scene(640, 360, (label("x", 3, 3),)))
    assert balanced["score"] > offset["score"]
    assert {"edge", "balance"} <= {q["kind"] for q in offset["issues"]}


def test_unchanged_backdrop_does_not_penalize_a_transparent_frame():
    text = label("t", 40, 33, 120, 24, color="#000000")
    decal = Node("d", "decor", Box(66, 33, 40, 24))
    scene = Scene(200, 90, (text, decal))
    blank = Image.new("RGB", (200, 90), "white")
    pixels = blank.copy()
    for i in range(40, 160, 8):
        pixels.paste("black", (i, 35, i + 4, 55))
    good = evaluate(scene, pixels, backdrop=blank)
    assert not sum(good["hard"].values())
    for frame in (pixels, blank):
        frame.paste("#FF4499", (66, 33, 106, 57))
    covered = evaluate(scene, pixels, backdrop=blank)
    assert covered["hard"]["occlusion"] == 1
    assert next(q for q in covered["issues"] if q["kind"] == "occlusion")["ids"] == ["t", "d"]


def test_contrast_repair_and_missing_ink():
    text = label("t", 40, 33, 120, 24, color="#DDDDDD")
    scene = Scene(200, 90, (text,))
    blank = Image.new("RGB", (400, 180), "white")
    near = blank.copy()
    near.paste("#ddd", (80, 68, 320, 98))
    low = evaluate(scene, near, backdrop=blank)
    assert low["hard"]["contrast"] == 1
    assert next(q for q in low["issues"] if q["kind"] == "contrast")["suggested_color"].startswith(
        "#"
    )
    # No local underlay means no color claims.
    assert not evaluate(scene, near)["hard"]["contrast"]
    missing = evaluate(Scene(200, 90, (replace(text, color="#000000"),)), blank, backdrop=blank)
    assert missing["hard"]["missing"] == 1
    with pytest.raises(ValueError):
        evaluate(scene, near, backdrop=Image.new("RGB", (100, 50)))


def test_unknown_art_and_locked_text_do_not_trigger_blanket_collision():
    scene = Scene(
        640,
        360,
        (
            Node("v", "visual", Box(0, 0, 640, 360), locked=True),
            Node("t", "title", Box(70, 70, 200, 90), text="x", locked=True),
        ),
    )
    assert sum(evaluate(scene)["hard"].values()) == 0


def test_ppt_render_tie_keeps_authored_unless_improvement_is_clear():
    from miyu.quality_pixels import pixel_weight
    from miyu.visual_selection import _Proof, _select

    def proof(x, *, size=20, noise=False, chars=88):
        # Identical synthetic marks translated on a 16:9 proof.
        bitmap = Image.new("RGB", (320, 180), "white")
        for y in range(24, 154, 16):
            bitmap.paste("black", (x, y, x + 120, y + 5))
        if noise:
            for x0 in range(0, 315, 12):
                bitmap.paste("black", (x0, 0, x0 + 5, 180))
        center, detail = pixel_weight(bitmap)
        row = {
            "page": 1,
            "occupancy": "a" * 144,
            "quiet_ratio": 0.6,
            "median_pt": size,
            "pixel_sha256": str((x, noise)),
            "missing_chars": 0,
            "outside_glyphs": 0,
            "flat_glyphs": 0,
            "collision_pairs": 0,
            "visual_center": center,
            "detail_density": detail,
            "text_chars": chars,
            "charts": 0,
            "pictures": 0,
        }
        design = {
            "body_chars": chars,
            "low_contrast_shape_ids": [],
            "small_body_chars": 0,
            "signals": [],
            "min_contrast": 5.0,
        }
        return _Proof(
            None, {}, {"errors": [], "pages": [row], "design": {"pages": [design], "runs": []}}
        )

    def choose(left, right):
        selected, report = _select({"authored": left, "adaptive": right}, [1])
        return selected[1], report[0]["reason"]

    assert choose(proof(6), proof(100)) == ("adaptive", "pixel_balance")
    assert choose(proof(6), proof(12)) == ("authored", "authored_tie")
    assert choose(proof(6), proof(100, size=18)) == ("authored", "authored_tie")
    assert choose(proof(100), proof(100)) == ("authored", "authored_tie")
    assert choose(proof(6, chars=7), proof(100, chars=7)) == ("authored", "authored_tie")
    assert choose(proof(100, noise=True), proof(100)) == ("adaptive", "pixel_density")
    assert choose(proof(6), proof(100, noise=True)) == ("authored", "authored_tie")
