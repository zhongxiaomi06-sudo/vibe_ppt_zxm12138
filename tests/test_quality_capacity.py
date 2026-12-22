"""The layout budget counts movable content. Every layer still needs a safe proof."""

import json

import pytest

from miyu.quality_surface import optimize_surface

FIXED_SVG = (
    '<svg width="100" height="48" style="position:absolute;left:24px;top:300px">'
    '<text x="10" y="25" fill="white">locked</text></svg>'
)


def _page(count, fixed):
    labels = "".join(
        f'<p style="position:absolute;left:{24 + i % 8 * 90}px;top:{24 + i // 8 * 50}px;'
        f'margin:0;font:20px sans-serif">L{i}</p>'
        for i in range(count)
    )
    return (
        '<!doctype html><body style="margin:0">'
        '<main style="position:relative;width:800px;height:400px;background:white">'
        f"{labels}{fixed}</main></body>"
    )


@pytest.mark.parametrize(
    "fixed",
    [
        FIXED_SVG,
        '<p data-lock style="position:absolute;top:300px;left:24px;color:white">locked</p>',
    ],
)
def test_fixed_content_is_still_measured_at_the_layout_limit(tmp_path, fixed):
    source = _page(32, fixed)
    out = tmp_path / "proof"
    result = optimize_surface(source, out, size=(800, 400), observe=True)
    assert (out / "source.html").read_text() == source
    assert result["status"] == "needs_review"
    issues = json.loads((out / "report.json").read_bytes())["candidates"][0]["issues"]
    assert any("n32" in i["ids"] and i["kind"] in ("missing", "contrast") for i in issues)


@pytest.mark.parametrize(
    "count, fixed, error",
    [
        (33, "", RuntimeError),
        (1, "<p data-lock>Fixed</p>" * 64, RuntimeError),
        (32, '<svg><use href="https://invalid.example/file.svg"/></svg>', ValueError),
    ],
)
def test_layer_and_resource_guards_still_apply(tmp_path, count, fixed, error):
    out = tmp_path / "rejected"
    with pytest.raises(error):
        optimize_surface(_page(count, fixed), out, size=(800, 400), observe=True)
    assert not out.exists()
