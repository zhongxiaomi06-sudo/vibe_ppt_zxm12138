"""Regression tests for local ingestion. All documents are created under pytest's tmp_path."""

import base64
import io
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pptx import Presentation
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from miyu.sources import SourceError, read_sources


def test_reading_order_chunking_and_no_code_execution(tmp_path):
    notes = tmp_path / "讲义.md"
    text = "甲" * 1500 + "。" + "乙" * 2100
    notes.write_text(text, encoding="utf-8-sig")
    script = tmp_path / "example.py"
    script.write_text("raise Exception('do not run')", encoding="utf-8")
    (tmp_path / "private.txt").write_text("unrequested", encoding="utf-8")
    items = read_sources(iter([notes, str(script)]))
    assert [s.id for s in items] == ["s1", "s2", "s3", "s4"]
    assert "".join(s.text for s in items[:3]) == text
    assert items[0].text.endswith("。")
    assert all(len(s.text) <= 2000 for s in items)
    assert items[1].label == "讲义.md · 片段 2"
    assert items[-1].text == script.read_text()
    assert items[-1].label == "example.py"


def test_csv(tmp_path):
    csv = tmp_path / "实验.CSV"
    csv.write_text(
        '时间,变化率（%）\r\n"前,期",-2.6\r\n\r\n中期,0\r\n后期,1.25e1', encoding="utf-8-sig"
    )
    [data] = read_sources([csv])
    assert data.chart.name == "变化率（%）"
    assert data.chart.labels == ["前,期", "中期", "后期"]
    assert data.chart.values == [-2.6, 0, 12.5]


@pytest.mark.parametrize(
    "rows",
    [
        "A,1",
        "A,1\nA,2",
        "A,NaN\nB,2",
        "A,1e9999\nB,3",
        "A,-inf\nB,4",
        "A,1e-500\nB,3",
        "A,999999999999999999999\nB,1",
        "A,35%\nB,40%",
        "A,23\nB,4,5",
        "A,\nB,2",
        "A,=1+2\nB,0",
        "=x,0\nY,1",
        "a" * 21 + ",1\nb,1",
        "\n".join(f"{n},4.2" for n in range(11)),
    ],
)
def test_reject_invalid_chart(tmp_path, rows):
    csv = tmp_path / "bad.csv"
    csv.write_text("类别,量\n" + rows, encoding="utf-8")
    with pytest.raises(SourceError):
        read_sources([csv])


def test_png_preserves_aspect_and_alpha_but_removes_metadata(tmp_path):
    path = tmp_path / "a.png"
    meta = PngInfo()
    meta.add_text("Author", "private")
    Image.new("RGBA", (2400, 1200), (55, 97, 19, 120)).save(path, pnginfo=meta)
    [source] = read_sources([path])
    blob = base64.b64decode(source.image, validate=True)
    assert b"private" not in blob
    with Image.open(io.BytesIO(blob)) as image:
        assert image.size == (1800, 900)
        assert image.getpixel((100, 50))[3] == 120


def test_jpeg_rotates_and_removes_exif(tmp_path):
    path = tmp_path / "b.jpg"
    meta = Image.Exif()
    meta[274] = 6  # rotate 90° clockwise
    meta[315] = "Private author"
    Image.new("RGB", (12, 6)).save(path, exif=meta)
    [source] = read_sources([path])
    with Image.open(io.BytesIO(base64.b64decode(source.image))) as image:
        assert image.size == (6, 12)
        assert not image.getexif()


def test_docx_reads_body_only(tmp_path):
    path = tmp_path / "论文.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            """
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <w:body>
            <w:p><w:r><w:t>摘要</w:t></w:r><w:r><w:t>内容</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>证据</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
            </w:body>
        </w:document>""",
        )
        archive.writestr("word/comments.xml", "<author>private</author>")
    [source] = read_sources([path])
    assert source.text == "摘要内容\n证据"


def test_docx_rejects_dtd_and_suspicious_compression(tmp_path):
    path = tmp_path / "ignore.docx"
    for data in [
        '<!DOCTYPE d [<!ENTITY e "no">]><d><p><t>&e;</t></p></d>',
        "<d><p><t>" + "a" * 600_000 + "</t></p></d>",
    ]:
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", data)
        with pytest.raises(SourceError, match="无法解析|压缩比"):
            read_sources([path])


def test_pptx_obeys_presentation_order_and_skips_notes(tmp_path):
    path = tmp_path / "原稿.pptx"
    doc = Presentation()
    for title in ["研究目标", "选题理由"]:
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        slide.shapes.add_textbox(100, 100, 1000, 500).text = title
        slide.notes_slide.notes_text_frame.text = "private"
    slides = doc.slides._sldIdLst
    slides.insert(0, slides[-1])
    doc.save(path)
    items = read_sources([path])
    assert [s.text for s in items] == ["选题理由", "研究目标"]
    assert [s.label for s in items] == ["原稿.pptx · 第 1 页", "原稿.pptx · 第 2 页"]


def test_pdf_page_numbers_and_reject_encrypted(tmp_path):
    path = tmp_path / "lecture.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=400, height=400)
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 15 Tf 20 350 Td (Lecture Notes) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(path)
    [source] = read_sources([path])
    assert source.text == "Lecture Notes"
    assert source.label == "lecture.pdf · 第 2 页"
    writer.encrypt("local-test")
    writer.write(path)
    with pytest.raises(SourceError, match="加密"):
        read_sources([path])


def test_refuse_empty_directory_symlink_missing_and_excess(tmp_path):
    good = tmp_path / "good.md"
    good.write_text("资料", encoding="utf-8")
    alias = tmp_path / "link.md"
    alias.symlink_to(good)
    directory = tmp_path / "directory.md"
    directory.mkdir()
    for paths in [[], [directory], [alias], [tmp_path / "missing.txt"], [good] * 65]:
        with pytest.raises(SourceError) as error:
            read_sources(paths)
        assert str(tmp_path) not in str(error.value)
    with good.open("wb") as stream:
        stream.truncate(16 * 1024 * 1024 + 1)
    with pytest.raises(SourceError, match="16 MiB"):
        read_sources([good])


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("empty.txt", b""),
        ("blank.md", b" \n "),
        ("data.txt", b"\x00"),
        ("wrong.txt", b"\xff"),
        ("bad.jpg", b"private"),
        ("bad.pdf", b"private"),
        ("bad.pptx", b"private"),
        ("bad.docx", b"private"),
        ("bad.zip", b"private"),
    ],
)
def test_failed_batch_has_no_partial_return_or_content_in_message(tmp_path, name, data):
    valid = tmp_path / "valid.md"
    valid.write_text("not returned", encoding="utf-8")
    file = tmp_path / name
    file.write_bytes(data)
    with pytest.raises(SourceError) as error:
        read_sources([valid, file])
    assert name in str(error.value)
    assert "private" not in str(error.value)


def test_csv_missing_header_must_not_drop_first_observation(tmp_path):
    path = tmp_path / "raw.csv"
    path.write_text("first,123\nsecond,456\nthird,789", encoding="utf-8")
    with pytest.raises(SourceError, match="表头"):
        read_sources([path])


def test_disallow_urls_without_logging_query():
    with pytest.raises(SourceError, match="网址") as error:
        read_sources(["https://example.invalid/notes.txt?token=private"])
    assert "private" not in str(error.value)


def test_pdf_refuses_large_page_stream_and_restores_parser_limits(tmp_path):
    import pypdf

    config = pypdf.get_configuration()
    path = tmp_path / "dense.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    content = DecodedStreamObject()
    content.set_data(b" " * (2 * 1024 * 1024 + 1))
    page[NameObject("/Contents")] = writer._add_object(content.flate_encode())
    writer.write(path)
    with pytest.raises(SourceError, match="页面内容过大"):
        read_sources([path])
    assert pypdf.get_configuration() == config


def test_reject_animation_and_excess_pixels_before_converting(tmp_path):
    path = tmp_path / "image.png"
    Image.new("RGB", (20, 10), "red").save(
        path, save_all=True, append_images=[Image.new("RGB", (20, 10), "blue")]
    )
    with pytest.raises(SourceError, match="静态"):
        read_sources([path])
    Image.new("1", (5000, 4001)).save(path)
    with pytest.raises(SourceError, match="像素"):
        read_sources([path])
