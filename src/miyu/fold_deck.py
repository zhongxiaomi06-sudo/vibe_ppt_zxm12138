"""Impose trusted guest_art faces as two independently editable groups per sheet."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Mm

from .impose import _BLEED, _FACE, _FOLDS, _GLUE, _PAPER, _X, _Y
from .printart import NS, add, tag


def _plain(shape):
    # Impress can import the theme shadow even with an empty effectLst.
    # These print marks have explicit ink and stroke and need no theme.
    style = shape._element.find(tag("p:style"))
    if style is not None:
        shape._element.remove(style)


def _black(shapes, name, x, y, w, h):
    rect = shapes.add_shape(MSO_SHAPE.RECTANGLE, Mm(x), Mm(y), Mm(w), Mm(h))
    rect.name = name
    rect.fill.solid()
    rect.fill.fore_color.rgb = RGBColor(0, 0, 0)
    rect.line.fill.background()
    _plain(rect)


def _guides(slide):
    width, height = _PAPER

    def mark(name, x, y, x2, y2, dash=None, stroke=0.16, grey=0):
        s = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Mm(x), Mm(y), Mm(x2), Mm(y2))
        s.name = name
        _plain(s)
        s.line.width = Mm(stroke)
        s.line.color.rgb = RGBColor(grey, grey, grey)
        ln = s._element.spPr.get_or_add_ln()
        ln.set("cap", "flat")
        if dash:
            d, sp = (round(n * 100000 / stroke) for n in dash)
            add(add(ln, "a:custDash"), "a:ds", d=d, sp=sp)

    for y in (_Y, height - _Y):
        mark("裁切", 7, y, _X - 3, y)
        mark("裁切", width - _X + 3, y, width - 7, y)
    for x in (_X, width - _X):
        mark("裁切", x, 6, x, _Y - 2.5)
        mark("裁切", x, height - _Y + 2.5, x, height - 6)
    for y in _FOLDS:
        mark("折线", 6, y, _X - 2.5, y, (1.2, 0.75))
        mark("折线", width - _X + 2.5, y, width - 6, y, (1.2, 0.75))
    glue = height - _Y - _GLUE
    mark("胶粘参考线", _X + 4, glue, width - _X - 4, glue, (0.6, 1.35), 0.13, 145)


def _panel(slide, src, rear):
    group = slide.shapes.add_group_shape()
    group.name = "背面" if rear else "正面"
    # A full-size first child fixes the group coordinate system at (0,0)..(180,90).
    _black(group.shapes, "底色", 0, 0, *_FACE)
    last = group.shapes[0].shape_id
    for shape in src.shapes:
        if shape.shape_type not in (MSO_SHAPE_TYPE.FREEFORM, MSO_SHAPE_TYPE.TEXT_BOX):
            raise ValueError("仅支持原生自由形状与文本框")
        clone = deepcopy(shape._element)
        if any(
            k.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}")
            for node in clone.iter()
            for k in node.attrib
        ):
            raise ValueError("单面不支持外部关联、图片或链接")
        if rear:
            # Impress rotates the group paths but leaves the linear brush in page
            # coordinates. Declare that frame explicitly and turn the brush too.
            for fill in clone.iter(tag("a:gradFill")):
                axis = fill.find(tag("a:lin"))
                if axis is not None:
                    fill.set("rotWithShape", "0")
                    angle = int(axis.get("ang", "0"))
                    axis.set("ang", str((angle + 180 * 60000) % (360 * 60000)))
        last += 1
        clone.find("p:nvSpPr/p:cNvPr", NS).set("id", str(last))
        group._element.append(clone)
    group.left = Mm(_X)
    group.top = Mm(_FOLDS[0 if rear else 1])
    group.rotation = 180 if rear else 0


def fold_deck(source: Path, target: Path) -> dict:
    """Produce a fresh A4 native presentation, preserving the source and existing files."""
    source, target = Path(source), Path(target)
    if source.suffix.lower() != ".pptx" or target.suffix.lower() != ".pptx":
        raise ValueError("输入与输出须为 PPTX")
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    data = source.read_bytes()
    faces = Presentation(BytesIO(data))
    if not len(faces.slides) or (faces.slide_width, faces.slide_height) != tuple(map(Mm, _FACE)):
        raise ValueError("需要非空 180×90 mm 单面 PPTX")
    out = Presentation()
    out.slide_width, out.slide_height = map(Mm, _PAPER)
    for i, src in enumerate(faces.slides, 1):
        rgb = src._element.find("p:cSld/p:bg/p:bgPr/a:solidFill/a:srgbClr", NS)
        if rgb is None or rgb.get("val") != "000000" or not len(src.shapes):
            raise ValueError(f"第 {i} 页必须有黑底和内容")
        slide = out.slides.add_slide(out.slide_layouts[6])
        _black(
            slide.shapes,
            "出血",
            _X - _BLEED,
            _FOLDS[0] - _BLEED,
            _FACE[0] + 2 * _BLEED,
            2 * (_FACE[1] + _BLEED),
        )
        _guides(slide)
        for rear in (True, False):
            _panel(slide, src, rear)
        if src.has_notes_slide:
            slide.notes_slide.notes_text_frame.text = src.notes_slide.notes_text_frame.text
    stream = BytesIO()
    out.save(stream)
    payload = stream.getvalue()
    verified = Presentation(BytesIO(payload))
    for i, page in enumerate(verified.slides, 1):
        ids = [e.get("id") for e in page._element.iter(tag("p:cNvPr"))]
        groups = [s for s in page.shapes if s.shape_type == MSO_SHAPE_TYPE.GROUP]
        if len(ids) != len(set(ids)) or [g.rotation for g in groups] != [180, 0]:
            raise ValueError(f"第 {i} 页分组或标识不正确")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as file:
        file.write(payload)
    return {
        "pptx": str(target),
        "pages": len(verified.slides),
        "paper_mm": list(_PAPER),
        "face_mm": list(_FACE),
        "folds_from_top_mm": list(_FOLDS),
        "groups_per_page": 2,
        "source_sha256": sha256(data).hexdigest(),
        "output_sha256": sha256(payload).hexdigest(),
    }
