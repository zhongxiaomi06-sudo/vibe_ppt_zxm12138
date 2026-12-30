"""Ink vs. line boxes at display sizes in an offline browser."""

import json
from pathlib import Path

import pytest

from miyu.quality_surface import optimize_surface


@pytest.mark.parametrize("headline", ["雨后", "<span>雪</span><span>松</span>", "NEW"])
def test_open_display_type_no_false_clipping(tmp_path, headline):
    source = f"""<!doctype html><body style="margin:0"><main style="width:640px;height:360px;position:relative;overflow:hidden;background:white">
    <h1 style="margin:0;position:absolute;left:40px;top:80px;white-space:nowrap;font:bold 114px/1 sans-serif">{headline}</h1>
    <p style="margin:0;position:absolute;left:42px;top:213px;font:20px/1.4 sans-serif">An independent caption</p>
    </main>"""
    output = optimize_surface(source, tmp_path / "p", size=(640, 360), observe=True)
    hard = json.loads(Path(output["report"]).read_text())["candidates"][0]["hard"]
    assert hard["overflow"] == hard["collision"] == hard["outside"] == 0


@pytest.mark.parametrize("style", ["overflow:hidden;height:24px", "overflow:clip;width:56px"])
def test_display_clipping_keeps_its_gate(tmp_path, style):
    source = f"""<!doctype html><body style="margin:0"><main style="width:640px;height:360px;position:relative;overflow:hidden;background:white">
    <h1 style="margin:0;position:absolute;left:40px;top:80px;white-space:nowrap;font:bold 114px/1 sans-serif;{style}">OPEN</h1>
    </main>"""
    output = optimize_surface(source, tmp_path / "p", size=(640, 360), observe=True)
    hard = json.loads(Path(output["report"]).read_text())["candidates"][0]["hard"]
    assert hard["overflow"] > 0
