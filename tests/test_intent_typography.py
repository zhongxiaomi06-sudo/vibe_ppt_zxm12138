import json
from itertools import combinations

import pytest

from miyu.precompose import _distance, _solve, plan_compositions, render_composition


def examples(title="Notes on changing light"):
    return [
        {
            "title": title,
            "lead": "The hours between dawn and noon in an orchard",
            "note": "Series A",
            "idea": idea,
            "paper": "#fffcea",
            "accent": "#810307",
            "ink": "#132500",
            "align": align,
            "bleed": True,
            "face": face,
        }
        for idea, align, face in [
            ("shadow cast by a ladder", "right", "heavy"),
            ("apples under glass", "center", "mono"),
            ("sundial at work", "left", "serif"),
        ]
    ]


def test_intent_and_feasibility_before_drawing():
    size = (900, 1250)
    plans = plan_compositions(examples(), size=size, layout_revision=4)
    assert len({p["direction"] for p in plans}) == 3
    assert min(_distance(a, b, size) for a, b in combinations(plans, 2)) >= 0.19
    assert plans[1]["type"]["display"] == "ibm-plex-mono"
    for p in plans:
        assert p["layout_revision"] == 4
        assert f"text-align:{p['align']};" in p["css"]["title"]
        x, y, w, h = p["boxes"]["art"]
        assert x == 0 or y == 0 or x + w == size[0] or y + h == size[1]
        assert p["type"]["loaded"] and p["type"]["material"] == "flat"
        assert not p["type"]["emphasis"] and not p["type"]["accent_face"]
        audit = p["intent"]
        assert audit["bleed"] and audit["align"] == p["align"]
        assert audit["latin"] == p["type"]["latin"]
        assert not audit["fallback"] and p["title"] not in json.dumps(audit)
        assert 0 < audit["measured"] <= 42
        assert 0 < audit["all_feasible"] <= audit["feasible"] <= p["choices"]
        assert set(audit["body_options"]) == {"dm-sans", "lora"}
        assert "flat" in audit["material_options"]
    assert plans == _solve(examples(), size=size, terms=[], revision=4)


def test_paint_choice_is_independent_of_type_and_geometry():
    def make(material):
        return plan_compositions(examples(), size=(1200, 900), layout_revision=4, material=material)

    flat, fibre = make("flat"), make("fibre")
    for a, b in zip(flat, fibre, strict=True):
        assert a["type"] == {**b["type"], "material": "flat"}
        assert a["boxes"] == b["boxes"] and a["css"] == b["css"]
        svg = '<svg><circle cx="60" cy="120" r="30"/></svg>'
        assert "background-image:" not in render_composition(a, svg)
        assert "background-image:" in render_composition(b, svg)
    with pytest.raises(ValueError, match="material"):
        make("url(//external)")
    with pytest.raises(ValueError, match="material"):
        plan_compositions(examples(), size=(800, 800), material="cotton")


def test_mono_mixed_script_reports_coverage_without_claiming_monospace():
    plans = plan_compositions(
        examples("光与影 Light"), size=(1024, 810), layout_revision=4, typography="cohesive"
    )
    mono = plans[1]
    assert mono["type"]["latin"] == "ibm-plex-mono"
    assert mono["type"]["display"].startswith("zcool")
    assert "mono_nonlatin" in mono["intent"]["fallback"]
    assert mono["intent"]["feasible"] == mono["intent"]["all_feasible"] == 0
    assert all(p["type"]["policy"] == "cohesive" for p in plans)
    assert all(p["intent"]["body_options"] == ["dm-sans"] for p in plans)


def test_unbreakable_title_keeps_copy_and_records_no_joint_mono_fit():
    rows = examples()
    rows[1]["title"] = "illinois" * 6
    plans = plan_compositions(rows, size=(1000, 1000), layout_revision=4)
    mono = plans[1]
    assert mono["title"] == rows[1]["title"]
    assert mono["type"]["latin"] != "ibm-plex-mono"
    assert mono["intent"]["fallback"] == ["face_substitution"]
    assert mono["intent"]["feasible"] == 0
    assert all(p["intent"]["all_feasible"] == 0 for p in plans)
    assert plans[0]["intent"]["feasible"] and plans[2]["intent"]["feasible"]


def test_default_still_uses_archived_solver():
    size = (820, 850)
    base = plan_compositions(examples(), size=size)
    assert all(p["layout_revision"] == 3 and "intent" not in p for p in base)
    assert base == _solve(examples(), size=size, terms=[], revision=3)
    with pytest.raises(ValueError, match="revision"):
        plan_compositions(examples(), size=size, layout_revision=99)
