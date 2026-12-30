"""Physical registration tests using asymmetric vector faces, never a real name list."""

from hashlib import sha256

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageChops, ImageStat
from pptx import Presentation
from pptx.util import Pt
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    RectangleObject,
)

from miyu.impose import impose
from miyu.preview import PreviewError, _office, preview_native

PT = 72 / 25.4


def fixture_pdf(folder, *, size=(180, 90), labels=("Amber", "Violet"), crop=False):
    p = folder / "input.pdf"
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fref = writer._add_object(font)
    for label in labels:
        page = writer.add_blank_page(*size)
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/Dummy"): fref})
        if crop:
            page.cropbox = RectangleObject([10, 15, 190, 105])
        content = DecodedStreamObject()
        # Upper left red; lower right blue. These should exchange corners
        # after folding around the middle of the paper.
        code = (
            ("1 0 0 1 10 15 cm " if crop else "")
            + "0 0 0 rg 0 0 180 90 re f 1 0 0 rg 2 62 40 24 re f "
            "0 0 1 rg 108 4 65 18 re f "
            f"BT /Dummy 13 Tf 1 g 52 39 Td ({label}) Tj ET"
        )
        content.set_data(code.encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(p)
    return p


@pytest.mark.parametrize("crop", [False, True])
def test_physical_registration_orientation_and_reused_type(tmp_path, crop):
    src = fixture_pdf(tmp_path, size=(220, 120) if crop else (180, 90), crop=crop)
    out = tmp_path / "press" / "batch.pdf"
    before = src.read_bytes()
    result = impose(src, out)
    assert before == src.read_bytes()
    assert result["source_sha256"] == sha256(before).hexdigest()
    assert result["output_sha256"] == sha256(out.read_bytes()).hexdigest()
    assert result["pages"] == 2
    assert result["folds_from_top_mm"] == [58.5, 148.5, 238.5]
    reader = PdfReader(out)
    assert reader.viewer_preferences.print_scaling == "/None"
    assert reader.viewer_preferences.duplex == "/Simplex"
    with pdfium.PdfDocument(out) as pdf:
        for i, label in enumerate(["Amber", "Violet"]):
            page = reader.pages[i]
            for box, mm in [
                (page.mediabox, [0, 0, 210, 297]),
                (page.cropbox, [0, 0, 210, 297]),
                (page.trimbox, [15, 13.5, 195, 283.5]),
                (page.bleedbox, [13, 13.5, 197, 283.5]),
            ]:
                assert [n / PT for n in box] == pytest.approx(mm, abs=0.0001)
            assert page.extract_text().count(label) == 2
            assert not list(page.images)
            assert page.get_contents().get_data().count(b"/Face Do") == 2
            assert page["/Resources"]["/XObject"]["/Face"]["/Subtype"] == "/Form"
            bitmap = pdf[i].render(scale=6 / PT).to_pil().convert("RGB")

            def pixel(x, y, bitmap=bitmap):
                return bitmap.getpixel((round(6 * x), round(6 * y)))

            assert pixel(33, 159) == (255, 0, 0)
            assert pixel(177, 138) == (255, 0, 0)
            assert pixel(152, 225) == (0, 0, 255)
            assert pixel(58, 72) == (0, 0, 255)
            for x in (14, 196):
                for y in (57, 58.5, 148.5, 238.5, 240):
                    assert pixel(x, y) == (0, 0, 0)
            for y in (27, 56, 241, 264):
                assert pixel(101, y) == (255, 255, 255)
            front = bitmap.crop((90, 891, 1170, 1431))
            rear = bitmap.crop((90, 351, 1170, 891)).transpose(Image.Transpose.ROTATE_180)
            assert max(ImageStat.Stat(ImageChops.difference(front, rear)).mean) < 3


def test_crop_fold_and_glue_guides(tmp_path):
    src = fixture_pdf(tmp_path, labels=["A"])
    out = tmp_path / "press.pdf"
    impose(src, out, background="255047")
    operations = PdfReader(out).pages[0].get_contents().operations
    starts = []
    segments = []
    dash = []
    for values, op in operations:
        if op == b"m":
            starts.append(tuple(round(float(v) / PT, 4) for v in values))
        if op == b"l":
            segments.append(starts[-1] + tuple(round(float(v) / PT, 4) for v in values))
        if op == b"d":
            dash.append([round(float(v) / PT, 4) for v in values[0]])
    assert len(segments) == 15 and len(dash) == 2 and dash[0] != dash[1]
    for y in (58.5, 148.5, 238.5):
        assert (6, y, 12.5, y) in segments
        assert (197.5, y, 204, y) in segments
    assert segments[-1] == (19, 25.5, 191, 25.5)
    assert all(
        min(a, c) >= 197 or max(a, c) <= 13 or max(b, d) < 13.5 or min(b, d) > 283.5
        for a, b, c, d in segments[:-1]
    )
    with pdfium.PdfDocument(out) as pdf:
        img = pdf[0].render(scale=4 / PT).to_pil().convert("RGB")
        assert img.getpixel((14 * 4, 155 * 4)) == pytest.approx((37, 80, 71), abs=1)


def test_non_destructive_errors(tmp_path):
    source = fixture_pdf(tmp_path, size=(200, 90))
    out = tmp_path / "bad.pdf"
    with pytest.raises(ValueError, match="单面 PDF"):
        impose(source, out)
    assert not out.exists()
    with pytest.raises(ValueError, match="RGB"):
        impose(source, out, background="12 3456")
    out.write_bytes(b"do not replace")
    with pytest.raises(FileExistsError):
        impose(source, out)
    assert out.read_bytes() == b"do not replace"
    with pytest.raises(FileExistsError):
        impose(source, source)
    link = tmp_path / "link.pdf"
    link.symlink_to(tmp_path / "missing.pdf")
    with pytest.raises(FileExistsError):
        impose(source, link)
    assert link.is_symlink()


def test_impress_font_resources_remain_searchable(tmp_path):
    try:
        _office()
    except PreviewError:
        pytest.skip("Requires local LibreOffice")
    deck = Presentation()
    deck.slide_width = Pt(960)
    deck.slide_height = Pt(480)
    for label in ("Quartz", "Willow"):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(Pt(150), Pt(80), Pt(630), Pt(200)).text = label
    source = tmp_path / "raw.pptx"
    deck.save(source)
    face_pdf = preview_native(source, tmp_path / "faces.pdf", 2)
    out = tmp_path / "imposed.pdf"
    impose(face_pdf, out)
    with pdfium.PdfDocument(out) as pdf:
        for i, label in enumerate(("Quartz", "Willow")):
            assert pdf[i].get_textpage().get_text_range().count(label) == 2
