"""Ordinary chart labels need legibility even when their bounding boxes fit."""

import json
from pathlib import Path

import pytest

from miyu import optimize_surface


@pytest.mark.parametrize(
    "paper,ink,line", [("#102030", "#fff", "#f9df20"), ("#ffffff", "#111", "#604080")]
)
def test_crossing_inside_svg(tmp_path, paper, ink, line):
    source = f'''<!doctype html><body style="margin:0"><main style="width:640px;height:360px">
    <figure data-role="visual" style="margin:0;width:640px;height:360px">
    <svg width="640" height="360" xmlns="http://www.w3.org/2000/svg">
    <rect width="640" height="360" fill="{paper}"/>
    <path d="M0 149L635 198" stroke="{line}" stroke-width="4"/>
    <text x="180" y="180" font-size="28" fill="{ink}">Local annotation</text></svg></figure></main>'''
    result = optimize_surface(source, tmp_path / "a", size=(640, 360), budget=4)
    d = json.loads(Path(result["report"]).read_bytes())
    assert d["candidates"][0]["hard"]["occlusion"] > 0
    assert result["status"] == "verified"
    markup = Path(result["html"]).read_text()
    assert "Local annotation" in markup and 'd="M0 149L635 198"' in markup
    second = optimize_surface(markup, tmp_path / "b", size=(640, 360), observe=True)
    assert second["status"] == "verified"
