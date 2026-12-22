"""Untrusted model artwork must remain static when embedded in a shared HTML page."""

from xml.etree import ElementTree as ET

import pytest

from miyu.composition_svg import art_signature, clean_svg

ART = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
              width="234" height="75" viewBox="-1 2 100 50" preserveAspectRatio="none">
<defs>
  <linearGradient id="ink"><stop offset="0" stop-color="red"/></linearGradient>
  <path id="curve" d="M0 0 L40 30"/>
  <filter id="soft"><feGaussianBlur stdDeviation="1"/></filter>
</defs>
<use xlink:href="#curve" style="stroke: url('#ink'); fill:none;" filter="url(#soft)"/>
<text x="3" y="15" style="font-family:'Noto Sans', sans-serif">A &amp; <tspan>B</tspan></text>
</svg>"""


def clean(source):
    return clean_svg(source, width=120, height=60)


def test_fenced_xml_and_fragment_geometry():
    out = clean("\x60\x60\x60svg\n<?xml version='1.0'?>\n" + ART + "\n\x60\x60\x60")
    svg = ET.fromstring(out)
    assert svg.get("viewBox") == "-1 2 100 50"
    assert svg.get("width") == svg.get("height") == "100%"
    assert svg.get("preserveAspectRatio") == "xMidYMid meet"
    assert "display:block" in svg.get("style")
    assert "A &amp; " in out and "<tspan>B</tspan>" in out
    assert (
        ET.fromstring(clean('<g><circle r="4"/></g><path d="M0 0"/>')).get("viewBox")
        == "0 0 120 60"
    )
    sized = clean('<svg width="23px" height="19"><rect width="1" height="1"/></svg>')
    assert ET.fromstring(sized).get("viewBox") == "0 0 23 19"


def test_internal_references_are_scoped_to_the_artwork():
    one = ET.fromstring(clean(ART))
    two = ET.fromstring(clean(ART.replace("red", "blue")))
    ids = {el.get("id") for el in one.iter() if el.get("id")}
    assert len(ids) == 3 and not ids.intersection(el.get("id") for el in two.iter())
    use = one.find("{*}use")
    assert use.get("href") == "#" + one.find(".//{*}path").get("id")
    assert "#" + one.find(".//{*}linearGradient").get("id") in use.get("style")
    assert "#" + one.find(".//{*}filter").get("id") in use.get("filter")


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "text",
        "Here is your SVG <svg><path/></svg>",
        "<svg>",
        "<svg/>",
        "<svg><defs><path/></defs><text>  </text></svg>",
        "<use/>",
        '<svg viewBox="0 0 -1 0"><circle/></svg>',
        '<svg viewBox="0 0 1 NaN"><circle/></svg>',
        '<!DOCTYPE svg [<!ENTITY e "x">]><svg><text>&e;</text></svg>',
        '<?xml-stylesheet href="remote.css"?><rect/>',
        "<script/>",
        "<foreignObject/>",
        "<animate/>",
        "<set/>",
        "<animateTransform/>",
        '<g oNclICK="noop()"><path/></g>',
        '<rect data-lock=""/>',
        '<image href="data:image/png;base64,AA=="/>',
        '<feImage href="#x"/>',
        '<use href="https://example.org/a#x"/>',
        '<use xlink:href="file:///a"/>',
        '<use href="#outside"/>',
        '<path id="x"/><path id="x"/>',
        '<g id="x"><use href="#x"/></g>',
        '<svg xml:base="https://example.org/"><path/></svg>',
        '<html:path xmlns:html="http://www.w3.org/1999/xhtml"/>',
        "<style>body{display:none}</style><path/>",
        "<style>.unused{fill:url(https://example.org)}</style><path/>",
        '<path style="fill:url(//example.org);fill:blue"/>',
        '<path fill="ur&#x6c;(//example.org)"/>',
        '<path stroke="u\\72l(file:foo)"/>',
        '<path fill="URL(https://example.org)"/>',
        '<rect style="fill:var(--outside)"/>',
        '<rect style="position:fixed"/>',
        "<rect style=\"background:image-set('https://example.org')\"/>",
        '<rect style="fill:red;animation:x 1s"/>',
        '<rect style="stroke:expression(1)"/>',
        '<rect style="fill:url(#ink); @import:foo"/>',
        "<text>" + "猫" * 160_000 + "</text>",
        "<g>" * 90 + "<path/>" + "</g>" * 90,
        "<circle/>" * 5900,
    ],
)
def test_invalid_markup_is_rejected(bad):
    with pytest.raises(ValueError):
        clean(bad)


def test_signature_ignores_recoloring_metadata_and_id_spelling_but_keeps_geometry():
    clone = (
        ART.replace("red", "gold")
        .replace('"ink"', '"ink2"')
        .replace("#ink", "#ink2")
        .replace("curve", "edge")
        .replace("<defs>", '<title>study B</title><defs id="extra">')
    )
    assert art_signature(clean(ART)) == art_signature(clean(clone)) == art_signature(ART)
    assert art_signature(ART) != art_signature(ART.replace("L40 30", "L10 10"))
    assert art_signature('<rect x="1" id="ignored" fill="#aaa"/>') == art_signature(
        '<rect style="fill:rgb(255, 0, 0)" x="1"/>'
    )
    assert art_signature('<rect x="1"/>') == art_signature(
        '<defs><linearGradient id="g"><stop stop-color="blue"/></linearGradient></defs>'
        '<rect x="1" fill="url(#g)"/>'
    )


def test_expansion_limit_includes_uses():
    branches = "".join(
        f'<g id="g{i}"><use href="#g{i - 1}"/><use href="#g{i - 1}"/></g>' for i in range(1, 18)
    )
    with pytest.raises(ValueError, match="展开过大"):
        clean(f'<defs><path id="g0"/>{branches}</defs><use href="#g17"/>')


def test_namespaces_and_geometry_precedence():
    svg = ET.fromstring(clean('<svg:svg viewbox="0 1 2 3"><svg:path d="M1 2"/></svg:svg>'))
    assert svg.get("viewBox") == "0 1 2 3" and svg.find("{*}path") is not None
    with pytest.raises(ValueError):
        clean_svg("<rect/>", width=True, height=12)


def test_class_styles_are_local_and_can_never_select_the_host():
    raw = """<svg style="width:400px;height:280px;display:none">
        <style>.a, .b { fill: blue; stroke: gold } .b {stroke: red}</style>
        <rect class="b" style="fill:rgb(0, 0, 0)" width="40" height="60"/>
    </svg>"""
    svg = ET.fromstring(clean(raw))
    assert svg.get("style") == "display:block"
    assert len(svg) == 1 and "class" not in svg[0].attrib
    assert svg[0].get("style") == "fill:rgb(0, 0, 0);stroke:red"
    with pytest.raises(ValueError, match="行内样式"):
        clean(raw.replace(".a, .b", ".a, body"))


def test_compatible_with_quality_surface(tmp_path):
    from miyu.quality_surface import optimize_surface

    source = (
        '<body style="margin:0"><main style="width:300px;height:220px;background:white">'
        '<figure style="width:200px;height:100px;margin:0">' + clean(ART) + "</figure></main>"
    )
    proof = optimize_surface(source, tmp_path / "out", size=(300, 220), observe=True)
    assert proof["selected"] == "authored"
