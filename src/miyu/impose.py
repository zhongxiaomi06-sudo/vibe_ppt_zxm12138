"""Vector imposition of one 2:1 face per person onto foldable A4 desk cards."""

from __future__ import annotations

import io
import os
import re
from contextlib import closing
from hashlib import sha256
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, RectangleObject
from pypdfium2 import raw

_PT = 72 / 25.4
_PAPER = (210, 297)
_FACE = (180, 90)
_WING = 45
_BLEED = 2
_GLUE = 12
_X = (_PAPER[0] - _FACE[0]) / 2
_Y = (_PAPER[1] - 2 * (_WING + _FACE[1])) / 2
_CENTER = _PAPER[1] / 2
_FOLDS = (_CENTER - _FACE[1], _CENTER, _CENTER + _FACE[1])


def _points(*mm):
    return tuple(v * _PT for v in mm)


def _numbers(*mm):
    return " ".join(f"{v:.7f}" for v in _points(*mm))


def _guides(background):
    """All positions here use millimetres from the lower left of the A4 sheet."""
    width, height = _PAPER
    rgb = " ".join(f"{b / 255:.8f}" for b in bytes.fromhex(background))
    fill = _numbers(_X - _BLEED, _FOLDS[0] - _BLEED, _FACE[0] + 2 * _BLEED, 2 * (_FACE[1] + _BLEED))
    commands = [f"q {rgb} rg {fill} re f Q", f"q 0 G {_numbers(0.16)} w 0 J"]

    def line(x, y, a, b):
        commands.append(f"{_numbers(x, y)} m {_numbers(a, b)} l S")

    # Trim marks stay outside the net, leaving space for the lateral colour bleed.
    for y in (_Y, height - _Y):
        line(7, y, _X - 3, y)
        line(width - _X + 3, y, width - 7, y)
    for x in (_X, width - _X):
        line(x, 6, x, _Y - 2.5)
        line(x, height - _Y + 2.5, x, height - 6)
    commands.append(f"[{_numbers(1.2, 0.75)}] 0 d")
    for y in _FOLDS:
        line(6, y, _X - 2.5, y)
        line(width - _X + 2.5, y, width - 6, y)
    commands.append(f".57 G {_numbers(0.13)} w [{_numbers(0.6, 1.35)}] 0 d")
    line(_X + 4, _Y + _GLUE, width - _X - 4, _Y + _GLUE)
    commands.append("Q")
    return commands


def _stream(writer, content, **entries):
    stream = DecodedStreamObject()
    for key, value in entries.items():
        stream[NameObject("/" + key)] = value
    stream.set_data(content)
    return writer._add_object(stream.flate_encode())


def _sheet(writer, face, background, number):
    if face.rotation:
        face.transfer_rotation_to_content()
    box = face.cropbox
    w, h = float(box.width), float(box.height)
    # Impress can round the source dimensions independently to hundredths of a mm.
    if not (isfinite(w) and isfinite(h) and min(w, h) > 0 and abs(w / h - 2) < 0.001):
        raise ValueError(f"第 {number} 页需为宽高比 2∶1 的单面 PDF")
    contents = face.get_contents()
    if contents is None or not contents.get_data().strip():
        raise ValueError(f"第 {number} 页缺少画面内容")
    res = face.get_inherited("/Resources", DictionaryObject()).get_object()
    entries = {
        "Type": NameObject("/XObject"),
        "Subtype": NameObject("/Form"),
        "BBox": RectangleObject(tuple(box)),
        "Resources": res.clone(writer),
    }
    if "/Group" in face:
        entries["Group"] = face["/Group"].clone(writer)
    # Reuse the same Form for both faces. No PDF-to-image round trip or font substitution.
    form = _stream(writer, contents.get_data(), **entries)
    pw, ph = _points(*_PAPER)
    dst = writer.add_blank_page(width=pw, height=ph)
    dst.cropbox = RectangleObject((0, 0, pw, ph))
    dst.trimbox = RectangleObject(_points(_X, _Y, _PAPER[0] - _X, _PAPER[1] - _Y))
    dst.bleedbox = RectangleObject(
        _points(_X - _BLEED, _Y, _PAPER[0] - _X + _BLEED, _PAPER[1] - _Y)
    )
    dst["/Resources"][NameObject("/XObject")] = DictionaryObject({NameObject("/Face"): form})
    commands = _guides(background)
    scale = min(_FACE[0] * _PT / w, _FACE[1] * _PT / h)
    cx, cy = float(box.left) + w / 2, float(box.bottom) + h / 2
    for direction in (1, -1):
        # Centering also handles a source whose CropBox does not begin at (0, 0).
        factor = direction * scale
        dx = pw / 2 - factor * cx
        dy = ph / 2 - direction * _FACE[1] * _PT / 2 - factor * cy
        commands.append(f"q {factor:.12f} 0 0 {factor:.12f} {dx:.8f} {dy:.8f} cm /Face Do Q")
    dst[NameObject("/Contents")] = _stream(writer, ("\n".join(commands) + "\n").encode("ascii"))


def _verify(data, count):
    """Measure the written transforms and panel boundaries with a separate reader."""
    pages = PdfReader(io.BytesIO(data)).pages
    with pdfium.PdfDocument(data) as pdf:
        if len(pdf) != count:
            raise ValueError("拼版 PDF 页数不符")
        for i in range(count):
            # PDFium's object bounds cover only painted ink, not transparent
            # margins. Apply its actual placement to the serialized Form box.
            box = pages[i]["/Resources"]["/XObject"]["/Face"]["/BBox"]
            with closing(pdf[i]) as page:
                if any(
                    abs(a - b) > 0.02
                    for a, b in zip(page.get_size(), _points(*_PAPER), strict=True)
                ):
                    raise ValueError("拼版纸张尺寸不符")
                forms = list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_FORM], max_depth=1))
                if len(forms) != 2:
                    raise ValueError(f"第 {i + 1} 页正反面数量不符")
                for form, sign, y in zip(forms, (1, -1), _FOLDS[:2], strict=True):
                    m = form.get_matrix()
                    bounds = _points(_X, y, _X + _FACE[0], y + _FACE[1])
                    if (
                        m.a * sign <= 0
                        or m.a != m.d
                        or m.b
                        or m.c
                        or any(
                            abs(a - b) > 0.16 for a, b in zip(m.on_rect(*box), bounds, strict=True)
                        )
                    ):
                        raise ValueError(f"第 {i + 1} 页正反面的方向或定位不符")


def impose(source: Path, target: Path, *, background: str = "000000") -> dict:
    """Impose a trusted, local Impress export. Publish a verified new PDF only."""
    source, target = Path(source), Path(target)
    if not isinstance(background, str) or not re.fullmatch("[0-9a-fA-F]{6}", background):
        raise ValueError("出血底色应为六位十六进制 RGB")
    if source.suffix.lower() != ".pdf" or target.suffix.lower() != ".pdf":
        raise ValueError("输入与目标都必须是 PDF")
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    original = source.read_bytes()
    reader = PdfReader(io.BytesIO(original))
    if reader.is_encrypted or not reader.pages:
        raise ValueError("需要未加密、非空的单面 PDF")
    writer = PdfWriter()
    writer.pdf_header = "%PDF-1.7"
    preferences = writer.create_viewer_preferences()
    preferences.print_scaling = "/None"
    preferences.duplex = "/Simplex"
    for index, page in enumerate(reader.pages, 1):
        _sheet(writer, page, background, index)
    output = io.BytesIO()
    writer.write(output)
    data = output.getvalue()
    count = len(reader.pages)
    _verify(data, count)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as scratch:
        candidate = Path(scratch) / "print.pdf"
        with candidate.open("xb") as dest:
            dest.write(data)
            dest.flush()
            os.fsync(dest.fileno())
        os.link(candidate, target)
    return {
        "pdf": str(target),
        "pages": count,
        "paper_mm": list(_PAPER),
        "face_mm": list(_FACE),
        "trim_mm": [_FACE[0], 2 * (_WING + _FACE[1])],
        "folds_from_top_mm": list(_FOLDS),
        "bleed_mm": _BLEED,
        "glue_from_bottom_mm": _GLUE,
        "source_sha256": sha256(original).hexdigest(),
        "output_sha256": sha256(data).hexdigest(),
    }
