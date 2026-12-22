"""Office render round-trip and fail-closed checks for the Codex proof workflow."""

import hashlib
import json

import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt
from pypdf import PdfReader, PdfWriter

from miyu.preview import PreviewError, _office
from miyu.proof_slides import _issues, proof_slides


@pytest.fixture()
def impress():
    try:
        _office()
    except PreviewError:
        pytest.skip("requires local Impress")


def _add_text(slide, text, left=50):
    box = slide.shapes.add_textbox(Pt(left), Pt(50), Pt(400), Pt(55))
    box.text_frame.word_wrap = False
    box.text = text
    box.text_frame.paragraphs[0].font.size = Pt(28)


@pytest.fixture()
def files(tmp_path):
    source, output = tmp_path / "本地样稿.pptx", tmp_path / "proof"
    output.mkdir()
    deck = Presentation()
    _add_text(deck.slides.add_slide(deck.slide_layouts[6]), "Quarterly review")
    data = ChartData()
    data.categories = ["Jan", "Feb", "Mar"]
    data.add_series("Volume", (1, 3, 2))
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_chart(XL_CHART_TYPE.LINE, Pt(50), Pt(140), Pt(520), Pt(260), data)
    _add_text(slide, "Trend")
    deck.save(source)
    return source, output


def test_proof_uses_rendered_pages_and_preserves_source(files, impress):
    source, output = files
    original = source.read_bytes()
    report = proof_slides(source, output)
    assert report == json.loads(json.dumps(report))
    assert source.read_bytes() == original
    assert report["summary"] == {
        "pages": 2,
        "pdf": "slides.pdf",
        "source_sha256": hashlib.sha256(original).hexdigest(),
        "editable_text_boxes": 2,
        "charts": 1,
        "pictures": 0,
    }
    assert {p.name for p in output.iterdir()} == {"slides.pdf", "page-01.png", "page-02.png"}
    assert len(PdfReader(output / "slides.pdf").pages) == 2
    for number, frame in enumerate(report["frames"], 1):
        assert frame["name"] == f"page-{number:02d}"
        assert not [issue for issue in frame["issues"] if issue["severity"] == "error"]
        with Image.open(output / frame["image"]) as image:
            assert image.size == (frame["width"], frame["height"])
            assert image.convert("L").getextrema()[0] < 180


def test_reports_overlap_clipping_and_blank_at_source_pages(files, impress):
    source, output = files
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[6])
    _add_text(first, "MMMMMMMM")
    _add_text(first, "WWWWWWWW")
    _add_text(deck.slides.add_slide(deck.slide_layouts[6]), "Visible text", left=-35)
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(source)
    frames = proof_slides(source, output)["frames"]
    errors = [
        {issue["kind"] for issue in frame["issues"] if issue["severity"] == "error"}
        for frame in frames
    ]
    assert "text-overlap" in errors[0]
    assert frames[0]["issue_boxes_pt"]["collisions"]
    assert {"text-clipped", "text-missing"} & errors[1]
    assert "blank-slide" in errors[2]


def test_failed_renderer_leaves_no_artifacts(files, monkeypatch):
    source, output = files

    def fail(snapshot, pdf, pages):
        assert snapshot != source and snapshot.read_bytes() == source.read_bytes()
        pdf.write_bytes(b"partial")
        raise PreviewError("渲染失败")

    monkeypatch.setattr("miyu.proof_slides.preview_native", fail)
    with pytest.raises(PreviewError, match="渲染失败"):
        proof_slides(source, output)
    assert not list(output.iterdir())


def test_missing_page_is_not_a_pass(files, monkeypatch):
    source, output = files

    def short_pdf(snapshot, pdf, pages):
        writer = PdfWriter()
        writer.add_blank_page(720, 540)
        writer.write(pdf)
        return pdf

    monkeypatch.setattr("miyu.proof_slides.preview_native", short_pdf)
    with pytest.raises(PreviewError, match="页数不一致"):
        proof_slides(source, output)
    assert not list(output.iterdir())


def test_nonempty_output_is_protected(files):
    source, output = files
    previous = output / "slides.pdf"
    previous.write_bytes(b"previous")
    with pytest.raises(ValueError, match="空输出目录"):
        proof_slides(source, output)
    assert previous.read_bytes() == b"previous"


def test_chart_range_and_document_findings_keep_their_scope():
    frames = [{"name": f"page-{n:02d}", "issues": []} for n in range(1, 4)]
    _issues(
        {
            "errors": ["第 3 页第 1 图 数值与方向不符"],
            "warnings": ["第 2–3 页正文布局接近", "1 对页面构图接近"],
        },
        frames,
    )
    assert [i["target"] for i in frames[0]["issues"]] == ["document"]
    assert [i["severity"] for i in frames[1]["issues"]] == ["warning"]
    assert [(i["kind"], i["severity"]) for i in frames[2]["issues"]] == [
        ("chart", "error"),
        ("slide-review", "warning"),
    ]
