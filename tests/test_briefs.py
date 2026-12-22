"""PPT adapter contract. Fixtures use synthetic observations and never call a model."""

from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import pytest
from lxml import etree
from pptx import Presentation

from miyu.briefs import BRIEF_HELP, compile_brief
from miyu.preview import PreviewError, _office

OBS = {
    "name": "变化量（个）",
    "labels": ["甲组", "乙组"],
    "values": [-3.5, 7],
    "source": "合成数据",
    "url": "https://example.invalid/measurements",
}
DEMO = {
    "title": "变化量样例",
    "instruction": "技术报告",
    "pages": [
        {"title": "两组观察", "items": ["输入条件", "读数方法"]},
        {"title": "方向不同", "chart": "obs", "notes": "请检查负号。"},
        {"title": "对照组", "body": "变化为 -10%。", "source": "教学练习"},
    ],
    "evidence": {"obs": OBS},
}


def test_brief_is_small_reopens_and_keeps_native_signed_evidence(tmp_path, monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("No inference or remote source fetch")

    monkeypatch.setattr("miyu.agent._request", forbid)
    monkeypatch.setattr("socket.create_connection", forbid)
    out = tmp_path / "new" / "data.pptx"
    request = deepcopy(DEMO)
    result = compile_brief(request, out)
    assert len(BRIEF_HELP) < 300
    assert result.keys() == {"pages", "warnings", "pptx"}
    assert result["pages"] == 4 and result["pptx"] == str(out)
    assert request == DEMO
    assert list(out.parent.iterdir()) == [out]
    doc = Presentation(str(out))
    copy = ["".join(s.text for s in page.shapes if s.has_text_frame) for page in doc.slides]
    assert all(t in copy[1] for t in request["pages"][0]["items"])
    assert "-10%" in copy[3] and copy[3].count("10%") == 1
    slide = doc.slides[2]
    note = slide.notes_slide.notes_text_frame.text
    assert all(v in note for v in [OBS["source"], OBS["url"], "请检查负号。"])
    assert "教学练习" in doc.slides[3].notes_slide.notes_text_frame.text
    chart = next(s.chart for s in slide.shapes if s.has_chart)
    assert chart.series[0].values == (-3.5, 7.0)
    assert [v.label for v in chart.plots[0].categories] == OBS["labels"]
    with ZipFile(out) as parts:
        xml = etree.fromstring(parts.read("ppt/charts/chart1.xml"))
        assert xml.find(".//{*}invertIfNegative").get("val") == "0"
        book = next(f for f in parts.namelist() if f.endswith(".xlsx"))
        with ZipFile(BytesIO(parts.read(book))) as workbook:
            sheet = etree.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
            values = [float(sheet.find(f".//{{*}}c[@r='B{i}']/{{*}}v").text) for i in (2, 3)]
            assert values == OBS["values"]


def test_short_repeated_reading_regions_reconsidered_without_rewriting(tmp_path):
    pages = [{"title": f"第{i}组", "body": "这是示例，简要介绍观察结果。"} for i in range(1, 7)]
    out = tmp_path / "rhythm.pptx"
    compile_brief({"title": "跨页节奏", "pages": pages}, out)
    positions = set()
    doc = Presentation(str(out))
    for i, page in enumerate(pages, 1):
        obj = next(s for s in doc.slides[i].shapes if s.name.endswith("/body"))
        assert "".join(obj.text.split()) == page["body"]
        positions.add((obj.left, obj.top))
    assert len(positions) > 1


def test_numbers_checked_without_rewriting(tmp_path):
    out = tmp_path / "review.pptx"
    body = "100到200，增长50%。"
    result = compile_brief({"title": "算术", "pages": [{"title": "自查", "body": body}]}, out)
    assert any("相对变化" in msg for msg in result["warnings"])
    assert any(body in s.text for s in Presentation(str(out)).slides[1].shapes if s.has_text_frame)


@pytest.mark.parametrize(
    "page",
    [
        {"chart": OBS},
        {"chart": "unknown"},
        {"chart": "obs", "source": "替换数据出处"},
        {"chart": "obs", "items": ["甲", "乙"]},
        {"url": "https://user:secret@example.invalid"},
        {"items": ["单项"]},
        {"x": 42},
    ],
)
def test_invalid_intent_is_atomic_and_does_not_echo_content(tmp_path, page):
    path = tmp_path / "invalid.pptx"
    with pytest.raises(ValueError, match="第 2 页") as exc:
        compile_brief(dict(DEMO, pages=[{"title": "一页", **page}]), path)
    assert "secret" not in str(exc.value)
    assert not path.exists()


@pytest.mark.parametrize(
    "patch",
    [
        {"source": "  "},
        {"values": [1, True]},
        {"values": [1, "1.2"]},
        {"values": [float("inf"), 3]},
        {"labels": ["=BAD", "乙"]},
        {"labels": ["甲", "甲"]},
        {"labels": ["甲"]},
        {"url": "file:///bad"},
    ],
)
def test_invalid_measurement_refused(tmp_path, patch):
    path = tmp_path / "rejected.pptx"
    with pytest.raises(ValueError):
        compile_brief(dict(DEMO, evidence={"obs": {**OBS, **patch}}), path)
    assert not path.exists()


def test_chart_key_must_be_unambiguous(tmp_path):
    evidence = {"obs": OBS, "obs ": {**OBS, "values": [10, 20]}}
    with pytest.raises(ValueError, match="ID"):
        compile_brief(dict(DEMO, evidence=evidence), tmp_path / "deck.pptx")


def test_existing_or_dangling_output_blocked(tmp_path):
    out = tmp_path / "old.pptx"
    out.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        compile_brief(DEMO, out)
    assert out.read_bytes() == b"existing"
    link = tmp_path / "other.pptx"
    link.symlink_to(tmp_path / "missing")
    with pytest.raises(FileExistsError):
        compile_brief(DEMO, link)
    assert link.is_symlink()


def test_failed_proof_never_publishes(tmp_path, monkeypatch):
    def fail(*args):
        raise PreviewError("offline")

    monkeypatch.setattr("miyu.briefs.preview_native", fail)
    with pytest.raises(PreviewError, match="offline"):
        compile_brief(dict(DEMO, proof=True), tmp_path / "deck.pptx")
    assert not list(tmp_path.iterdir())


def test_impress_proof_if_available(tmp_path):
    try:
        _office()
    except PreviewError:
        pytest.skip("LibreOffice unavailable")
    result = compile_brief(dict(DEMO, proof=True), tmp_path / "verified.pptx")
    assert result["pages"] == 4
