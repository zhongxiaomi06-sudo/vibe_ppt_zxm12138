"""Build, measure and rank editable drawing plans before placing a single Office object."""

from __future__ import annotations

import base64
import io
import re
from itertools import pairwise
from math import sqrt

from PIL import Image, ImageOps, ImageStat

from .knowledge import RULES, palette
from .measure import columns, face, fit_measured, length
from .typography import LayoutError
from .vendor.recall_matching import contains_phrase, normalize_tag

_UNIT = re.compile(
    r"(?:约|近|达|超过)?\s*[\d,]+(?:\.\d+)?\s*(?:亿美?元|万人|万公里|公里|米|份|页|个|美元|%|分钟|秒)"
)
_DATE = re.compile(r"(?:FY)?\d{4}年?(?:[-/]\d{1,2})?")


class Scene:
    """A candidate consists of editable primitives plus the reasons it is admissible."""

    def __init__(self, deck, page, n, font):
        self.deck = deck
        self.direction = deck.direction
        self.s = page
        self.n = n
        self.font = font
        self.t = palette(self.direction.style, deck.theme)
        self.bg = self.t.paper
        self.catalog = {s.id: s for s in deck.sources}
        self.d = next((x for x in self.direction.decisions if x.page == page.id), None)
        self.image = (
            self.catalog[page.visual] if page.visual and page.layout in ("photo", "cover") else None
        )
        self.chart = (
            self.catalog[page.visual].chart
            if page.layout == "chart"
            else (
                self.catalog[self.direction.series].chart
                if self.direction.series and page.layout == "cover"
                else None
            )
        )
        self.items = page.items if page.layout != "cover" else self.direction.motif
        self.actions = []
        self.boxes = []
        self.score = 0
        self.info = []
        self.highlight = _UNIT.search(page.body) or _UNIT.search(page.title)

    def accepts(self, rule):
        if self.s.layout not in rule.roles.split():
            return False
        if rule.when == "quote":
            return not self.image and not self.chart and self.quote() and not self.s.kicker
        if rule.when == "series":
            if not self.chart:
                return False
            if self.s.layout == "cover":
                labels = self.chart.labels
                # A uniformly spaced polyline is only valid for a regular time axis.
                if not all(_DATE.fullmatch(s) for s in labels):
                    return False
                stamps = []
                for s in labels:
                    nums = re.findall(r"\d+", s)
                    if len(nums) == 2 and not 1 <= int(nums[1]) <= 12:
                        return False
                    stamps.append(12 * int(nums[0]) + (int(nums[1]) if len(nums) > 1 else 1))
                gaps = {v - u for u, v in pairwise(stamps)}
                return (
                    not self.image
                    and 2 <= len(labels) <= 6
                    and len(gaps) == 1
                    and min(gaps) > 0
                    and max(self.chart.values) > min(self.chart.values)
                )
            return True
        if rule.when == "image":
            return bool(self.image)
        if rule.when == "plain":
            return not self.image
        if rule.when == "pair":
            return (
                len(self.items) == 2
                and not self.image
                and not self.chart
                and all(i.text for i in self.items)
            )
        if rule.when == "metrics":
            return (
                not self.image
                and not self.chart
                and bool(self.items)
                and all(_UNIT.search(i.label) for i in self.items)
            )
        if rule.when == "numeric":
            return all(_UNIT.search(i.label + " " + i.text) for i in self.items)
        if rule.when == "snippet":
            return self.d and self.d.snippet
        if rule.when == "triangle":
            return all(v in self.s.notes for v in ("直角三角形", "高度", "影长", "光线", "夹角"))
        if rule.when == "discussion":
            return self.direction.style == "editorial" and "？" in self.s.notes
        if rule.when == "number":
            return bool(self.highlight)
        if rule.when == "process":
            tags = normalize_tag(self.s.notes)
            # A model can suggest a sequence. The evidence must actually express one.
            return any(
                contains_phrase(tags, k)
                for k in (
                    "流程",
                    "先后",
                    "生命周期",
                    "依次",
                    "第一步",
                    "第二步",
                    "阶段",
                    "随后",
                    "接下来",
                )
            ) and not all(_UNIT.search(i.label) for i in self.items)
        return True

    def call(self, method, *args, **kw):
        self.actions.append((method, args, kw))

    def reserve(self, x, y, w, h):
        if x < 0 or y < 0 or x + w > 960.01 or y + h > 540.01:
            raise LayoutError("超出画布")
        for a, b, c, d in self.boxes:
            if min(x + w, c) - max(x, a) > 0.1 and min(y + h, d) - max(y, b) > 0.1:
                raise LayoutError("元素重叠")
        self.boxes.append((x, y, x + w, y + h))

    def text(
        self,
        key,
        string,
        x,
        y,
        w,
        h,
        size,
        color=None,
        *,
        bold=False,
        low=16,
        lead=1.25,
        latin="Arial",
        right=False,
        mid=False,
        serif=False,
    ):
        if not string:
            return 0
        font = (
            "Songti SC" if serif and self.font == "PingFang SC" and face("Songti SC") else self.font
        )
        low = min(low, size)
        actual, lines = fit_measured(string, w, h, size, low, lead, font, bold, latin)
        height = actual * lead * len(lines)
        if mid:
            y += (h - height) / 2
        self.reserve(x, y, w, height)
        self.score -= round(6 * (1 - actual / size) + max(0, len(lines) - 2) * 0.8, 2)
        if len(lines) > 1 and len(lines[-1].strip("。？！")) <= 1:
            self.score -= 5
        self.info.append({"key": key, "pt": actual, "lines": len(lines), "font": font})
        self.call(
            "text",
            key,
            string,
            x,
            y,
            w,
            h,
            size,
            color or self.t.ink,
            minimum=low,
            leading=lead,
            latin=latin,
            bold=bold,
            right=right,
            measured=True,
            face_name=font,
        )
        return height

    def line(self, x1, y1, x2, y2, col, weight=1):
        self.call("line", x1, y1, x2, y2, col, weight)

    def label(self, reverse=False):
        color = self.t.light if reverse else self.t.accent
        label = self.s.kicker or self.deck.title
        self.text("section", label, 49, 29, 708, 24, 13, color, bold=True, low=10)
        self.text(
            "folio",
            f"{self.n:02}    /    {len(self.deck.slides):02}",
            795,
            29,
            115,
            25,
            13,
            color,
            low=11,
            right=True,
        )

    def body(self, x, y, w, h, size=23, color=None, **kwargs):
        return self.text(
            "body", self.s.body, x, y, w, h, size, color or self.t.mute, low=16, lead=1.47, **kwargs
        )

    def heading(self, x=48, y=78, w=864, h=108, size=42, **kwargs):
        return self.text("title", self.s.title, x, y, w, h, size, bold=True, low=23, **kwargs)

    def cover_text(self):
        if self.s.body or self.s.kicker:
            self.text("body", self.s.body or self.s.kicker, 48, 395, 855, 106, 24, low=16)

    def negative(self):
        # Work on the *visible* crop. The ink region must be a quiet dark patch.
        if self.s.body or self.s.kicker:
            raise LayoutError("封面说明需要独立栏")
        with Image.open(io.BytesIO(base64.b64decode(self.image.image, validate=True))) as im:
            if im.width * im.height > 24_000_000:
                raise LayoutError("图片过大")
            small = ImageOps.fit(im.convert("L"), (240, 135))
        matches = []
        for width in (520, 420, 340):
            for x in (48, 912 - width):
                for y in (48, 193, 338):
                    region = small.crop((x // 4, y // 4, (x + width) // 4, (y + 148) // 4))
                    stats = ImageStat.Stat(region)
                    if stats.mean[0] < 38 and stats.stddev[0] < 22 and stats.extrema[0][1] < 155:
                        matches.append(
                            (width / 100 - stats.mean[0] / 12 - stats.stddev[0] / 8, x, y, width)
                        )
        if not matches:
            raise LayoutError("照片无连续暗部")
        _, x, y, width = max(matches, key=lambda k: k[0])
        self.bg = "000000"
        self.call("bleed", self.image, 0, 0, 960, 540)
        self.text(
            "title", self.s.title, x, y, width, 148, 58, "FFF9E9", low=32, bold=True, serif=True
        )
        self.score += 4

    def curve(self):
        """A labelled trend, with a common numeric scale and no qualitative categories."""
        if self.s.body or self.s.kicker:
            raise LayoutError("封面说明过多")
        self.bg = self.t.night
        self.text("axis", self.chart.name, 50, 36, 845, 27, 15, self.t.light)
        self.heading(46, 88, 872, 124, 61, color=self.t.paper)
        vals = self.chart.values
        points = [
            (100 + 760 * i / (len(vals) - 1), 405 - 135 * (v - min(vals)) / (max(vals) - min(vals)))
            for i, v in enumerate(vals)
        ]
        for (x, y), (u, v) in pairwise(points):
            self.line(x, y, u, v, self.t.light, 3)
        for i, ((x, y), label, value) in enumerate(zip(points, self.chart.labels, vals)):
            self.line(x, y + 11, x, 449, self.t.mute, 0.85)
            self.call("ellipse", x - 6, y - 6, 12, 12, self.t.light)
            self.text(f"date{i}", label, x - 32, 463, 107, 29, 17, self.t.paper)
            self.text(
                f"value{i}",
                f"{value:,g}" if int(value) == value and abs(value) < 100000 else str(value),
                x - 50,
                y - 53,
                138,
                38,
                25,
                self.t.light,
                low=16,
                bold=True,
            )
        self.score += 3

    def proof(self):
        if self.s.body or self.s.kicker:
            raise LayoutError("封面需要独立说明")
        self.bg = self.t.night
        for j, it in enumerate(self.items):
            x = 52 + j * 180
            y = 40 + j * 171
            self.text(f"role{j}", it.label, x, y, 550, 29, 15, self.t.light)
            self.text(
                f"value{j}",
                it.text,
                x - 4,
                y + 36,
                892 - 180 * j,
                119,
                78,
                self.t.paper if not j else self.t.light,
                bold=True,
                low=38,
            )
        self.line(49, 409, 911, 409, self.t.mute)
        self.heading(48, 437, 866, 75, 38, color=self.t.paper)

    def index(self):
        if self.s.body or self.s.kicker:
            raise LayoutError("封面有说明")
        self.bg = self.t.accent
        # Spotlight one observation. Leave the full comparison for the next page.
        it = self.items[-1]
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(.+)", it.label)
        if not match or not it.text:
            raise LayoutError("缺少完整数量与单位")
        self.heading(46, 36, 864, 102, 67, color="FFFFFF")
        self.line(48, 164, 912, 164, "FFFFFF", 1.5)
        self.text("subject", it.text, 49, 360, 308, 101, 34, "FFFFFF", bold=True)
        self.text(
            "magnitude",
            match[1],
            364,
            165,
            485,
            314,
            260,
            "FFFFFF",
            bold=True,
            right=True,
            lead=1.13,
            low=110,
        )
        self.text("unit", match[2], 862, 356, 68, 80, 32, "FFFFFF", low=14)

    def quote(self):
        return re.fullmatch(r"([^“「]{2,32})([“「][^”」]{2,24}[”」])", self.s.title)

    def quotation(self):
        prefix, quote = self.quote().groups()
        dark = self.s.layout == "cover"
        if dark:
            self.bg = self.t.night
        else:
            self.label()
        self.text("context", prefix, 51, 94, 850, 92, 27, self.t.paper if dark else self.t.mute)
        self.text(
            "title",
            quote,
            40,
            191,
            876,
            170,
            77,
            self.t.light if dark else self.t.accent,
            bold=True,
            low=32,
        )
        self.body(54, 388, 855, 104, 22, self.t.paper if dark else self.t.ink)

    def triangle(self):
        """When all relationships are evidenced, recover the right triangle as native lines."""
        self.bg = self.t.night
        self.label(True)
        self.heading(46, 83, 410, 192, 39, color=self.t.paper, serif=True)
        self.body(49, 318, 391, 152, 21, self.t.light)
        self.line(530, 347, 883, 188, self.t.light, 2.6)
        self.line(883, 188, 883, 347, self.t.paper, 2)
        self.line(492, 347, 920, 347, self.t.paper, 1.2)
        self.line(530, 347, 883, 347, self.t.light, 5)
        self.line(868, 347, 868, 332, self.t.paper)
        self.line(868, 332, 883, 332, self.t.paper)
        self.text("vertical", "高度", 843, 130, 100, 49, 19, self.t.paper)
        self.text("base", "影长", 679, 365, 130, 42, 20, self.t.light)
        self.text("ray", "光线", 666, 206, 108, 44, 19, self.t.light)
        self.text("angle", "夹角", 650, 307, 92, 36, 16, self.t.paper)
        self.text("legend", "示意图，未按比例绘制", 665, 465, 245, 33, 12, self.t.paper, right=True)

    def prompt(self):
        self.label()
        h = self.heading(47, 104, 837, 206, 73, color=self.t.accent)
        self.body(49, 155 + h, 820, 318 - h, 25)

    def title(self):
        self.text("kicker", self.s.kicker, 50, 45, 860, 75, 18, self.t.accent, low=12)
        self.heading(46, 129, 868, 244, 78, mid=True, serif=self.direction.style == "documentary")
        self.text("body", self.s.body, 49, 404, 832, 109, 22, self.t.mute, low=16)

    def plate(self):
        self.bg = "000000"
        cover = self.s.layout == "cover"
        w1, w2 = columns(
            892, [min(500, 260 + length(self.s.title, self.font) * 11), 525], [292, 430], 28
        )
        right = self.n % 2 == 0 and not cover
        imgx = 0 if right else 960 - w2 - 36
        x = 912 - w1 if right else 48
        self.reserve(imgx, 0, w2 + 36, 540)
        self.call(
            "picture", self.image, imgx, 0, w2 + 36, 540, contain=not cover, detail=self.s.detail
        )
        self.text(
            "kicker",
            self.s.kicker or ("" if cover else self.deck.title),
            x,
            43,
            w1,
            51,
            14,
            self.t.light,
            low=10,
        )
        h = self.heading(x, 122, w1, 188, 50 if cover else 40, color="FFFFFF", serif=True)
        self.body(x, 155 + h, w1, 325 - h, 21, "E2DED5")
        if not cover:
            self.text("folio", f"{self.n:02}", x, 489, 72, 21, 12, self.t.light, low=10)
            self.score += 2 * bool(self.s.detail)

    def spread(self):
        self.bg = self.t.night
        self.reserve(0, 0, 960, 336)
        self.call("picture", self.image, 0, 0, 960, 336, contain=True, detail=self.s.detail)
        a, b = columns(
            864,
            [length(self.s.title, self.font) * 2.0 + 10, length(self.s.body, self.font) + 8],
            [326, 280],
        )
        self.heading(48, 361, a, 140, 36, color=self.t.paper, serif=True)
        self.body(80 + a, 366, b, 137, 20, self.t.paper)
        with Image.open(io.BytesIO(base64.b64decode(self.image.image))) as im:
            if im.width / im.height > 1.9:
                self.score += 10

    def chart_at(self, x, y, w, h):
        self.reserve(x, y, w, h)
        self.call("chart", self.chart, self.t, x, y, w, h, highlight=self.s.highlight, studio=True)

    def plot(self):
        self.label()
        a, b = columns(
            872, [min(425, 220 + length(self.s.title, self.font) * 8), 540], [267, 445], 24
        )
        h = self.heading(48, 104, a, 181, 38)
        self.body(48, 144 + h, a, 344 - h, 22)
        self.text("unit", self.chart.name, 72 + a, 96, b, 37, 15, self.t.accent, bold=True, low=12)
        self.chart_at(72 + a, 144, b, 340)
        if len(self.chart.labels) > 6:
            self.score -= 9

    def band(self):
        self.label()
        self.heading(48, 68, 864, 69, 38)
        self.body(49, 142, 860, 57, 19)
        self.chart_at(41, 212, 874, 254)
        self.text("unit", self.chart.name, 49, 481, 864, 32, 14, self.t.mute, low=11)
        series = [s.id for s in self.deck.sources if s.chart]
        self.score += 6 if series.index(self.s.visual) % 2 == 0 else -5

    def facts(self):
        self.label()
        self.heading()
        if self.s.body:
            self.body(49, 182, 855, 55, 18)
        values = [
            (i.label, i.text) if _UNIT.search(i.label) else (i.text, i.label) for i in self.items
        ]
        weights = [sqrt(length(a, self.font)) for a, b in values]
        widths = columns(864, weights, [154] * len(values), 26)
        x = 48
        for i, ((a, b), w) in enumerate(zip(values, widths)):
            self.line(x, 253, x + w, 253, self.t.accent if i else self.t.ink, 1.2)
            self.text(
                f"amount{i}",
                a,
                x,
                272,
                w,
                114,
                60 if len(values) == 2 else 68,
                self.t.accent if i == len(values) - 1 else self.t.ink,
                low=26,
                bold=True,
                mid=True,
                latin="Georgia" if self.direction.style == "documentary" else "Arial",
            )
            self.text(f"context{i}", b, x + 1, 402, w - 1, 98, 20, self.t.mute, low=15)
            x += w + 26

    def versus(self):
        self.label()
        self.heading()
        self.body(48, 187, 864, 52, 17)
        a, b = columns(864, [sqrt(len(i.text) + 2) for i in self.items], [320, 320], 46)
        for j, (it, w) in enumerate(zip(self.items, (a, b))):
            x = 48 + (a + 46) * j
            self.text(f"label{j}", it.label, x, 263, w, 60, 19, self.t.mute)
            self.text(
                f"statement{j}",
                it.text,
                x,
                329,
                w,
                151,
                43,
                self.t.accent if j else self.t.ink,
                low=20,
                bold=True,
            )

    def rows(self):
        self.label()
        h = self.heading(48, 80, 864, 94, 41)
        self.body(48, 88 + h, 864, 62, 18)
        a, b = columns(
            864,
            [
                max(length(i.label, self.font) for i in self.items) + 2,
                max(length(i.text, self.font) for i in self.items) + 3,
            ],
            [201, 370],
            40,
        )
        stride = 274 / len(self.items)
        for i, item in enumerate(self.items):
            y = 218 + i * stride
            self.line(48, y, 912, y, self.t.line)
            self.text(
                f"row{i}",
                item.label,
                48,
                y + 3,
                a,
                stride - 6,
                27,
                self.t.accent,
                low=16,
                mid=True,
                bold=True,
            )
            self.text(
                f"definition{i}", item.text, 88 + a, y + 3, b, stride - 6, 22, low=16, mid=True
            )
        if self.n % 2 == 0:
            self.score += 1

    def path(self):
        self.label()
        self.heading()
        self.body(49, 184, 864, 54, 17)
        widths = columns(
            864,
            [sqrt(len(i.label) + len(i.text) / 3) for i in self.items],
            [145] * len(self.items),
            34,
        )
        x = 48
        for i, (it, w) in enumerate(zip(self.items, widths)):
            y = 265
            if i < len(self.items) - 1:
                self.line(x + 8, y, x + w + 34, y, self.t.accent, 1.2)
            self.call("ellipse", x, y - 5, 10, 10, self.t.accent)
            self.text(f"step{i}", it.label, x, y + 40, w, 76, 30, bold=True, low=17)
            self.text(f"detail{i}", it.text, x, y + 126, w, 91, 19, self.t.mute, low=16)
            x += w + 34

    def extract(self):
        self.bg = self.t.night
        self.label(True)
        self.heading(48, 80, 862, 106, 42, color=self.t.paper)
        code = self.d.snippet
        self.line(48, 221, 910, 221, self.t.mute)
        self.text(
            "code", code, 49, 231, 863, 112, 31, self.t.light, mid=True, low=16, latin="Courier New"
        )
        self.line(48, 349, 910, 349, self.t.mute)
        self.body(49, 389, 828, 119, 22, self.t.paper)

    def number(self):
        self.label()
        number = self.highlight.group().strip()
        self.text(
            "detail",
            number,
            45,
            83,
            876,
            164,
            103,
            self.t.accent,
            bold=True,
            low=45,
            latin="Georgia",
        )
        self.heading(48, 285, 862, 112, 37)
        self.body(50, 410, 849, 91, 20)

    def opener(self):
        dark = self.s.layout == "closing"
        if dark:
            self.bg = self.t.night
        self.label(dark)
        self.heading(
            47,
            103,
            864,
            198,
            55,
            color=self.t.paper if dark else self.t.ink,
            mid=True,
            serif=self.direction.style == "documentary",
        )
        self.body(50, 349, 775, 146, 23, self.t.light if dark else self.t.mute)
        if "？" in self.s.title:
            self.score += 3

    def margin(self):
        if not self.s.body:
            raise LayoutError("无正文，保留单一焦点")
        self.label()
        a, b = columns(
            858,
            [16 + length(self.s.title, self.font), 12 + length(self.s.body, self.font) * 0.6],
            [352, 280],
            63,
        )
        self.heading(48, 123, a, 298, 52, mid=True)
        self.body(111 + a, 122, b, 300, 23, mid=True)
        if self.s.layout == "closing":
            self.score -= 4
        if len(self.s.body) >= 20 and self.s.layout != "closing":
            self.score += 4

    def report(self, rule):
        return {
            "name": rule.name,
            "why": rule.benefit,
            "risk": rule.fail,
            "score": round(self.score, 2),
            "objects": self.info,
        }

    def paint(self, canvas):
        canvas.background(self.bg)
        for method, args, kw in self.actions:
            if method == "bleed":
                canvas.picture(*args)
                canvas.zones.pop()  # Only the analysed image background may underlay text.
            elif method == "text":
                old = canvas.font
                canvas.font = kw.pop("face_name")
                canvas.text(*args, **kw)
                canvas.font = old
            else:
                getattr(canvas, method)(*args, **kw)
        notes = [self.s.notes] if self.s.notes else []
        for k in self.s.refs:
            source = self.catalog[k]
            credit = source.text if source.image else ""
            notes.append(f"[{k}] {source.label} {credit}\n{source.url}".strip())
        if notes:
            canvas.slide.notes_slide.notes_text_frame.text = "\n\n".join(notes)


def compose_page(deck, page, n, font):
    choices = []
    rejected = {}
    for rule in RULES:
        scene = Scene(deck, page, n, font)
        if scene.accepts(rule):
            scene.score = rule.weight
            if scene.d and rule.intent == scene.d.intent:
                scene.score += 2
            try:
                getattr(scene, rule.name)()
            except LayoutError as err:
                rejected[rule.name] = str(err)
                continue
            choices.append((scene, rule))
    if not choices:
        raise LayoutError(f"{page.id} 没有满足约束的构图，请拆段。{rejected}")
    choices.sort(key=lambda pair: pair[0].score, reverse=True)
    if page.composition:
        if page.composition not in {r.name for _, r in choices}:
            raise LayoutError(f"{page.id} 的固定构图无法容纳本页内容，请解除固定或修改文字。")
        choices.sort(key=lambda pair: pair[1].name != page.composition)
    return choices[0][0], {
        "pinned": page.composition,
        "chosen": choices[0][1].name,
        "id": page.id,
        "candidates": [s.report(r) for s, r in choices],
        "rejected": rejected,
    }


def explain(deck, *, font=None):
    """Return admissibility, ranking and type decisions without invoking a model."""
    from .render import default_font

    if not deck.direction:
        raise ValueError("此文稿未启用第二版设计引擎")
    return [
        compose_page(deck, p, i, font or default_font())[1] for i, p in enumerate(deck.slides, 1)
    ]
