"""Native 16:9 drawing primitives. All coordinates in points."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from math import hypot, pi, sin

from PIL import Image
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_DATA_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from .models import Chart, Detail, Source
from .typography import LayoutError, fit

W, H = 960, 540
rgb = RGBColor.from_string


@dataclass(frozen=True)
class Palette:
    ink: str
    paper: str
    accent: str
    light: str
    mute: str
    line: str
    night: str


THEMES = {
    "miyu": Palette("1B1737", "F6F5FC", "5942D0", "C9BFFF", "615D78", "CDC9DF", "20174A"),
    "tide": Palette("102E30", "F3F7F3", "007368", "ABEDC9", "4C6867", "B6CCC5", "073B3D"),
    "ember": Palette("2A231F", "F9F6F0", "AC4C23", "F5C885", "685F53", "D7C9B7", "171717"),
}


class Canvas:
    def __init__(self, slide, page_id: str, font: str):
        self.slide = slide
        self.page_id = page_id
        self.font = font
        self.zones: list[tuple[str, tuple[float, ...]]] = []

    def occupy(self, name, x, y, w, h):
        zone = (x, y, x + w, y + h)
        if min(x, y, w, h) < 0 or x + w > W + 0.01 or y + h > H + 0.01:
            raise LayoutError(f"{self.page_id}/{name} 超出页面")
        for other, (a, b, c, d) in self.zones:
            if min(x + w, c) - max(x, a) > 0.1 and min(y + h, d) - max(y, b) > 0.1:
                raise LayoutError(f"{self.page_id}/{name} 与 {other} 重叠")
        self.zones.append((name, zone))

    def background(self, color):
        fill = self.slide.background.fill
        fill.solid()
        fill.fore_color.rgb = rgb(color)

    def text(
        self,
        name,
        value,
        x,
        y,
        w,
        h,
        size,
        color,
        *,
        minimum=14,
        bold=False,
        right=False,
        leading=1.30,
        center=False,
        latin="Arial",
        measured=False,
    ):
        if not value:
            return 0
        if measured:
            from .measure import fit_measured

            size, lines = fit_measured(value, w, h, size, minimum, leading, self.font, bold, latin)
        else:
            size, lines = fit(
                value, w, h, size, minimum, leading=leading, name=f"{self.page_id}/{name}"
            )
        height = len(lines) * size * leading
        if center:
            y += (h - height) / 2
        self.occupy(name, x, y, w, height)
        obj = self.slide.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(height))
        obj.name = f"{self.page_id}/{name}"
        tf = obj.text_frame
        tf.margin_left = tf.margin_top = tf.margin_right = tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.TOP
        tf.auto_size = MSO_AUTO_SIZE.NONE
        tf.word_wrap = False
        for i, line in enumerate(lines):
            p = tf.add_paragraph() if i else tf.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if right else PP_ALIGN.LEFT
            p.line_spacing = Pt(size * leading)
            p.space_before = p.space_after = Pt(0)
            run = p.add_run()
            run.text = line
            run.font.name = latin
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = rgb(color)
            props = run._r.get_or_add_rPr()
            props.set("lang", "zh-CN")
            ea = OxmlElement("a:ea")
            ea.set("typeface", self.font)
            props.append(ea)
        return height

    def line(self, x1, y1, x2, y2, color, weight=0.8):
        shape = self.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *map(Pt, (x1, y1, x2, y2)))
        shape.line.color.rgb = rgb(color)
        shape.line.width = Pt(weight)
        shape.shadow.inherit = False
        for effect in shape._element.xpath("./p:style/a:effectRef"):
            effect.set("idx", "0")
        shape.name = "Rule"

    def ellipse(self, x, y, w, h, color, *, outline=False, rotation=0):
        shape = self.slide.shapes.add_shape(MSO_SHAPE.OVAL, *map(Pt, (x, y, w, h)))
        shape.name = "Orbit" if outline else "Marker"
        shape.rotation = rotation
        shape.shadow.inherit = False
        for effect in shape._element.xpath("./p:style/a:effectRef"):
            effect.set("idx", "0")
        if outline:
            shape.fill.background()
            shape.line.color.rgb = rgb(color)
            shape.line.width = Pt(1.05)
        else:
            shape.fill.solid()
            shape.fill.fore_color.rgb = rgb(color)
            shape.line.fill.background()

    def orbit(self, x, y, r, color, mode=0):
        """An editable series of nested ellipses, confined to an illustration area."""
        for i in range(25):
            t = i / 24
            a = r * (1 - 0.27 * t)
            b = r * (0.21 + 0.48 * t)
            offset = 0.18 * r * sin(pi * t)
            self.ellipse(
                x - a + offset, y - b, 2 * a, 2 * b, color, outline=True, rotation=mode + 154 * t
            )
        self.ellipse(x - 7, y - 7, 14, 14, color)

    def picture(self, source: Source, x, y, w, h, *, contain=False, detail: Detail | None = None):
        self.occupy("image", x, y, w, h)
        try:
            data = base64.b64decode(source.image, validate=True)
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as img:
                iw, ih = img.size
                if iw * ih > 24_000_000:
                    raise LayoutError("图片像素超限")
                img.verify()
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise LayoutError(f"{self.page_id} 无法安全读取 JPEG 或 PNG") from exc
        if contain:
            scale = min(w / iw, h / ih)
            x += (w - iw * scale) / 2
            y += (h - ih * scale) / 2
            w, h = iw * scale, ih * scale
        pic = self.slide.shapes.add_picture(io.BytesIO(data), *map(Pt, (x, y, w, h)))
        pic.name = f"{self.page_id}/image"
        if not contain:
            crop = (1 - min(iw * h / (ih * w), ih * w / (iw * h))) / 2
            if iw * h > ih * w:
                pic.crop_left = pic.crop_right = crop
            else:
                pic.crop_top = pic.crop_bottom = crop

        if detail:
            # The second picture references the same native image, with its own crop.
            r = min(64, min(w, h) * 0.20)
            if r < 30:
                raise LayoutError("原图过窄，无法放置局部放大")
            px, py = x + detail.x * w, y + detail.y * h
            cx = x + w - r - 20 if detail.x < 0.5 else x + r + 20
            cy = y + h - r - 20 if detail.y < 0.5 else y + r + 20
            small = r / detail.zoom
            length = hypot(cx - px, cy - py)
            dx, dy = (cx - px) / length, (cy - py) / length
            self.line(px + small * dx, py + small * dy, cx - r * dx, cy - r * dy, "FFFFFF", 1.1)
            self.ellipse(px - small, py - small, small * 2, small * 2, "FFFFFF", outline=True)
            zoom = self.slide.shapes.add_picture(
                io.BytesIO(data), *map(Pt, (cx - r, cy - r, 2 * r, 2 * r))
            )
            zoom.name = f"{self.page_id}/detail"
            zoom.crop_left, zoom.crop_right = detail.x - small / w, 1 - detail.x - small / w
            zoom.crop_top, zoom.crop_bottom = detail.y - small / h, 1 - detail.y - small / h
            zoom._element.xpath("./p:spPr/a:prstGeom")[0].set("prst", "ellipse")
            zoom.line.color.rgb = rgb("FFFFFF")
            zoom.line.width = Pt(1.4)

    def chart(self, chart: Chart, palette: Palette, x, y, w, h, *, highlight="", studio=False):
        self.occupy("chart", x, y, w, h)
        if any(len(v) > 10 for v in chart.labels):
            raise LayoutError(f"{self.page_id} 图表分类请控制在 10 个字符内")
        data = CategoryChartData()
        data.categories = chart.labels
        data.add_series(chart.name, chart.values)
        horizontal = len(chart.labels) > 6 or max(map(len, chart.labels)) > 5
        kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
        frame = self.slide.shapes.add_chart(kind, *map(Pt, (x, y, w, h)), data)
        frame.name = f"{self.page_id}/chart"
        chart_obj = frame.chart
        chart_obj.has_legend = False
        chart_obj.has_title = False
        chart_obj.font.name = self.font
        chart_obj.font.size = Pt(15 if studio and len(chart.labels) <= 5 else 12)
        chart_obj.font.color.rgb = rgb(palette.mute)
        for axis in (chart_obj.category_axis, chart_obj.value_axis):
            axis.format.line.fill.background()
            axis.major_tick_mark = axis.minor_tick_mark = XL_TICK_MARK.NONE
        axis = chart_obj.value_axis
        axis.has_major_gridlines = True
        axis.major_gridlines.format.line.color.rgb = rgb(palette.line)
        axis.major_gridlines.format.line.width = Pt(0.6)
        vals = chart.values
        spread = max(max(vals), 0) - min(min(vals), 0) or 1
        axis.minimum_scale = min(vals) - 0.18 * spread if min(vals) < 0 else 0
        axis.maximum_scale = max(max(vals), 0) + 0.22 * spread
        if studio and len(chart.labels) <= 5 and all(v >= 0 for v in vals):
            axis.visible = False
            axis.has_major_gridlines = False
        plot = chart_obj.plots[0]
        plot.gap_width = 98 if studio else 56
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.position = XL_DATA_LABEL_POSITION.OUTSIDE_END
        labels.font.size = Pt(16 if studio and len(chart.labels) <= 5 else 12)
        labels.font.bold = True
        labels.font.color.rgb = rgb(palette.ink)
        labels.show_value = True
        series = plot.series[0]
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb(palette.line if highlight else palette.accent)
        if highlight:
            point = series.points[chart.labels.index(highlight)]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = rgb(palette.accent)
        series.format.line.fill.background()
        if horizontal:
            chart_obj.category_axis.reverse_order = True
