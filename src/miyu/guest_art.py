"""Editable vector lettering and cropped paper-cut figures for the playful-night profile."""

from __future__ import annotations

from math import cos, pi, radians, sin, tau
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Mm, Pt

from .identity import EAST, LATIN, SCALE, Brief, Layout, Style, width
from .printart import add, tag


def _clip(points):
    # Intersect before writing native paths so no off-canvas artefacts survive export.
    for axis, bound, sign in ((0, 0, 1), (0, 1200, -1), (1, 0, 1), (1, 600, -1)):
        result = []
        for i, p in enumerate(points):
            a = points[i - 1]
            inside = (p[axis] - bound) * sign >= 0
            if inside != ((a[axis] - bound) * sign >= 0):
                t = (bound - a[axis]) / (p[axis] - a[axis])
                result.append(tuple(a[j] + (p[j] - a[j]) * t for j in (0, 1)))
            if inside:
                result.append(p)
        points = result
    return points


def _native(slide, name, color, points, gradient=None):
    poly = _clip(points)
    if len(poly) < 3:
        return
    x, y = map(min, zip(*poly, strict=True))
    coords = [(round((a - x) * 100), round((b - y) * 100)) for a, b in poly]
    shape = slide.shapes.build_freeform(*coords[0], scale=SCALE * 12700 / 100)
    shape.add_line_segments(coords[1:], close=True)
    obj = shape.convert_to_shape(Pt(x * SCALE), Pt(y * SCALE))
    obj.name = name
    obj.shadow.inherit = False
    obj.line.fill.background()
    obj.fill.solid()
    obj.fill.fore_color.rgb = RGBColor.from_string(color)
    if gradient:
        sp = obj._element.spPr
        brush = sp.find(tag("a:solidFill"))
        fill = OxmlElement("a:gradFill")
        stops = add(fill, "a:gsLst")
        for i, c in enumerate((color, *gradient)):
            add(add(stops, "a:gs", pos=round(i * 100000 / len(gradient))), "a:srgbClr", val=c)
        add(fill, "a:lin", ang=0, scaled=1)
        sp.replace(brush, fill)


def _ellipse(x, y, rx, ry, angle=0):
    a = radians(angle)
    for j in range(128):
        v = j * tau / 128
        u, w = rx * cos(v), ry * sin(v)
        yield x + u * cos(a) - w * sin(a), y + w * cos(a) + u * sin(a)


def _curve(start, *steps):
    p = start
    line = [p]
    for a, b, c in steps:
        for i in range(1, 23):
            t = i / 22
            r = 1 - t
            line.append(
                tuple(
                    p[k] * r**3 + 3 * a[k] * t * r * r + 3 * b[k] * r * t * t + c[k] * t**3
                    for k in (0, 1)
                )
            )
        p = c
    return line


def _capsule(x, y, length, thick, degrees):
    a = radians(degrees)
    r = thick / 2
    d = max(0, length / 2 - r)
    for side in (1, -1):
        for i in range(21):
            t = a - pi / 2 + i * pi / 20
            yield x + side * (d * cos(a) + r * cos(t)), y + side * (d * sin(a) + r * sin(t))


def _eyes(slide, x, y, sep, length, thick, angle):
    for side in (-1, 1):
        x0 = x + side * sep / 2 * cos(radians(angle))
        y0 = y + side * sep / 2 * sin(radians(angle))
        _native(slide, "Mask • eye", "000000", list(_capsule(x0, y0, length, thick, 90 + angle)))


def _scenery(s, palette, span):
    p = palette
    # Secondary patterns are elastic. Keep the reading corridor clean.
    offset = min(42, max(0, (span - 680) * 0.16))
    pink = _curve(
        (149, 55),
        ((169, 36), (187, 44), (196, 75)),
        ((210, 110), (225, 155), (211, 168)),
        ((190, 188), (92, 150), (90, 125)),
        ((88, 109), (120, 84), (149, 55)),
    )
    _native(s, "Character • berry", p.pink, [(x - offset, y - 9) for x, y in pink])
    _eyes(s, 172 - offset, 93, 28, 23, 12, 10)
    cloud = _curve(
        (1056, 87),
        ((1054, 38), (1117, 4), (1162, 37)),
        ((1212, 22), (1255, 79), (1232, 116)),
        ((1267, 181), (1200, 219), (1155, 186)),
        ((1125, 219), (1086, 183), (1080, 175)),
        ((1010, 183), (1004, 106), (1056, 87)),
    )
    _native(s, "Character • cloud", p.blue, [(x + offset * 0.65, y - 4) for x, y in cloud])
    _eyes(s, 1123 + offset * 0.65, 109, 46, 62, 24, 9)
    _native(
        s, "Character • pearl", "FFFFFF", list(_ellipse(50 - offset * 0.55, 612, 192, 166, -30))
    )
    _eyes(s, 100 - offset * 0.55, 523, 76, 87, 33, -31)
    _native(s, "Character • leaf", p.mint, list(_ellipse(1150 + offset * 0.55, 626, 204, 186, 22)))
    _eyes(s, 1096 + offset * 0.55, 523, 87, 92, 34, 24)
    _native(s, "Fleck", p.orange, list(_capsule(928, 491, 37, 19, -55)))
    _native(s, "Fleck", p.blue, list(_capsule(272, 525, 16, 16, 0)))
    _native(s, "Fleck", p.aqua, list(_capsule(54, 387, 28, 14, 49)))
    _native(s, "Fleck", p.mint, list(_capsule(964, 106, 16, 16, 0)))
    _native(s, "Fleck", p.pink, list(_capsule(1144, 339, 18, 18, 0)))
    for angle, c in zip((12, 102, 192, 282), (p.aqua, p.blue, p.pink, p.orange), strict=True):
        u = radians(angle)
        _native(s, "Spark", c, list(_capsule(253 + 14 * cos(u), 139 + 14 * sin(u), 14, 8, angle)))


def _swoosh(s, p, layout):
    # Two joined pen strokes with a shallow return at their meet.
    full = min(565, max(365, layout.span * 0.79))
    if layout.sub:
        full = min(560, max(374, width(layout.sub, layout.second_size) * 1.1))
    x0 = 600 - full / 2
    poly = _curve(
        (0, 11),
        ((20, 1), (203, -13), (263, -12)),
        ((286, -11), (285, -4), (280, 0)),
        ((386, -15), (514, -11), (562, -5)),
        ((573, -3), (572, 7), (561, 6)),
        ((458, -2), (398, -1), (270, 11)),
        ((255, 12), (247, 8), (257, 1)),
        ((181, 3), (80, 9), (6, 21)),
        ((-2, 22), (-6, 14), (0, 11)),
    )
    _native(
        s,
        "Brush • spectrum",
        p.blue,
        [(x0 + x * full / 570, layout.accent + y) for x, y in poly],
        ("498BFE", p.aqua, p.mint),
    )


def _text(slide, role, text, x, y, w, size, tracking=0, italic=False):
    h = size * 1.31
    box = slide.shapes.add_textbox(
        Pt((x - w / 2) * SCALE), Pt((y - h / 2) * SCALE), Pt(w * SCALE), Pt(h * SCALE)
    )
    box.name = role
    tf = box.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    par = tf.paragraphs[0]
    par.alignment = PP_ALIGN.CENTER
    par.space_before = par.space_after = Pt(0)
    run = par.add_run()
    run.text = text
    f = run.font
    f.name = LATIN
    f.size = Pt(size * SCALE)
    f.bold = True
    f.italic = italic
    f.color.rgb = RGBColor(255, 255, 255)
    rp = run._r.get_or_add_rPr()
    rp.set("lang", "zh-CN")
    rp.set("altLang", "en-US")
    if tracking:
        rp.set("spc", str(round(tracking * SCALE * 100)))
    add(rp, "a:ea", typeface=EAST)
    add(rp, "a:cs", typeface=LATIN)


def _heading(slide, p, brief, control):
    if control:
        for role, label, y, cap in [
            ("Event", brief.event, 97, 58),
            ("Edition", brief.edition, 507, 44),
        ]:
            size = min(cap, 580 / width(label, 1))
            if size < 23:
                raise ValueError("活动名称或场次过长")
            _text(slide, role, label, 600, y, 650, size, italic=role == "Edition")
        return
    a, b = width(brief.event, 46), width(brief.edition, 37)
    ratio = min(1, 566 / (a + b))
    if ratio < 0.62:
        raise ValueError("请提供简短的活动名称和场次")
    a, b = a * ratio, b * ratio
    mid = 600 + (a - b) / 2
    _text(slide, "Event", brief.event, mid - 28 - a / 2, 88, a + 32, 46 * ratio)
    _native(slide, "Edition • marker", p.mint, list(_capsule(mid, 89, 30, 7, -66)))
    _text(slide, "Edition", brief.edition, mid + 28 + b / 2, 88, b + 36, 37 * ratio, italic=True)


def save_faces(brief: Brief, style: Style, plans: list[Layout], target: Path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Mm(180), Mm(90)
    for plan in plans:
        s = prs.slides.add_slide(prs.slide_layouts[6])
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = RGBColor(0, 0, 0)
        _scenery(s, style, plan.span)
        _heading(s, style, brief, plan.route == "single-line")
        _swoosh(s, style, plan)
        _text(
            s, "Identity", plan.main, 600 + plan.shift, plan.center, 1056, plan.size, plan.tracking
        )
        if plan.sub:
            _text(
                s,
                "Secondary",
                plan.sub,
                600 + plan.second_shift,
                plan.second_center,
                810,
                plan.second_size,
                italic=plan.identity.role == "bilingual",
            )
        s.notes_slide.notes_text_frame.text = plan.identity.raw
    with target.open("xb") as f:
        prs.save(f)
