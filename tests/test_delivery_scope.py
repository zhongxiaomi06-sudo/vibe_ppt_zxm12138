import pytest

from miyu.delivery_scope import (
    ContentRule,
    DeliveryScope,
    copy_blocks,
    evidence,
    resolve_scope,
    visible_blocks,
)


@pytest.mark.parametrize(
    "brief,count",
    [
        ("需要 ３ 组创意方向，每组两个尺寸", 3),
        ("請提供兩個獨立的創意方向", 2),
        ("请给出两套不同的设计方案。", 2),
        ("一个创意，延展为三张图", 1),
        ("Two distinct concepts with three sizes each", 2),
        ("Give us THREE creative directions.", 3),
        ("1 independent idea, 6 exports.", 1),
        ("三个独立方向，每个方向两张样图", 3),
        ("给我三种完全不同的设计方向", 3),
        ("两组互不相同的创意", 2),
        ("两个独立的方向", 2),
        ("Three completely different visual concepts", 3),
        ("one concept across 3 formats", 1),
        ("三个相互独立的方案", 3),
        ("需要两套不同的视觉概念", 2),
    ],
)
def test_explicit_independent_count(brief, count):
    assert resolve_scope(None, brief) == DeliveryScope(ideas=count)


@pytest.mark.parametrize(
    "brief",
    [
        "",
        "同一创意的三个尺寸",
        "做三篇图文，两张主视觉和三个版式。",
        "三种颜色、四个不同的尺寸",
        "做一套系列提案，两款封面各有区别",
        "不要三个独立创意",
        "两至三个不同的设计方向",
        "二或三个创意方向",
        "Two or three distinct concepts",
        "Adapt one approved visual to 3 sizes.",
        "Three posts, two layouts and four distinct formats",
        "up to three concepts",
        "Use the same concept in three crops",
        "The story of someone creative",
        "不要 3 个创意",
        "两三个创意方向",
        "视觉延伸 2 到 3 个创意",
        "NOT three different concepts",
        "2-3 concepts",
        "2 or 3 ideas",
        "Use a ratio of 1:2. Produce three different sizes of one approved poster.",
        "Use two different design sizes",
        "三张创意海报",
        "同一组创意的三个版式",
        "roughly 3 concepts",
        "2.5 independent ideas",
        "两个或三个创意方向",
        "请从第三个创意中保留标题",
        "select one of three concepts",
        "one approved creative in three formats",
        "两到三组独立方向",
        "From 2 to 3 independent concepts",
    ],
)
def test_ambiguous_or_non_creative_quantities(brief):
    assert resolve_scope(None, brief) is None


def test_resolve_structured_and_detect_inconsistent_counts():
    spec = {"ideas": 2, "rules": [{"id": "mark", "scope": "each", "terms": ["QX"]}]}
    s = resolve_scope(spec, "2 concepts")
    assert resolve_scope(s, "输出 4 个尺寸") == s
    assert s.rules[0].minimum == 1
    assert s.rules[0].stage == "visible"
    assert resolve_scope(s.model_dump(), "") == s
    with pytest.raises(ValueError):
        resolve_scope(spec, "3 independent creative directions")
    for text in (
        "给出三个不同创意。需要两个独立方向",
        "4 concepts",
        "十二个独立创意",
        "zero ideas",
    ):
        with pytest.raises(ValueError):
            resolve_scope(None, text)


@pytest.mark.parametrize("n", [0, 4, -1, 1.0, "2", True, None])
def test_strict_counts(n):
    with pytest.raises(ValueError):
        resolve_scope({"ideas": n}, "")


@pytest.mark.parametrize(
    "change",
    [
        {"scope": "unknown"},
        {"terms": []},
        {"terms": ["  "]},
        {"terms": ["Ａ  B", "a B"]},
        {"id": "地点"},
        {"id": "two words"},
        {"minimum": True},
        {"minimum": 0},
        {"minimum": 3},
        {"same_block": True},
        {"stage": "imaginary"},
        {"unexpected": 1},
    ],
)
def test_invalid_content_rules(change):
    with pytest.raises(ValueError):
        ContentRule(**({"id": "key", "scope": "set", "terms": ["A", "B"]} | change))


def test_unique_rule_ids():
    rule = ContentRule(id="host", scope="each", terms=["Area"])
    with pytest.raises(ValueError):
        DeliveryScope(ideas=1, rules=[rule, rule])


def test_visible_excludes_resources_hidden_copy_and_metadata():
    source = """
    <main>
    <div data-role="title">Next <span>route</span></div>
    <div style="display: none !important">Ghost</div>
    <div hidden="">Secret</div>
    <div>Welcome <span hidden>invisible</span>home</div>
    <figure><svg aria-label="Exclude">
      <desc>hidden description</desc>
      <defs><text>Ghost</text></defs>
      <clipPath><text>Clip</text></clipPath>
      <g opacity="0.00"><text>Ghost</text></g>
      <g style="visibility: hidden"><text>Hidden</text></g>
      <text opacity="0">Ghost</text>
      <text style="fill-opacity:0.00">Ghost</text>
      <text style="display:none !important ">Ghost</text>
      <text style="fill:none">Ghost</text>
      <text font-size="0">Ghost</text>
      <text>Studio <tspan style="opacity: 0%">ghost</tspan><tspan>A</tspan></text>
      <text>Second</text><text>Line</text>
    </svg></figure>
    </main>"""
    assert visible_blocks(source) == ["Next route", "Welcome home", "Studio A", "Second", "Line"]


def test_distinct_terms_with_boundaries_and_case():
    s = DeliveryScope(
        ideas=2,
        rules=[
            ContentRule(
                id="name",
                scope="set",
                terms=["Lambda", "Lamb da", "LAMBDA"],
                case_sensitive=True,
                minimum=2,
            ),
            ContentRule(id="cut", scope="each", terms=["blueberry", "berry", "red fruit", "red"]),
            ContentRule(id="zh", scope="each", terms=["场地", "Q1", "10", "ART"]),
        ],
    )
    blocks = ["Lambda LAMBDA", "blue", "berry", "red", "fruit", "场地Ｑ１已更新", "110 Artistry"]
    assert evidence(s, [], blocks) == {"name": [0, 2], "cut": [1, 3], "zh": [0, 1]}
    assert evidence(s, [], ["lamb    da", "ＲＥＤ\n fruit"])["name"] == []
    assert evidence(s, [], ["Lamb    da", "ＲＥＤ\n fruit"])["cut"] == [2, 3]


def test_copy_and_visible_are_independent_and_keep_each_binding_in_one_block():
    s = DeliveryScope(
        ideas=3,
        rules=[
            ContentRule(
                id="talk",
                scope="each",
                stage="copy",
                same_block=True,
                terms=["Marta", "12:30", "Workshop"],
            ),
            ContentRule(id="art", scope="set", terms=["River", "Ocean"], minimum=1),
            ContentRule(id="diagram", scope="each", same_block=True, terms=["In", "Out"]),
        ],
    )
    fields = copy_blocks(
        {
            "title": "12:30 Ian",
            "lead": "14:30 Marta Workshop",
            "note": "",
            "idea": "Marta 12:30 Workshop",
            "paper": "Ocean",
        }
    )
    assert set(fields) == {"12:30 Ian", "14:30 Marta Workshop"}
    assert evidence(s, fields, None) == {"talk": [0, 2]}
    assert evidence(s, fields, ["In", "Out", "River"]) == {
        "talk": [0, 2],
        "art": [0],
        "diagram": [0],
    }
    assert evidence(s, [], []) == {"talk": [], "art": [], "diagram": []}
    assert evidence(s, [], ["In to Out"])["diagram"] == [0, 1]


def test_no_implicit_evidence_or_carrier_splicing():
    from miyu.precompose import Concept

    model = Concept(
        title="Line",
        lead="Hall A",
        idea="The sky",
        paper="#FFFFFF",
        ink="#000000",
        accent="#AABBCC",
    )
    assert copy_blocks(model) == ["Line", "Hall A"]
    assert evidence(None, ["Line"], ["Visible"]) == {}
    s = DeliveryScope(ideas=1, rules=[ContentRule(id="line", scope="each", terms=["Line Hall A"])])
    assert evidence(s, [], visible_blocks("<main><div>Line</div><div>Hall A</div></main>")) == {
        "line": []
    }
    assert evidence(s, [], visible_blocks("<main><div>Line <span>Hall A</span></div></main>")) == {
        "line": [0]
    }


def test_paint_inheritance_and_hidden_labels():
    source = """<main><figure><svg fill="none">
        <text>Empty</text>
        <text fill="#111">Readable</text>
        <text fill="black"><tspan fill="none">Empty</tspan>Caption</text>
        <text fill="rgba(1, 2, 3, 0)">Empty</text>
        <text stroke="red">Outline</text>
        <g style="opacity:0"><text fill="red">Empty</text></g>
    </svg></figure></main>"""
    assert visible_blocks(source) == ["Readable", "Caption", "Outline"]


def test_invalid_nested_update_cannot_weaken_scope():
    rule = ContentRule(id="one", scope="each", terms=["must keep"])
    scope = DeliveryScope(ideas=2, rules=[rule])
    scope.rules[0].terms.clear()
    with pytest.raises(ValueError):
        resolve_scope(scope, "")


@pytest.mark.parametrize(
    "brief",
    [
        "两个品牌，各做一个独立创意，彼此不能重复。",
        "One independent concept for each of three brands. They must all be different.",
        "春夏秋冬四季各做一个独立创意。",
        "为每个渠道各提供一个独立方向",
        "For each shop, please deliver one distinct idea.",
        "One concept per brand",
        "Two brands need one idea each.",
        "All three posters should each have one independent concept.",
        "每个品牌一个创意，然后再给三种尺寸。",
    ],
)
def test_per_subject_count_is_not_a_total(brief):
    assert resolve_scope(None, brief) is None
    assert resolve_scope({"ideas": 2}, brief).ideas == 2


def test_clear_total_wins_over_distributed_count():
    assert resolve_scope(None, "各店分别出一个独立创意，合计三个独立方向。").ideas == 3
    assert resolve_scope(None, "Two distinct concepts in total, one idea per brand.").ideas == 2
    assert resolve_scope(None, "Three concepts, each in two sizes.").ideas == 3
