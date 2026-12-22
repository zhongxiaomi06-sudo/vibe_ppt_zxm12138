"""Compile a validated semantic deck to ordinary editable PowerPoint objects."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from pptx import Presentation
from pptx.util import Pt

from .canvas import THEMES, Canvas, H, W
from .models import Deck, Slide
from .typography import LayoutError


def default_font() -> str:
    return {"darwin": "PingFang SC", "win32": "Microsoft YaHei"}.get(
        sys.platform, "Noto Sans CJK SC"
    )


class _Page:
    def __init__(self, deck: Deck, canvas: Canvas, page: Slide, number: int):
        self.d = deck
        self.s = page
        self.c = canvas
        self.t = THEMES[deck.theme]
        self.n = number
        self.index = {s.id: s for s in deck.sources}

    def folio(self, dark=False, narrow=False):
        t, c, s = self.t, self.c, self.s
        ink = t.light if dark else t.accent
        color = "EFEEEB" if dark else t.mute
        width = 345 if narrow else 750
        label = s.kicker or self.d.title.replace("\n", " ")
        if not s.kicker and s.layout == "cover":
            label = "M I Y U     /     秘语"
        if len(label) > 40 and not s.kicker:
            label = label[:38] + "…"
        c.text("section", label, 48, 34, width, 41, 13, ink, minimum=10, bold=True)
        if not narrow:
            c.text(
                "number",
                f"{self.n:02d}   /   {len(self.d.slides):02d}",
                814,
                34,
                98,
                22,
                12,
                color,
                minimum=10,
                bold=True,
                right=True,
            )
        elif s.layout != "cover":
            c.text(
                "number",
                f"{self.n:02d}   /   {len(self.d.slides):02d}",
                48,
                488,
                96,
                23,
                12,
                color,
                minimum=10,
                bold=True,
            )
        sources = [self.index[ref] for ref in s.refs]
        notes = [s.notes] if s.notes else []
        if sources:
            notes.append("资料来源")
            notes.extend(f"[{a.id}] {a.label}" + (f"\n{a.url}" if a.url else "") for a in sources)
        if notes:
            c.slide.notes_slide.notes_text_frame.text = "\n\n".join(notes)
        if sources and s.layout not in {"closing", "cover"}:
            labels = "  ·  ".join(dict.fromkeys(a.label for a in sources))
            if not narrow and len(labels) <= 60:
                c.text("source", labels, 48, 492, 862, 28, 10, color, minimum=9)
            elif narrow and len(labels) <= 28:
                c.text("source", labels, 146, 490, 239, 31, 10, color, minimum=9, right=True)

    def cover(self):
        s, c, t = self.s, self.c, self.t
        c.background("000000" if s.visual else t.night)
        self.folio(True, True)
        if s.visual:
            c.picture(self.index[s.visual], 448, 0, 512, 540)
        else:
            c.orbit(704, 265, 194, t.light, 27)
        w = 380 if s.visual else 443
        c.text(
            "title",
            s.title,
            48,
            110,
            w,
            221 if s.body else 301,
            60,
            "FFFFFF",
            minimum=26,
            bold=True,
            leading=1.22,
            center=True,
        )
        if s.body:
            c.text("body", s.body, 49, 348, w - 6, 131, 20, "E2E0EC", minimum=15, leading=1.48)

    def focus(self):
        t, s, c = self.t, self.s, self.c
        c.background(t.paper)
        self.folio()
        c.line(48, 98, 912, 98, t.line)
        short = len(s.title) <= 10
        c.text(
            "title",
            s.title,
            45,
            122,
            868,
            155,
            88 if short else 52,
            t.accent,
            minimum=23,
            bold=True,
            leading=1.22,
            center=True,
        )
        c.text("body", s.body, 50, 311, 730, 144, 25, t.ink, minimum=15, leading=1.46)
        c.orbit(858, 384, 51, t.accent, 80)

    def photo(self):
        c, t, s = self.c, self.t, self.s
        c.background(t.night)
        self.folio(True, True)
        c.picture(self.index[s.visual], 414, 0, 546, 540, contain=True, detail=s.detail)
        c.text(
            "title",
            s.title,
            48,
            112,
            335,
            160,
            38,
            "FFFFFF",
            minimum=23,
            bold=True,
            leading=1.26,
            center=True,
        )
        c.text("body", s.body, 48, 298, 323, 161, 18, "E8E6E1", minimum=14, leading=1.52)

    def chart(self):
        t, s, c = self.t, self.s, self.c
        data = self.index[s.visual].chart
        c.background(t.paper)
        self.folio()
        c.text("title", s.title, 48, 107, 307, 150, 38, t.ink, minimum=22, bold=True, center=True)
        c.text("body", s.body, 48, 280, 287, 171, 18, t.mute, minimum=14, leading=1.5)
        c.text("measure", data.name, 375, 106, 536, 48, 16, t.accent, minimum=12, bold=True)
        c.chart(data, t, 365, 160, 558, 294, highlight=s.highlight)

    def group_header(self):
        t, s, c = self.t, self.s, self.c
        c.background(t.paper)
        self.folio()
        c.text("title", s.title, 46, 83, 866, 94, 38, t.ink, minimum=21, bold=True, leading=1.22)
        if s.body:
            c.text("body", s.body, 48, 183, 858, 65, 18, t.mute, minimum=14, leading=1.4)
            return 264
        return 201

    def compare(self):
        t, s, c = self.t, self.s, self.c
        top = self.group_header()
        c.line(480, top, 480, 449, t.line)
        for i, item in enumerate(s.items):
            x = 48 + i * 476
            color = t.accent if i else t.ink
            c.text(
                f"label{i}",
                item.label,
                x,
                top,
                387,
                96,
                39,
                color,
                minimum=19,
                leading=1.22,
                bold=True,
                center=True,
            )
            c.text(
                f"point{i}",
                item.text,
                x,
                top + 105,
                382,
                360 - top,
                19,
                t.ink,
                minimum=14,
                leading=1.43,
            )
            c.line(x, top - 3, x + 386, top - 3, color, 1.25)

    def steps(self):
        top = self.group_header()
        c, s, t = self.c, self.s, self.t
        span = 884 / len(s.items)
        c.line(54, top + 8, 908, top + 8, t.line)
        for i, item in enumerate(s.items):
            x = 48 + i * span
            c.ellipse(x, top + 2, 12, 12, t.accent)
            c.text(
                f"number{i}",
                f"{i + 1:02d}",
                x,
                top + 24,
                span - 28,
                44,
                29,
                t.accent,
                minimum=17,
                latin="Cambria",
            )
            c.text(
                f"label{i}",
                item.label,
                x,
                top + 75,
                span - 26,
                57,
                22,
                t.ink,
                minimum=15,
                bold=True,
                leading=1.24,
            )
            c.text(
                f"point{i}",
                item.text,
                x,
                top + 139,
                span - 29,
                334 - top,
                17,
                t.mute,
                minimum=14,
                leading=1.35,
            )

    def list(self):
        top = self.group_header()
        c, s, t = self.c, self.s, self.t
        span = (474 - top) / len(s.items)
        for i, item in enumerate(s.items):
            y = top + span * i
            c.line(48, y, 912, y, t.line)
            c.text(
                f"index{i}",
                f"{i + 1:02d}",
                48,
                y + 3,
                64,
                span - 6,
                20,
                t.accent,
                minimum=14,
                center=True,
                bold=True,
            )
            c.text(
                f"label{i}",
                item.label,
                130,
                y + 3,
                238 if item.text else 770,
                span - 6,
                21,
                t.ink,
                minimum=15,
                bold=True,
                center=True,
            )
            c.text(
                f"point{i}",
                item.text,
                390,
                y + 3,
                521,
                span - 6,
                17,
                t.mute,
                minimum=14,
                center=True,
            )

    def closing(self):
        s, c, t = self.s, self.c, self.t
        c.background(t.accent if self.d.theme != "ember" else t.night)
        self.folio(True)
        c.orbit(822, 375, 91, t.light, 15)
        c.text(
            "title",
            s.title,
            46,
            123,
            848,
            146,
            52,
            "FFFFFF",
            minimum=22,
            bold=True,
            leading=1.24,
            center=True,
        )
        c.text("body", s.body, 49, 312, 625, 151, 22, "FFFFFF", minimum=15, leading=1.50)


def compile_deck(deck: Deck, *, font: str | None = None):
    deck = Deck.model_validate(deck)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(W), Pt(H)
    prs.core_properties.title = deck.title
    prs.core_properties.author = "秘语 PPT"
    prs.core_properties.comments = ""
    for i, page in enumerate(deck.slides, 1):
        canvas = Canvas(prs.slides.add_slide(prs.slide_layouts[6]), page.id, font or default_font())
        if deck.direction:
            from .composition import compose_page

            scene, _ = compose_page(deck, page, i, canvas.font)
            scene.paint(canvas)
            continue
        renderer = _Page(deck, canvas, page, i)
        getattr(renderer, page.layout)()
    return prs


def preflight(deck: Deck, *, font: str | None = None) -> None:
    """Validate layout and image decoding before saving a revision."""
    compile_deck(deck, font=font)


def export_pptx(deck: Deck, path: str | Path, *, font: str | None = None) -> Path:
    """Write a PPTX atomically, after re-opening and checking the native slide count."""
    target = Path(path)
    if target.suffix.lower() != ".pptx":
        raise ValueError("请指定 .pptx 文件名")
    prs = compile_deck(deck, font=font)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".pptx", delete=False) as temp:
        tmp = Path(temp.name)
    try:
        prs.save(str(tmp))
        check = Presentation(str(tmp))
        if len(check.slides) != len(deck.slides):
            raise LayoutError("重新打开导出文件时页数不符")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target
