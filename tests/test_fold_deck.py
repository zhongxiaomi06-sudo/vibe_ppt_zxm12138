"""Use only synthetic guest_art output to verify the editable print layout."""

from copy import deepcopy
from hashlib import sha256

import pypdfium2 as pdfium
import pytest
from PIL import ImageChops, ImageStat
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Mm

from miyu.fold_deck import fold_deck
from miyu.guest_art import save_faces
from miyu.identity import Brief, Style, propose
from miyu.impose import impose
from miyu.preview import PreviewError, _office, preview_native
from miyu.printart import tag


@pytest.fixture
def faces(tmp_path):
    p = tmp_path / "sample.pptx"
    b = Brief(event="色彩", edition="2026", guests=["小紫", "晨星 Star"])
    save_faces(b, Style(), [propose(g)[1] for g in b.guests], p)
    return p


def test_editable_panels(faces, tmp_path):
    target = tmp_path / "sub" / "edit.pptx"
    meta = fold_deck(faces, target)
    assert meta["pages"] == 2
    assert meta["source_sha256"] == sha256(faces.read_bytes()).hexdigest()
    assert meta["output_sha256"] == sha256(target.read_bytes()).hexdigest()
    src, out = Presentation(faces), Presentation(target)
    assert (out.slide_width, out.slide_height) == (Mm(210), Mm(297))
    for page, original in zip(out.slides, src.slides, strict=True):
        ids = [e.get("id") for e in page._element.iter(tag("p:cNvPr"))]
        assert len(ids) == len(set(ids))
        assert page.notes_slide.notes_text_frame.text == original.notes_slide.notes_text_frame.text
        groups = [s for s in page.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
        assert [s.rotation for s in groups] == [180, 0]
        for g, y in zip(groups, (58.5, 148.5), strict=True):
            assert (g.left, g.top, g.width, g.height) == tuple(map(Mm, (15, y, 180, 90)))
            for old, new in zip(original.shapes, list(g.shapes)[1:], strict=True):
                assert old.name == new.name
                assert old.text == new.text
                expected = deepcopy(old._element.spPr)
                if g.rotation == 180:
                    for fill in expected.iter(tag("a:gradFill")):
                        fill.set("rotWithShape", "0")
                        fill.find(tag("a:lin")).set("ang", "10800000")
                assert expected.xml == deepcopy(new._element.spPr).xml
                if old.has_text_frame:
                    assert old._element.txBody.xml == new._element.txBody.xml
            assert list(g._element.iter(tag("a:gradFill")))
            assert any(r.get("spc") for r in g._element.iter(tag("a:rPr")))
        marks = [s for s in page.shapes if s.name == "折线"]
        assert [s.top for s in marks] == [Mm(y) for y in [58.5, 148.5, 238.5] for _ in range(2)]
        assert len(list(page._element.iter(tag("a:custDash")))) == 7
        assert next(s.top for s in page.shapes if s.name == "胶粘参考线") == Mm(271.5)
        groups[0].shapes[-1].text = "Updated"
        assert groups[1].shapes[-1].text != "Updated"


def test_rejection_and_overwrite(faces, tmp_path):
    target = tmp_path / "existing.pptx"
    target.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        fold_deck(faces, target)
    assert target.read_bytes() == b"keep"
    src = Presentation(faces)
    src.slides[0].shapes.add_group_shape()
    other = tmp_path / "other.pptx"
    src.save(other)
    with pytest.raises(ValueError, match="自由形状"):
        fold_deck(other, tmp_path / "bad.pptx")
    src.slide_width = Mm(190)
    src.save(other)
    with pytest.raises(ValueError, match="180"):
        fold_deck(other, tmp_path / "bad.pptx")
    assert not (tmp_path / "bad.pptx").exists()


def test_impress_matches_vector_imposition(faces, tmp_path):
    try:
        _office()
    except PreviewError:
        pytest.skip("Requires local LibreOffice")
    target = tmp_path / "edit.pptx"
    fold_deck(faces, target)
    expected = tmp_path / "expected.pdf"
    impose(preview_native(faces, tmp_path / "faces.pdf", 2), expected)
    rendered = preview_native(target, tmp_path / "actual.pdf", 2)
    with pdfium.PdfDocument(expected) as reference, pdfium.PdfDocument(rendered) as measured:
        for i in range(2):
            images = [
                pdf[i].render(scale=6 * 25.4 / 72).to_pil().convert("RGB")
                for pdf in [reference, measured]
            ]
            # Neither the black bleed nor the marks may cast shadows on the white paper.
            for point in ((75, 800), (1184, 800), (300, 1447)):
                assert images[1].getpixel(point) == (255, 255, 255)
            for y in (351, 891):
                parts = [im.crop((90, y, 1170, y + 540)) for im in images]
                error = ImageStat.Stat(ImageChops.difference(*parts)).mean
                assert max(error) < 0.6
