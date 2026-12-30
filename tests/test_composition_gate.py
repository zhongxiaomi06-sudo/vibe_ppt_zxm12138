import pytest

from miyu.composition_gate import check_concepts, check_picture, copy_flags


def test_binding_across_designs():
    from miyu.composition_gate import missing_copy, required_copy

    required = required_copy(
        "主题为「纸张」，两辑分别用 Tree Lines 和 A Drop。标注 Proof version。"
    )
    assert required == ["纸张", "Tree Lines", "A Drop", "Proof version"]
    source = "<main><figure><svg><desc>A Drop</desc><text>TREE LINES</text><defs><text>A Drop</text></defs></svg></figure><div>纸张</div><div>proof   version</div></main>"
    assert missing_copy(required, source) == ["A Drop"]
    assert not missing_copy(required, source.replace("TREE LINES", "Tree Lines / A Drop"))
    assert not required_copy("文案自拟，未明确时间，两个系列相互呼应。")


@pytest.mark.parametrize(
    "copy",
    [
        "Look past the headlines and listen to",
        "Class results were grouped by age, gender, and",
        "明天到达中心展区以后可以优先体验以下内容，包括",
        "A practical guide to growing your audience, and then;",
        "Cut spare material into thin strips. " * 2 + "Fold and fasten",
    ],
)
def test_cut_sentences(copy):
    if copy.endswith("fasten"):
        copy = copy[:-6] + "reassemble"
    assert copy_flags({"note": copy})
    with pytest.raises(ValueError, match="slot 1"):
        check_concepts(
            [
                {
                    "idea": "garden",
                    "title": "field notes",
                    "paper": "#FFDDAA",
                    "ink": "#222222",
                    "accent": "#113344",
                    "note": copy,
                }
            ]
        )


def test_allow_complete_and_labels():
    for copy in [
        "SALES AND SERVICE",
        "A tale of two",
        "Where our stories begin",
        "Know where to go.",
        "Read on to learn more",
        "Données et société",
        "功能与审美，两者可以兼得。",
    ]:
        assert not copy_flags({"note": copy})


@pytest.mark.parametrize(("role", "limit"), [("note", 96), ("lead", 230)])
def test_full_latin_field_needs_review_before_art(tmp_path, role, limit):
    from miyu.composition_mcp import Session

    fragment = ("Visit the library for the new exhibition. " * 10)[: limit - 8] + " illustr"
    assert len(fragment) == limit
    assert copy_flags({role: fragment}) == [["review_copy_at_limit", role]]
    assert not copy_flags({role: fragment[:-1] + "."})
    assert not copy_flags({role: "A reader's guide"})
    assert not copy_flags({role: "封" * limit})
    session = Session(tmp_path / "issue", (900, 900))
    item = {"title": "Library", "paper": "#f5fbff", "ink": "#182135", "accent": "#892410"}
    with pytest.raises(ValueError, match="slot 2.*review_copy_at_limit"):
        session.plan(
            [
                dict(item, idea="shelf"),
                dict(item, idea="poster", **{role: fragment}),
                dict(item, idea="stamp"),
            ]
        )
    assert not session.plans.exists()


def test_svg_before_lock():
    source = '<main><figure data-role="visual"><svg width="240" height="180"><text x="25" y="45">HELLO</text><text x="26" y="44">WORLD</text></svg></figure></main>'
    with pytest.raises(ValueError, match="overlapping_labels") as error:
        check_picture(source, [800, 800])
    public = error.value.public
    assert "0, 1" in public and "viewBox" in public
    assert "HELLO" not in public and "WORLD" not in public
    check_picture(source.replace('y="44"', 'y="91"'), [800, 800])
    with pytest.raises(ValueError, match="label_outside_picture"):
        check_picture(source.replace('y="44"', 'y="290"'), [800, 800])


def test_duplicate_small_heading_does_not_fill_picture():
    source = """<main><div data-role="title">A long journey</div>
    <figure data-role="visual" style="width:500px;height:360px">
    <svg width="500" height="360"><rect width="500" height="360" fill="#fff"/>
    <text x="40" y="80" font-size="18">A LONG JOURNEY</text></svg></figure></main>"""
    with pytest.raises(ValueError, match="repeated_title_only"):
        check_picture(source, [800, 800])
    check_picture(
        source.replace("</svg>", '<path d="M20 90 L260 310 L450 140Z"/></svg>'), [800, 800]
    )
    check_picture(source.replace("A LONG JOURNEY", "An introduction"), [800, 800])
