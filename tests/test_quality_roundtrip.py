"""Reopening a delivered static surface must preserve its layout and proof policies."""

import re

import pytest
from PIL import Image

from miyu.quality_surface import optimize_surface

TRANSITIONAL = (
    '<!DOCTYPE html PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" '
    '"http://www.w3.org/TR/html4/loose.dtd">'
)


@pytest.mark.parametrize(
    "doctype,height",
    [
        ("", "100%"),
        ("<!doctype html>", "360px"),
        (TRANSITIONAL, "360px"),
    ],
)
def test_reopening_preserves_document_mode_and_pixels(tmp_path, doctype, height):
    # The percentage height here requires quirks mode. Forcing a standards
    # doctype collapses the black background and makes the white title invisible.
    source = (
        f'{doctype}<body style="margin:0"><main style="height:{height};'
        'position:relative;background:black;color:white">'
        '<h1 style="position:absolute;left:100px;top:100px;margin:0;font-size:60px">'
        "测试</h1></main></body>"
    )
    first, second = tmp_path / "first", tmp_path / "second"
    options = {"size": (640, 360), "observe": True}
    assert optimize_surface(source, first, **options)["status"] == "verified"
    delivered = (first / "index.html").read_text()
    assert optimize_surface(delivered, second, **options)["status"] == "verified"
    assert (first / "source.html").read_text() == source
    assert (second / "source.html").read_text() == delivered
    assert (second / "index.html").read_text() == delivered
    if doctype:
        assert delivered.lower().startswith(doctype.lower())
    else:
        assert "<!doctype" not in delivered.lower()
    with Image.open(first / "index.png") as a, Image.open(second / "index.png") as b:
        assert a.convert("L").getextrema() == (0, 255)
        assert a.tobytes() == b.tobytes()


def test_duplicate_engine_tags_are_collapsed_without_removing_author_policy(tmp_path):
    source = (
        '<!doctype html><meta http-equiv="Content-Security-Policy" content="img-src \'none\'">'
        "<style>h1{color:navy}</style><main><h1>复核</h1></main>"
    )
    first, second = tmp_path / "first", tmp_path / "second"
    optimize_surface(source, first, size=(640, 360), observe=True)
    delivered = (first / "index.html").read_text()
    # Earlier exports accumulated one policy and one unmarked freeze style per pass.
    policy = re.search(r"<meta [^>]*data-miyu-policy[^>]*>", delivered)[0]
    freeze = re.search(r"<style[^>]*>([^<]+animation:none[^<]+)</style>", delivered)[1]
    duplicate = delivered.replace("</head>", f"{policy}<style>{freeze}</style></head>")
    optimize_surface(duplicate, second, size=(640, 360), observe=True)
    final = (second / "index.html").read_text()
    assert final.count("data-miyu-policy") == final.count("animation:none") == 1
    assert "img-src 'none'" in final and "h1{color:navy}" in final
    assert final == delivered
