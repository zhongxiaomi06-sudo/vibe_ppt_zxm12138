import json
import re

import pytest
from lxml import html

from miyu.precompose import _solve, plan_compositions, render_composition
from miyu.type_material import font_data, inventory, profiles


def three(title):
    return [
        {
            "idea": idea,
            "title": title,
            "paper": "#f8ffff",
            "ink": "#132630",
            "accent": "#7f2610",
            "eyebrow": "FIELD NOTES",
            "lead": "Letters from the archive",
            "note": "Edition two",
        }
        for idea in ("wild flowers", "woodblock print", "railway timetable")
    ]


def test_type_licenses_and_closed_catalog():
    assert len(inventory()) == 12
    for name, item in inventory().items():
        binary, license_text = font_data(name, "远行")
        assert binary[:4] == b"wOF2"
        assert "OPEN FONT LICENSE" in license_text.upper()
        assert item["spdx"] == "OFL-1.1"
    with pytest.raises(ValueError):
        font_data("../config", "")


@pytest.mark.parametrize("text", ["Across the Quiet Sea", "远山与海洋", "向光而行 Into Light"])
def test_roles_and_sealed_type(text):
    rows = three(text)
    plans = plan_compositions(rows, size=(1000, 1200))
    assert len({p["type"]["display"] for p in plans}) >= 2
    for p in plans:
        assert p["layout_revision"] == 3 and p["type"]["loaded"]
        assert p["type"]["display"] != p["type"]["body"]
        doc = render_composition(p, '<svg><circle cx="30" cy="25" r="20"/></svg>')
        assert "data:font/woff2;base64," in doc
        assert not re.search(r"url\(https?", doc)
        assert html.fromstring(doc).xpath('string(//div[@data-role="title"])') == text
        assert json.loads(json.dumps(p)) == p
        if text.startswith("远"):
            assert p["type"]["display"].startswith("zcool")


def test_revision_two_is_unmodified():
    old = _solve(three("Archive"), size=(900, 900), terms=[], revision=2)
    assert all("type" not in p for p in old)
    assert "@font-face" not in render_composition(
        old[0], '<svg><rect width="20" height="20"/></svg>'
    )


def test_unusual_language_and_null():
    assert profiles({**three("Salam")[0], "face": "sans", "focus": "type"})
    with pytest.raises(ValueError):
        plan_compositions(three(""), size=(920, 820))


def test_constraint_respects_system_without_flattening_layout():
    from miyu.type_material import system_brief

    assert system_brief("Follow the existing visual identity.")
    assert system_brief("封面与展签需遵循已批准的品牌规范。")
    assert not system_brief("无需贴近已有视觉风格。")
    assert not system_brief("Do not match the old design system.")
    assert not system_brief("Use a bold theme for three new directions.")
    for brief in ("沿用现有视觉系统。", "Match the library brand guidelines."):
        plans = plan_compositions(three("Read to discover"), size=(900, 900), brief=brief)
        assert len({p["direction"] for p in plans}) == 3
        for plan in plans:
            t = plan["type"]
            assert t["policy"] == "cohesive" and t["material"] == "flat"
            assert t["detail"] == t["body"] and not t["accent_face"]
            assert t["display"] in ("space-grotesk", "barlow-condensed")
    with pytest.raises(ValueError, match="policy"):
        plan_compositions(three("Events"), size=(900, 900), typography="other")
