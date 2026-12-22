"""A side-by-side review document. Both columns are complete, live PDF pages."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter, Transformation

from .identity import EAST
from .measure import face


def spreads(directory: Path, rows):
    a, b = (PdfReader(directory / f"{stem}.pdf") for stem in ("basic", "design"))
    if len(a.pages) != len(b.pages) or len(a.pages) != len(rows):
        raise ValueError("对照页数不符")
    writer = PdfWriter()
    f = face(EAST, True)
    for i in range(0, len(rows), 2):
        n = min(2, len(rows) - i)
        height = 101 + 386 * n
        background = Image.new("RGB", (2800, height * 2), "#F2F2EF")
        pen = ImageDraw.Draw(background)

        def label(x, y, text, size=21, ink="#151719", anchor="lm", draw=pen):
            font = f.font_variant(size=size * 2) if f else ImageFont.load_default(size=size * 2)
            draw.text((x * 2, y * 2), text, font=font, fill=ink, anchor=anchor)

        label(36, 40, "A    基础排版" if f else "A    Single line", 27)
        label(712, 40, "B    语义排版与视觉复核" if f else "B    Reviewed", 27)
        label(1364, 40, f"{i // 2 + 1:02}  /  {(len(rows) + 1) // 2:02}", 21, "#545758", "rm")
        pen.line((72, 146, 2728, 146), width=2, fill="#C3C4C0")
        for j in range(n):
            row = rows[i + j]
            control, selected = row["candidates"][0], row["final"]
            kind = {
                "single": "短名",
                "bilingual": "中英文名",
                "alias": "姓名与括注",
                "handle": "长名",
            }[row["role"]]
            for x, m in ((36, control), (712, selected)):
                scale = f"{m['size_pt']:.1f} pt"
                line = (
                    f"{i + j + 1:02}     {kind}      /     主名 {scale}"
                    if f
                    else f"{i + j + 1:02}   /   {scale}"
                )
                label(x, 100 + j * 386, line, 17, "#494E52")
        stream = io.BytesIO()
        background.save(stream, "PDF", resolution=144, quality=95)
        dest = writer.add_page(PdfReader(stream).pages[0])
        for j in range(n):
            for x, book in ((36, a), (712, b)):
                page = book.pages[i + j]
                ratio = 652 / float(page.mediabox.width)
                dest.merge_transformed_page(
                    page, Transformation().scale(ratio).translate(x, height - 450 - 386 * j)
                )
    with (directory / "comparison.pdf").open("xb") as stream:
        writer.write(stream)
