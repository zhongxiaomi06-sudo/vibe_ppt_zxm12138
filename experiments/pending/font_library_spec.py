"""Revision 5 has its own catalog. Older casts remain reproducible."""

from io import BytesIO

import pytest
from fontTools.ttLib import TTFont

from miyu import type_material as tm


def options(context="neutral", cohesive=False, **args):
    concept = dict(
        title="The world at night", face="sans", focus="art", idea="a pair of moths",
        eyebrow="FIELD NOTES", lead="Our guide to late summer evenings", note="Series 42"
    )
    concept.update(args)
    return list(tm.library_profiles(concept, cohesive=cohesive, material="flat", context=context))


def test_asset_inventory_and_pinned_licenses():
    archived = tm.inventory()
    current = tm.inventory(expanded=True)
    assert len(archived) == 12
    assert current.items() >= archived.items()
    assert len(current) >= 24
    for key in current.keys() - archived.keys():
        data, license = tm.font_data(key, "云月")
        assert data[:4] == b"wOF2"
        assert "OPEN FONT LICENSE" in license.upper() and current[key]["spdx"] == "OFL-1.1"
        assert current[key]["source"].startswith("https://")
        with TTFont(BytesIO(data)) as font:
            if current[key]["subset"] == "full":
                assert ord("月") in font.getBestCmap()
                assert ord("海") not in font.getBestCmap()
            else:
                assert ord("N") in font.getBestCmap()
    with pytest.raises(ValueError, match="unknown face"):
        tm.font_data("../../notes", "")


def test_context_respects_author_and_varies_roles():
    contexts = ("institutional", "identity", "expressive", "neutral", "editorial")
    first = [options(context)[0] for context in contexts]
    assert all(p["face_match"] for p in first)
    assert len({p["latin"] for p in first}) >= 3
    assert len({p["detail"] for p in first}) >= 3
    assert all(p["latin"] != p["body"] for p in first)
    for style in ("mono", "humanist", "serif", "sans", "heavy"):
        for context in contexts:
            row = options(context, face=style)
            assert 1 <= len(row) <= 6 and row[0]["face_match"]
            assert row[0]["context"] == context
            if style == "mono":
                assert "mono" in row[0]["latin"]
    rigid = options("expressive", cohesive=True)
    assert all(p["body"] == p["detail"] and p["policy"] == "cohesive" for p in rigid)
    assert [p["latin"] for p in rigid] == [p["latin"] for p in options("identity", True)]


def test_missing_characters_and_text_coverage_for_every_role():
    opt = options(title="归来 Home", lead="故乡，月亮。", note="第七届", eyebrow="春天")[0]
    assert not opt["missing"]
    assert not opt["missing_copy"]
    assert "noto-sans-sc" in opt["files"]
    text = tm.font_styles([opt])
    assert "my-noto-sans-sc" in text
    assert text.count("@font-face{") == len(opt["files"])
    assert "url(https:" not in text
    assert "☃" in options(lead="☃")[0]["missing_copy"]
    assert "☃" in options(title="Title ☃")[0]["missing"]
    empty = options(lead="", eyebrow="", note="")[0]
    assert set(empty["files"]) == {empty["latin"]}
