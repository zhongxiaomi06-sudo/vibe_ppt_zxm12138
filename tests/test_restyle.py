"""Exercise the public reformatting path with wholly synthetic presentations."""

import io
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt

from miyu.package import Package
from miyu.printart import NS, STAMP
from miyu.restyle import restyle

_ROWS = (
    ("01", "海岸观测", "一次沿海记录", "观测方法", "1 / 5"),
    ("02", "计时", "等待一分钟，记录高度", "2 / 5"),
    ("03", "安全", "禁止越线，远离礁石", "3 / 5"),
    ("04", "归档", "保留草稿，再做修订", "4 / 5"),
    ("答疑", "5 / 5"),
)


def _talk(path, *, with_photo=False):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    for i, row in enumerate(_ROWS, 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
        for j, line in enumerate(row):
            shape = slide.shapes.add_textbox(Pt(50), Pt(30 + 85 * j), Pt(740), Pt(70))
            shape.fill.background()
            run = shape.text_frame.paragraphs[0].add_run()
            run.text = line
            run.font.size = Pt(24)
            run.font.color.rgb = RGBColor.from_string("1A1A1A")
        slide.notes_slide.notes_text_frame.text = f"演讲备注 {i}"
        if i == 2:
            slide._element.append(
                ET.fromstring(
                    f'<p:timing xmlns:p="{NS["p"]}"><p:tnLst><p:par>'
                    '<p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">'
                    '<p:childTnLst><p:animEffect transition="in" filter="fade">'
                    '<p:cBhvr><p:cTn id="2" dur="350" fill="hold"/>'
                    '<p:tgtEl><p:spTgt spid="4"/></p:tgtEl></p:cBhvr>'
                    "</p:animEffect></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>"
                )
            )
            if with_photo:
                buf = io.BytesIO()
                Image.new("RGB", (16, 9), "red").save(buf, "PNG")
                slide.shapes.add_picture(buf, Pt(700), Pt(90), Pt(160), Pt(90))
    deck.save(path)
    return path


@pytest.fixture
def talk(tmp_path):
    return _talk(tmp_path / "synthetic.pptx")


def _changed_parts(first, second):
    with ZipFile(first) as left, ZipFile(second) as right:
        assert left.namelist() == right.namelist()
        return {part for part in left.namelist() if left.read(part) != right.read(part)}


def _original_text(page):
    return [
        "".join(node.text or "" for node in obj.iterfind(".//a:t", NS))
        for obj in page.iterfind("p:cSld/p:spTree/p:sp", NS)
        if obj.find("p:txBody", NS) is not None
    ]


def _art(page):
    return [
        obj
        for obj in page.iterfind("p:cSld/p:spTree/p:sp", NS)
        if obj.find("p:nvSpPr/p:cNvPr", NS).get("name", "").startswith(STAMP)
    ]


@pytest.mark.parametrize(
    ("instruction", "chosen"),
    [
        ("只重排第2-4页", [2, 3, 4]),
        ("重排第 2 至第 4 页", [2, 3, 4]),
        ("只重排第2页到第4页", [2, 3, 4]),
        ("重排第2页至第4页", [2, 3, 4]),
        ("重排封面到第3页", [1, 2, 3]),
        ("第3页至封底技术蓝", [3, 4, 5]),
        ("仅封面和封底换成杂志红", [1, 5]),
        ("只美化第1页、第3页和最后一页", [1, 3, 5]),
    ],
)
def test_range_only_modifies_selected_parts(talk, tmp_path, instruction, chosen):
    result = tmp_path / "range.pptx"
    original = talk.read_bytes()
    report = restyle(talk, result, instruction)
    assert talk.read_bytes() == original
    assert report["changed"] == chosen
    assert list(report["layouts"]) == list(map(str, chosen))
    assert _changed_parts(talk, result) == {f"ppt/slides/slide{i}.xml" for i in chosen}


@pytest.mark.parametrize(
    "instruction",
    [
        "",
        "重排第0页",
        "只重排第3到第6页",
        "重排第4至第2页",
        "重排偶数页",
        "只处理当前页，改蓝色",
        "重排除第2页外的全部页面",
        "不要重排第2页",
        "第2页别改，重排第3页",
        "重新设计并删除第1页",
        "仅翻译全文",
        "请重排并添加照片",
        "用20pt重新排版",
    ],
)
def test_refuse_unscoped_or_unsupported_edits(talk, tmp_path, instruction):
    output = tmp_path / "unsupported.pptx"
    original = talk.read_bytes()
    with pytest.raises(ValueError):
        restyle(talk, output, instruction)
    assert talk.read_bytes() == original
    assert not output.exists()


def test_protect_image_composition_in_mixed_and_single_requests(tmp_path):
    source = _talk(tmp_path / "photo.pptx", with_photo=True)
    result = tmp_path / "mixed.pptx"
    report = restyle(source, result, "第2-3页重排为财经绿")
    assert report["layouts"]["2"] == "protected"
    assert report["changed"] == [3]
    assert _changed_parts(source, result) == {"ppt/slides/slide3.xml"}
    with pytest.raises(ValueError):
        restyle(source, tmp_path / "skipped.pptx", "只重排第2页")
    assert not (tmp_path / "skipped.pptx").exists()


def test_illustrations_have_native_drawingml_paths(talk, tmp_path):
    result = tmp_path / "vector.pptx"
    restyle(talk, result, "全部页面重排，暖色纪实")
    slides = Package(result).slides
    signatures = []
    for page in slides:
        assert page.find(".//a:lineTo", NS) is None
        icons = _art(page)
        assert icons
        paths = []
        for icon in icons:
            contours = icon.findall("p:spPr/a:custGeom/a:pathLst/a:path", NS)
            assert contours
            for contour in contours:
                commands = [ET.QName(c).localname for c in contour]
                assert commands[0] == "moveTo" and commands[-1] == "close"
                assert len(commands) >= 4 and set(commands[1:-1]) == {"lnTo"}
                for cmd in list(contour)[:-1]:
                    pt = cmd.find("a:pt", NS)
                    assert len(cmd) == 1 and pt is not None
                    assert 0 <= int(pt.get("x")) <= int(contour.get("w"))
                    assert 0 <= int(pt.get("y")) <= int(contour.get("h"))
                paths.append(len(commands))
        signatures.append(tuple(paths))
    # Clock, prohibition sign and document use distinct geometry for different ideas.
    assert len(set(signatures[1:4])) == 3
    assert len(Presentation(result).slides) == len(_ROWS)


def test_apply_alignment_and_east_asian_fonts_to_inherited_runs(talk, tmp_path):
    result = tmp_path / "typography.pptx"
    restyle(talk, result, "第3页暖色纪实风格")
    page = Package(result).slides[2]
    paras = page.findall("p:cSld/p:spTree/p:sp/p:txBody/a:p", NS)
    statement, footer = paras[2:4]
    assert statement[0].tag == f"{{{NS['a']}}}pPr" and statement[0].get("algn") == "ctr"
    assert footer[0].tag == f"{{{NS['a']}}}pPr" and footer[0].get("algn") == "r"
    for props in statement.findall("a:r/a:rPr", NS):
        tags = [ET.QName(n).localname for n in props]
        assert tags.index("solidFill") < tags.index("latin") < tags.index("ea")
        assert props.find("a:ea", NS).get("typeface") == "Songti SC"


def test_native_chart_and_workbook_survive_repeated_cover_changes(talk, tmp_path):
    deck = Presentation(talk)
    slide = deck.slides[0]
    caption = slide.shapes.add_textbox(Pt(20), Pt(450), Pt(180), Pt(20))
    caption.fill.background()
    run = caption.text_frame.paragraphs[0].add_run()
    run.text = "模拟观测数据"
    run.font.size = Pt(16)
    series = CategoryChartData()
    series.categories = ["第一天", "第二天"]
    series.add_series("高度", [3, 5])
    slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Pt(270), Pt(340), Pt(650), Pt(175), series
    )
    source, first, second = (tmp_path / f"chart-{i}.pptx" for i in range(3))
    deck.save(source)
    restyle(source, first, "只重排封面为财经绿")
    result = restyle(first, second, "仅封面改为杂志红")
    assert result["charts"] == result["workbooks"] == 1
    assert result["layouts"] == {"1": "market-cover"}
    assert _changed_parts(source, second) == {"ppt/slides/slide1.xml"}
    chart = next(s.chart for s in Presentation(second).slides[0].shapes if s.has_chart)
    assert tuple(chart.series[0].values) == (3, 5)


def test_restyle_again_preserves_originals_and_does_not_accumulate_layers(talk, tmp_path):
    first, second, third = (tmp_path / f"pass-{i}.pptx" for i in range(3))
    initial = restyle(talk, first, "重排全部页面，技术蓝")
    updated = restyle(first, second, "仅第2页改成暖色纪实风格")
    repeated = restyle(second, third, "仅第2页改成暖色纪实风格")
    assert initial["style"] == "technical" and updated["style"] == "documentary"
    assert updated["changed"] == [2]
    assert _changed_parts(first, second) == {"ppt/slides/slide2.xml"}
    assert repeated["changed"] == [] and third.read_bytes() == second.read_bytes()
    assert updated["animations"] == 1 and updated["notes"] == len(_ROWS)
    baseline = Package(talk).slides[1].find("p:timing", NS)
    counts = []
    for output in [first, second, third]:
        pages = Package(output).slides
        assert [tuple(_original_text(page)) for page in pages] == list(_ROWS)
        timing = pages[1].find("p:timing", NS)
        assert ET.tostring(timing) == ET.tostring(baseline)
        assert len(pages[1].findall(".//a:br", NS)) == 1
        counts.append(len(_art(pages[1])))
    assert counts[0] > 0 and len(set(counts)) == 1
