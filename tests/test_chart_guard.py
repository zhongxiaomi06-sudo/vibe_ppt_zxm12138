"""Synthetic energy balances and native-chart sign protection."""

from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

import pytest
from lxml import etree as ET
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt
from pypdf import PdfWriter

from miyu.chart_guard import C, guard_signed_bars, verify_bar_directions
from miyu.narrative_io import Rebuild, _chart_data
from miyu.preview import PreviewError, _office, preview_native

BAR = XL_CHART_TYPE.BAR_CLUSTERED
COL = XL_CHART_TYPE.COLUMN_CLUSTERED


def source(folder: Path, cases, *, paint=False):
    deck = Presentation()
    deck.slide_width = Pt(960)
    deck.slide_height = Pt(540)
    for kind, values in cases:
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        data = CategoryChartData()
        data.categories = ["North", "East", "South"][: len(values[0])]
        for i, y in enumerate(values, 1):
            data.add_series(f"Meter {i}", y)
        chart = slide.shapes.add_chart(kind, Pt(110), Pt(75), Pt(590), Pt(326), data).chart
        chart.has_legend = len(values) > 1
        if paint:
            item = chart.series[0].points[1]
            item.format.fill.solid()
            item.format.fill.fore_color.rgb = RGBColor(50, 102, 170)
            chart.series[0].invert_if_negative = True
    f = folder / "source.pptx"
    deck.save(f)
    return f


def protect(f, pages, *, polish=False):
    target = f.with_stem(f.stem + "-protected")
    doc = Rebuild(f)
    if polish:
        for n in pages:
            doc.polish(n, "132132", "D9341F", "34485E")
    result = doc.publish(target, {n: (deepcopy(doc.slides[n - 1]), None) for n in pages})
    return target, result


@pytest.mark.parametrize("kind", [BAR, COL])
@pytest.mark.parametrize("polish", [False, True])
@pytest.mark.parametrize("paint", [False, True])
def test_signed_bars_have_safe_render_flags_and_original_data(tmp_path, kind, polish, paint):
    values = (14, -7, 4.125)
    f = source(tmp_path, [(kind, [values]), (kind, [[-6, -3, -8]])], paint=paint)
    before = f.read_bytes()
    out, info = protect(f, [1], polish=polish)
    assert f.read_bytes() == before
    assert info["chart_guards"] == [
        {"page": 1, "chart": 1, "invert_disabled": 1 + int(paint), "labels_moved": 1}
    ]
    with ZipFile(f) as a, ZipFile(out) as b:
        part = "ppt/charts/chart1.xml"
        assert a.namelist() == b.namelist()
        assert {key for key in a.namelist() if a.read(key) != b.read(key)} == {part}
        old = ET.fromstring(a.read(part))
        new = ET.fromstring(b.read(part))
        assert _chart_data(new) == _chart_data(old)
        assert new.find(f".//{C}catAx/{C}tickLblPos").get("val") == "low"
        for path in [*new.iter(C + "ser"), *new.iter(C + "dPt")]:
            assert path.find(C + "invertIfNegative").get("val") == "0"
        assert not guard_signed_bars(new)
    chart = Presentation(out).slides[0].shapes[0].chart
    assert chart.chart_type == kind
    assert chart.series[0].values == values
    assert chart.part.chart_workbook.xlsx_part.blob
    recheck, report = protect(out, [1])
    assert not report.get("chart_guards")
    assert recheck.read_bytes() == out.read_bytes()


@pytest.mark.parametrize(
    "kind,values", [(BAR, [0, 7, 19]), (COL, [20, 1, 16]), (XL_CHART_TYPE.LINE, [1, -9, 20])]
)
def test_positive_or_nonbar_charts_untouched(tmp_path, kind, values):
    f = source(tmp_path, [(kind, [values])])
    out, info = protect(f, [1])
    assert info["changed"] == [] and not info.get("chart_guards")
    assert out.read_bytes() == f.read_bytes()


def test_tick_preference_and_only_affected_series_changed(tmp_path):
    f = source(tmp_path, [(BAR, [[9, -10, 1], [1, 7, 2]])])
    with ZipFile(f) as z:
        root = ET.fromstring(z.read("ppt/charts/chart1.xml"))
    labels = root.find(f".//{C}catAx/{C}tickLblPos")
    labels.set("val", "high")
    assert guard_signed_bars(root) == {"invert_disabled": 1, "labels_moved": 0}
    assert labels.get("val") == "high"
    a, b = root.findall(".//" + C + "ser")
    assert a.find(C + "invertIfNegative").get("val") == "0"
    assert b.find(C + "invertIfNegative") is None


def test_chart_probe_rejects_empty_or_unmatched_render(tmp_path):
    f = source(tmp_path, [(BAR, [[2, -3, 7]])])
    out = tmp_path / "empty.pdf"
    pdf = PdfWriter()
    for expected in ("柱形", "页数"):
        pdf.add_blank_page(960, 540)
        pdf.write(out)
        result = verify_bar_directions(f, out)
        assert not result["ok"] and expected in result["errors"][0]


def test_impress_signed_bars_on_both_axes(tmp_path):
    try:
        _office()
    except PreviewError:
        pytest.skip("requires local LibreOffice")
    cases = [
        (k, series)
        for k in (BAR, COL)
        for series in (
            [[4, -7, 12]],
            [[-4, -7, -12]],
            [[0, -4, 19]],
            [[4, -7, 12], [-8, 3.25, 5]],
        )
    ]
    f = source(tmp_path, cases, paint=True)
    out, info = protect(f, range(1, len(cases) + 1))
    assert len(info["chart_guards"]) == len(cases)
    pdf = out.with_suffix(".pdf")
    preview_native(out, pdf, len(cases))
    report = verify_bar_directions(out, pdf)
    assert report["ok"], report
    assert len(report["charts"]) == len(cases)
    assert all(item["status"] == "verified" for item in report["charts"]), report
    # Control: native chart data unchanged, unrelated PDF with the opposite
    # direction for one series must not pass just because its labels exist.
    flipped = source(
        tmp_path,
        [(kind, [[abs(v) for v in s] for s in series]) for kind, series in cases],
        paint=True,
    )
    other = tmp_path / "opposite.pdf"
    preview_native(flipped, other, len(cases))
    check = verify_bar_directions(out, other)
    assert not check["ok"] and check["charts"][0]["status"] == "mismatch"
