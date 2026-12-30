"""Pixel-level counterexamples. No client strings or fixed business layouts."""

import json
from pathlib import Path

import pytest

from miyu.quality_surface import optimize_surface


def assess(tmp_path, inner, observe=True):
    html = (
        '<!doctype html><body style="margin:0"><main style="position:relative;width:640px;height:360px;background:white">'
        + inner
        + "</main>"
    )
    run = optimize_surface(html, tmp_path / "p", size=(640, 360), observe=observe, budget=5)
    return json.loads(Path(run["report"]).read_text())


@pytest.mark.parametrize("role", ["title", "brand", "visual"])
def test_nested_white_on_white_is_never_approved(tmp_path, role):
    r = assess(
        tmp_path,
        f'<div data-role="{role}" style="position:absolute;left:80px;top:80px;font-size:40px"><span style="color:white">Missing</span></div>',
    )
    assert r["status"] == "needs_review"


def test_one_lost_phrase_is_not_rescued_by_visible_sibling(tmp_path):
    r = assess(
        tmp_path,
        '<h1 style="position:absolute;left:48px;top:50px;color:#111">Index <i style="color:#fff">required</i></h1>',
    )
    assert r["candidates"][0]["hard"]["contrast"]


def test_local_colour_does_not_repaint_parent(tmp_path):
    r = assess(
        tmp_path,
        '<h1 style="position:absolute;left:48px;top:50px;color:#111">Index '
        '<i style="color:#fff">required</i></h1>',
        False,
    )
    assert r["status"] == "verified"
    fix = next(c for c in r["candidates"] if c["name"] == r["selected"])
    assert list(fix["moves"]["n0"]["runColors"]) == ["1"]


def test_inline_lock_protects_parent(tmp_path):
    r = assess(
        tmp_path,
        '<h1 style="position:absolute;left:-30px;top:50px;"><span data-lock>Title</span></h1>',
        False,
    )
    assert r["status"] == "needs_review" and r["selected"] == "authored"


def test_nested_legible_accent(tmp_path):
    r = assess(
        tmp_path,
        '<h1 style="position:absolute;left:48px;top:50px;color:#111">Index <i style="color:#332299">required</i></h1>',
    )
    assert r["status"] == "verified"
    assert r["candidates"][0]["metrics"]["contrast_unknown"] == 0


@pytest.mark.parametrize("edge", ["top", "bottom"])
def test_rule_crossing_copy_moves_with_its_owner(tmp_path, edge):
    y = 117 if edge == "top" else 60
    result = assess(
        tmp_path,
        '<div data-role="body" style="position:absolute;left:80px;'
        'top:100px;font:32px Arial">Uninterrupted</div>'
        f'<div data-role="meta" style="position:absolute;left:80px;top:{y}px;'
        f"box-sizing:border-box;width:230px;height:58px;border-{edge}:2px solid;"
        f'padding-{edge}:30px;font:16px Arial">Adjacent text</div>',
        False,
    )
    assert result["candidates"][0]["hard"]["occlusion"]
    assert result["status"] == "verified"
    assert result["selected"] != "authored"


def test_preserved_spaces_have_no_paint_of_their_own(tmp_path):
    r = assess(
        tmp_path,
        '<p style="position:absolute;left:20px;top:20px;'
        'white-space:pre-wrap;font:25px Arial;width:170px">One long line with several words</p>',
    )
    assert r["status"] == "verified"


def test_avoid_reflow_into_illustration(tmp_path):
    r = assess(
        tmp_path,
        '<div data-role="background" style="position:absolute;inset:0;background:linear-gradient(#fff 80%,#000 80%)"></div><h1 style="position:absolute;left:54px;top:293px;margin:0;font-size:40px;color:white">A <i>safe</i> title</h1>',
        False,
    )
    assert r["status"] == "verified"
    assert all(
        c["name"] not in {a["name"] for a in r["alternatives"]}
        for c in r["candidates"]
        if c["hard"]["contrast"]
    )
    assert any(c["hard"]["contrast"] for c in r["candidates"])
