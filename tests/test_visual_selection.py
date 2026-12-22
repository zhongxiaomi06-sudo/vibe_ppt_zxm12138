"""Synthetic local-office proofs and failure boundaries for opt-in rendering."""

from copy import deepcopy
from hashlib import sha256
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt

from miyu import Narrative
from miyu import visual_selection as visual
from miyu.preview import PreviewError, _office


def _case(tmp_path):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    for i in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        box = slide.shapes.add_textbox(Pt(48), Pt(38), Pt(800), Pt(62))
        box.text = f"Archive reference {i + 1}"
        box.text_frame.paragraphs[0].runs[0].font.size = Pt(28)
        slide.notes_slide.notes_text_frame.text = f"source notes {i + 1}"
    data = CategoryChartData()
    data.categories = ["Oak", "Pine", "Ash"]
    data.add_series("Counts", (17, 19, 23))
    deck.slides[1].shapes.add_chart(XL_CHART_TYPE.LINE, Pt(42), Pt(164), Pt(780), Pt(311), data)
    source = tmp_path / "wood.pptx"
    deck.save(source)
    first = {
        "page": 1,
        "purpose": "Reading",
        "notes": "Field log.\nCheck series.",
        "layers": [
            {"kind": "rect", "box": [60, 138, 800, 200], "color": "132435"},
            {
                "kind": "text",
                "box": [89, 173, 699, 99],
                "text": "Review the tree counts",
                "size": 32,
                "color": "29394A",
            },
        ],
    }
    second = {
        "page": 2,
        "purpose": "Evidence",
        "layers": [
            {
                "kind": "text",
                "box": [52, 50, 700, 80],
                "text": "Oak count {{v:2:1:1:1}}",
                "size": 30,
            },
            {"kind": "chart", "box": [42, 164, 780, 311]},
        ],
    }
    plan = {"source_sha256": sha256(source.read_bytes()).hexdigest(), "scenes": [second, first]}
    return source, tmp_path / "selected.pptx", plan


def _office_required():
    try:
        _office()
    except PreviewError as exc:
        pytest.skip(str(exc))


def test_real_proofs_combine_pages_and_keep_original_workbook(tmp_path):
    _office_required()
    src, out, plan = _case(tmp_path)
    prior = deepcopy(plan)
    result = visual.refine(src, out, plan)
    assert plan == prior
    assert result["review"]["ok"] and result["pdf"] == str(out.with_suffix(".pdf"))
    assert result["pages"] == 3 and result["changed"] == [1, 2]
    assert result["output_sha256"] == sha256(out.read_bytes()).hexdigest()
    assert result["source_sha256"] == plan["source_sha256"] == sha256(src.read_bytes()).hexdigest()
    audit = result["visual_selection"]
    assert not audit["failures"]
    assert audit["mode"] == "mixed"
    assert [p["selected"] for p in audit["pages"]] == ["adaptive", "authored"]
    for entry in audit["pages"]:
        proof = entry["candidates"][entry["selected"]]
        assert proof["occupied_sectors"] > 0
        assert proof["pixel_sha256"] == result["review"]["pages"][entry["page"] - 1]["pixel_sha256"]
    assert audit["pages"][1]["reason"] == "authored_tie"
    with ZipFile(src) as original, ZipFile(out) as saved:
        untouched = [n for n in original.namelist() if n.startswith("ppt/embeddings/")]
        assert len(untouched) == 1
        untouched += ["ppt/slides/slide3.xml", "ppt/notesSlides/notesSlide3.xml"]
        assert all(original.read(n) == saved.read(n) for n in untouched)
    slides = Presentation(out).slides
    assert slides[0].notes_slide.notes_text_frame.text == plan["scenes"][1]["notes"]
    assert slides[1].notes_slide.notes_text_frame.text == "source notes 2"
    assert slides[1].shapes[0].text == "Oak count 17"
    assert tuple(slides[1].shapes[1].chart.series[0].values) == (17, 19, 23)


def test_one_compile_failure_still_delivers_verified_alternative(tmp_path, monkeypatch):
    _office_required()
    src, out, plan = _case(tmp_path)
    compile_scene = visual.recompose

    def compile_one(source, output, request, *, adaptive):
        if not adaptive:
            raise ValueError("synthetic collision")
        return compile_scene(source, output, request, adaptive=adaptive)

    monkeypatch.setattr(visual, "recompose", compile_one)
    result = visual.refine(src, out, Narrative.model_validate(plan))
    assert result["visual_selection"]["failures"] == {"authored": "synthetic collision"}
    assert result["visual_selection"]["mode"] == "adaptive"
    assert result["review"]["ok"]
    assert out.exists() and out.with_suffix(".pdf").exists()


def test_both_renders_failed_without_stray_files(tmp_path, monkeypatch):
    src, out, plan = _case(tmp_path)

    def broken(deck, pdf, pages):
        pdf.write_bytes(b"incomplete")
        raise PreviewError("renderer unavailable")

    monkeypatch.setattr(visual, "preview_native", broken)
    with pytest.raises(PreviewError, match="renderer unavailable"):
        visual.refine(src, out, plan)
    assert list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("extension", [".pptx", ".pdf"])
def test_output_pair_must_be_fresh(tmp_path, extension):
    src, out, plan = _case(tmp_path)
    taken = out.with_suffix(extension)
    taken.write_bytes(b"mine")
    with pytest.raises(FileExistsError):
        visual.refine(src, out, plan)
    assert taken.read_bytes() == b"mine"
    assert set(tmp_path.iterdir()) == {src, taken}


def test_no_partial_output_when_another_writer_claims_pdf(tmp_path):
    src, out, _ = _case(tmp_path)
    pdf = out.with_suffix(".pdf")
    staged = visual._Proof(src, {}, {})
    staged.pdf.write_bytes(b"staged proof")
    pdf.write_bytes(b"other writer")
    with pytest.raises(FileExistsError):
        visual._install(staged, out, pdf)
    assert not out.exists() and src.exists()
    assert pdf.read_bytes() == b"other writer"


def test_lost_glyph_outweighs_better_coverage_and_larger_type():
    row = {
        "page": 1,
        "occupancy": "0" * 144,
        "quiet_ratio": 0.97,
        "median_pt": 12,
        "pixel_sha256": "A",
        "missing_chars": 0,
        "outside_glyphs": 0,
        "flat_glyphs": 0,
        "collision_pairs": 0,
    }
    design = {
        "body_chars": 80,
        "low_contrast_shape_ids": [],
        "small_body_chars": 50,
        "signals": [],
        "min_contrast": 5.0,
    }
    report = {
        "errors": [],
        "pages": [row],
        "design": {"pages": [design], "runs": []},
    }
    damaged = deepcopy(report)
    damaged["pages"][0].update(missing_chars=1, quiet_ratio=0.7, median_pt=26, occupancy="3" * 144)
    damaged["design"]["pages"][0]["small_body_chars"] = 0
    damaged["errors"].append("第 1 页 PDF 相对可编辑文字缺少 1 个字符")
    proofs = {
        "authored": visual._Proof(None, {}, report),
        "adaptive": visual._Proof(None, {}, damaged),
    }
    choices, pages = visual._select(proofs, [1])
    assert choices == {1: "authored"}
    assert pages[0]["reason"] == "render_errors"
    damaged["pages"][0]["missing_chars"] = 0
    damaged["errors"].clear()
    choices, pages = visual._select(proofs, [1])
    assert choices == {1: "adaptive"}
    assert pages[0]["reason"] == "small_body_chars"


def test_failed_mixture_prefers_legibility_over_many_whitespace_wins():
    pages = []
    for page in range(10):
        candidates = {
            "authored": {"costs": {"contrast": int(page == 0), "whitespace": 0}},
            "adaptive": {"costs": {"contrast": 0, "whitespace": int(page > 0)}},
        }
        pages.append({"candidates": candidates})
    assert visual._deck_cost("adaptive", pages) < visual._deck_cost("authored", pages)
