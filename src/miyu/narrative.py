"""A data-only page language. The author describes the argument, the engine fits its evidence."""

from __future__ import annotations

import io
import os
import re
import stat
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Pt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .measure import columns, fit_measured, length
from .package import Package
from .printart import NS, add
from .typography import LayoutError

Color = Annotated[str, Field(pattern="^[A-Fa-f0-9]{6}$")]
Font = Annotated[str, Field(pattern=r"^[a-zA-Z0-9 ._-]{1,50}$")]
Coordinate = Annotated[float, Field(ge=0, le=960)]
Box = tuple[Coordinate, Coordinate, Coordinate, Coordinate]
Point = tuple[Coordinate, Coordinate]
INK = "152D32"
MUTE = "546967"
RED = "C73824"
W, H = 960, 540


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Layer(Node):
    box: Box
    name: str = Field(default="", max_length=96)

    @model_validator(mode="after")
    def bounds(self):
        x, y, w, h = self.box
        if min(w, h) < 0.1 or x + w > W + 0.001 or y + h > H + 0.001:
            raise ValueError(f"对象超出画布 {self.box}")
        return self


class Label(Layer):
    kind: Literal["text"]
    text: str = Field(min_length=1, max_length=640)
    size: int = Field(default=22, ge=9, le=190)
    floor: int | None = Field(default=None, ge=9, le=190)
    color: Color = INK
    east: Font = "PingFang SC"
    latin: Font = "Arial"
    bold: bool = False
    italic: bool = False
    align: Literal["left", "center", "right"] = "left"
    leading: float = Field(default=1.23, ge=1.03, le=2)
    role: Literal["headline", "figure", "body", "caption", "source"] = "body"


class Plot(Layer):
    kind: Literal["chart"]
    index: int = Field(default=1, ge=1, le=24)
    colors: tuple[Color, Color, Color] | None = None


class Block(Layer):
    kind: Literal["rect", "oval"]
    color: Color


class Drawing(Layer):
    kind: Literal["vector"]
    color: Color
    # Subpaths use the same point coordinates as the slide, relative to the box.
    paths: list[Annotated[list[Point], Field(min_length=2, max_length=1024)]] = Field(
        min_length=1, max_length=128
    )
    stroke: float = Field(default=0, ge=0, le=16)

    @model_validator(mode="after")
    def check_points(self):
        if any(
            x > self.box[2] + 0.001 or y > self.box[3] + 0.001
            for path in self.paths
            for x, y in path
        ):
            raise ValueError("绘图命令超出自己的边界")
        if not self.stroke and any(len(p) < 3 for p in self.paths):
            raise ValueError("填充区域需要至少三个顶点")
        return self


class Matrix(Layer):
    kind: Literal["table"]
    widths: list[Annotated[float, Field(gt=0, le=1000)]] = Field(min_length=2, max_length=10)
    rows: list[list[Annotated[str, Field(max_length=90)]]] = Field(min_length=2, max_length=14)
    size: int = Field(default=17, ge=12, le=28)
    accent: Color = RED
    fill: Color = "FFFFFF"
    header: Color = INK

    @model_validator(mode="after")
    def rectangular(self):
        if not all(len(r) == len(self.widths) for r in self.rows):
            raise ValueError("表格缺列")
        return self


class Band(Layer):
    """Fit a row by measured label widths, or redistribute space around a dominant chart."""

    kind: Literal["row"]
    children: list[Label | Plot] = Field(min_length=2, max_length=8)
    gap: int = Field(default=18, ge=0, le=100)


# Strings preserve meaningful trailing zeros in printed amounts.
Reading = Annotated[str, Field(pattern=r"^-?[0-9]{1,10}(\.[0-9]{1,7})?$")]


class Mark(Node):
    value: Reading
    interval: tuple[Reading, Reading] | None = None
    color: Color = INK


class Scale(Layer):
    """Data from text: project values onto a shared scale as editable drawing objects."""

    kind: Literal["bars", "intervals"]
    marks: list[Mark] = Field(min_length=2, max_length=12)
    # A bar chart takes its maximum from its values. Interval plots require
    # explicitly spaced ticks so a forecast is never confused with a magnitude.
    ticks: list[Reading] = Field(default_factory=list, max_length=12)
    muted: Color = MUTE
    grid: Color = "C3CFCA"
    band: Color = "20655F"

    @model_validator(mode="after")
    def domain(self):
        ticks = list(map(Decimal, self.ticks))
        if self.kind == "bars":
            if (
                ticks
                or any(m.interval or Decimal(m.value) < 0 for m in self.marks)
                or not any(Decimal(m.value) for m in self.marks)
            ):
                raise ValueError("条形图要求非负数且至少一项为正，按零起点排版")
        else:
            if len(ticks) < 2 or sorted(set(ticks)) != ticks:
                raise ValueError("区间图需要至少两个递增刻度")
            for m in self.marks:
                lo, hi = map(Decimal, m.interval or (m.value, m.value))
                if not ticks[0] <= lo <= Decimal(m.value) <= hi <= ticks[-1] or (
                    m.interval and lo == hi
                ):
                    raise ValueError("点值、上下界与刻度不匹配")
        return self


class Link(Node):
    """A condition (e.g. a date), its mechanism, and the outcome or question."""

    when: str = Field(min_length=1, max_length=32)
    why: str = Field(min_length=1, max_length=48)
    result: str = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def clean(self):
        if any(not s.strip() or "{" in s or "}" in s for s in (self.when, self.why, self.result)):
            raise ValueError("关系图只接收非空纯文字")
        return self


class Relation(Layer):
    """A common origin creates branches. An ordered set without one is a sequence."""

    kind: Literal["relation"]
    origin: str | None = Field(default=None, min_length=1, max_length=42)
    context: str = Field(default="", max_length=56)
    links: list[Link] = Field(min_length=2, max_length=4)
    palette: list[Color] = Field(min_length=2, max_length=4)
    # Only one explicitly designated relation can receive host copy per job.
    host_editable: bool = False
    ink: Color = INK
    muted: Color = MUTE

    @model_validator(mode="after")
    def structure(self):
        if len(self.palette) != len(self.links) or (self.context and not self.origin):
            raise ValueError("请逐项配置关系色，只有分支图可附起点说明")
        return self


Element = Annotated[
    Label | Plot | Block | Drawing | Matrix | Band | Relation | Scale, Field(discriminator="kind")
]


class Scene(Node):
    page: int = Field(ge=1, le=200)
    purpose: str = Field(min_length=2, max_length=180)
    notes: str | None = Field(default=None, max_length=4000)
    background: Color = "FFFFFF"
    layers: list[Element] = Field(min_length=1, max_length=145)


class Narrative(Node):
    version: Literal["scene/1"] = "scene/1"
    source_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    scenes: list[Scene] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique_pages(self):
        if len({s.page for s in self.scenes}) != len(self.scenes):
            raise ValueError("同一页有多个重构计划")
        return self


def _prepare(t: Label, box: Box):
    w, h = box[2:]
    low = t.floor or max(9, int(t.size * 0.8))
    if low > t.size or not t.text.strip():
        raise LayoutError("文字为空或最小字号超过目标字号")
    if (
        "\n" not in t.text
        and low <= t.size
        and length(t.text, t.east, t.bold, t.latin) * t.size <= w * 0.955
        and t.size * t.leading <= h
    ):
        return t.size, (t.text,)
    try:
        return fit_measured(t.text, w, h, t.size, low, t.leading, t.east, t.bold, t.latin)
    except LayoutError:
        raise LayoutError(f"{t.name or t.role} 在 {w:.0f}×{h:.0f} 内无法排下") from None


def _arrange(row: Band):
    x, y, w, h = row.box
    demands = []
    limits = []
    for item in row.children:
        minimum = item.box[2]
        if isinstance(item, Label):
            need = (
                max(
                    length(t, item.east, item.bold, item.latin)
                    for t in item.text.splitlines() or [""]
                )
                * item.size
            )
        else:
            need = h * 1.65
        demands.append(max(minimum, need))
        limits.append(minimum)
    feasible = []
    for scale in (0, 0.4, 0.7, 1):
        ratios = [b * (1 - scale) + d * scale for b, d in zip(limits, demands, strict=True)]
        widths = columns(w, ratios, limits, gap=row.gap)
        cursor = x
        items = []
        score = 0
        for child, width, need in zip(row.children, widths, demands, strict=True):
            box = (cursor, y, width, h)
            if isinstance(child, Label):
                try:
                    size, lines = _prepare(child, box)
                except LayoutError:
                    break
                score += 3 * size / child.size - 0.16 * (len(lines) - 1)
            score -= abs(width - need) / w
            items.append(child.model_copy(update={"box": box}))
            cursor += width + row.gap
        else:
            feasible.append((score, items))
    if not feasible:
        raise LayoutError("分栏内容放不下，请拆开论据或调整最小列宽")
    return max(feasible, key=lambda entry: entry[0])[1]


def _color(code):
    return RGBColor.from_string(code.upper())


def _text(frame, lines, size, font, latin, color, bold, italic, align, leading):
    frame.clear()
    frame.word_wrap = False
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = frame.margin_right = frame.margin_bottom = frame.margin_top = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, line in enumerate(lines):
        p = frame.add_paragraph() if i else frame.paragraphs[0]
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[
            align
        ]
        p.space_before = p.space_after = Pt(0)
        if len(lines) > 1:
            p.line_spacing = Pt(size * leading)
        r = p.add_run()
        r.text = line
        r.font.name = latin
        r.font.bold = bold
        r.font.italic = italic
        r.font.size = Pt(size)
        r.font.color.rgb = _color(color)
        add(r._r.get_or_add_rPr(), "a:ea", typeface=font)


def _draw(obj, node, k):
    sp = obj._element.find("p:spPr", NS)
    sp.remove(sp.find("a:prstGeom", NS))
    geo = add(sp, "a:custGeom")
    sp.insert(1, geo)
    for name in ("avLst", "gdLst", "ahLst", "cxnLst"):
        add(geo, "a:" + name)
    add(geo, "a:rect", l="l", t="t", r="r", b="b")
    paths = add(geo, "a:pathLst")
    for sub in node.paths:
        path = add(
            paths,
            "a:path",
            w=round(node.box[2] * 1000),
            h=round(node.box[3] * 1000),
            fill="none" if node.stroke else "norm",
            stroke=int(bool(node.stroke)),
        )
        for j, (x, y) in enumerate(sub):
            add(
                add(path, "a:lnTo" if j else "a:moveTo"),
                "a:pt",
                x=round(x * 1000),
                y=round(y * 1000),
            )
        if not node.stroke:
            add(path, "a:close")
    if node.stroke:
        obj.fill.background()
        obj.line.color.rgb = _color(node.color)
        obj.line.width = Pt(node.stroke * k)


def _table(shape, node, k):
    t = shape.table
    rows = len(node.rows)
    row_h = node.box[3] / rows
    t.first_row = True
    t.horz_banding = False
    widths = columns(node.box[2], node.widths, [36] * len(node.widths), gap=0)
    for c, w in enumerate(widths):
        t.columns[c].width = Pt(w * k)
    for i, row in enumerate(node.rows):
        t.rows[i].height = Pt(row_h * k)
        for j, value in enumerate(row):
            cell = t.cell(i, j)
            cell.margin_top = cell.margin_bottom = 0
            cell.margin_left = cell.margin_right = Pt(9 * k)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = _color(node.fill)
            props = cell._tc.get_or_add_tcPr()
            for side in ("B", "T", "R", "L"):
                border = add(props, "a:ln" + side, w=round((1.25 if not i else 0.55) * 12700 * k))
                props.insert(0, border)
                if side == "B":
                    add(
                        add(border, "a:solidFill"),
                        "a:srgbClr",
                        val=node.header if not i else "C6CECD",
                    )
                else:
                    add(border, "a:noFill")
            if value.strip():
                label = Label(
                    kind="text",
                    text=value,
                    box=(0, 0, widths[j] - 18, row_h - 3),
                    size=node.size if i else max(12, node.size - 2),
                    bold=not j or not i,
                )
                sz, lines = _prepare(label, label.box)
                _text(
                    cell.text_frame,
                    lines,
                    sz * k,
                    "PingFang SC",
                    "Arial",
                    node.accent if i and not j else node.header,
                    label.bold,
                    False,
                    "left",
                    1.22,
                )


def _reserve(used, node):
    x, y, w, h = node.box
    for a, b, c, d in used:
        if min(x + w, a + c) - max(x, a) > 1 and min(y + h, b + d) - max(y, b) > 1:
            raise LayoutError(f"阅读区域重叠 {node.name or node.kind} {node.box} 与 {(a, b, c, d)}")
    used.append(node.box)


def _compile(original, scene, k):
    doc = Presentation()
    doc.slide_width, doc.slide_height = Pt(W * k), Pt(H * k)
    page = doc.slides.add_slide(doc.slide_layouts[6])
    page.background.fill.solid()
    page.background.fill.fore_color.rgb = _color(scene.background)
    root = page._element
    root.set("showMasterSp", "0")
    tree = root.find("p:cSld/p:spTree", NS)
    old = original.find("p:cSld/p:spTree", NS)
    charts = []
    for frame in old.findall("p:graphicFrame", NS):
        if frame.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart") is None:
            raise LayoutError("此版不接受源表格或 SmartArt，请先单独整理资料")
        charts.append(frame)
    if any(old.find(key, NS) is not None for key in ("p:pic", "p:grpSp", "p:contentPart")):
        raise LayoutError("此版不自动舍弃图片或分组，请将该页保留")
    nodes = []
    for elem in scene.layers:
        if isinstance(elem, Scale):
            from .marks import place_marks

            nodes.extend(place_marks(elem))
        elif isinstance(elem, Relation):
            from .relations import place

            nodes.extend(place(elem))
        else:
            nodes.extend(_arrange(elem) if isinstance(elem, Band) else [elem])
    if sorted(t.index for t in nodes if isinstance(t, Plot)) != list(range(1, len(charts) + 1)):
        raise LayoutError("每个源图表必须引用且只能引用一次")
    if not any(isinstance(n, Label) for n in nodes):
        raise LayoutError("页面缺少可编辑文字")
    used = []
    sizes = []
    polish = None
    for order, node in enumerate(nodes, 2):
        if isinstance(node, (Plot, Matrix, Label)):
            _reserve(used, node)
        if isinstance(node, Block):
            # Solid background layers must precede text or plots. Check overlap
            # with the filled ellipse, not the empty corners of its bounding box.
            x, y, w, h = node.box
            for a, b, c, d in used:
                if min(x + w, a + c) - max(x, a) <= 1 or min(y + h, b + d) - max(y, b) <= 1:
                    continue
                dx = max(a - x - w / 2, 0, x + w / 2 - a - c)
                dy = max(b - y - h / 2, 0, y + h / 2 - b - d)
                if node.kind == "rect" or (dx / (w / 2)) ** 2 + (dy / (h / 2)) ** 2 < 1:
                    raise LayoutError("实心图形会遮住已有阅读区，请把背景移到底层")
        box = [Pt(v * k) for v in node.box]
        if isinstance(node, Plot):
            if node.box[2] < 225 or node.box[3] < 95:
                raise LayoutError("图表过小")
            frame = deepcopy(charts[node.index - 1])
            frame.find("p:nvGraphicFramePr/p:cNvPr", NS).set("id", str(order))
            frame.find("p:xfrm/a:off", NS).attrib.update({"x": str(box[0]), "y": str(box[1])})
            frame.find("p:xfrm/a:ext", NS).attrib.update({"cx": str(box[2]), "cy": str(box[3])})
            tree.append(frame)
            if node.colors:
                if polish and node.colors != polish:
                    raise LayoutError("同页多个图表需使用相同色标")
                polish = node.colors
            continue
        if isinstance(node, Label):
            sz, lines = _prepare(node, node.box)
            obj = page.shapes.add_textbox(*box)
            _text(
                obj.text_frame,
                lines,
                sz * k,
                node.east,
                node.latin,
                node.color,
                node.bold,
                node.italic,
                node.align,
                node.leading,
            )
            sizes.append(
                {"layer": order - 1, "role": node.role, "pt": round(sz * k, 1), "lines": len(lines)}
            )
        elif isinstance(node, Matrix):
            obj = page.shapes.add_table(len(node.rows), len(node.widths), *box)
            _table(obj, node, k)
        else:
            obj = page.shapes.add_shape(
                MSO_SHAPE.OVAL if node.kind == "oval" else MSO_SHAPE.RECTANGLE, *box
            )
            obj.line.fill.background()
            obj.fill.solid()
            obj.fill.fore_color.rgb = _color(node.color)
            for q in ("p:style", "p:txBody"):
                child = obj._element.find(q, NS)
                if child is not None:
                    obj._element.remove(child)
            if isinstance(node, Drawing):
                _draw(obj, node, k)
        obj.name = node.name or f"{node.kind} {order - 1}"
    return root, polish, {"sizes": sizes, "read_zones": used, "chart_count": len(charts)}


_REF = re.compile(
    r"\{\{(v|bp):([1-9]\d{0,2}):([1-9]\d?):([1-9]\d?):([1-9]\d{0,3})(?::([1-9]\d?))?\}\}"
)


def _bind(scene: Scene, charts):
    """Substitute one-based (page, chart, series, point) references with cached data.
    'bp' takes an additional base series and converts percentage points to basis points.
    """

    def value(match):
        op, page, chart, series, point, base = match.groups()
        i, j, k, l = (int(a) - 1 for a in (page, chart, series, point))
        if (op == "bp") != bool(base):
            raise LayoutError("利差必须指定同图基准序列")
        try:
            obj = charts[i][j]

            def number(index):
                z = obj.series[index].values[l]
                if z is None:
                    raise LayoutError("图表数据为空")
                return Decimal(str(z))

            amount = number(k)
            if base:
                if len(obj.plots) > 1 and any(
                    [c.label for c in plot.categories] != [c.label for c in obj.plots[0].categories]
                    for plot in obj.plots
                ):
                    raise LayoutError("组合图分类口径不一致")
                amount = (amount - number(int(base) - 1)) * 100
        except (IndexError, KeyError):
            raise LayoutError("数据引用不在原始图表中") from None
        return format(amount.normalize(), "f")

    def sub(s):
        result = _REF.sub(value, s)
        if "{{" in result or "}}" in result:
            raise LayoutError("数据引用格式不正确")
        return result

    data = scene.model_dump()
    for item in data["layers"]:
        for elem in item.get("children", [item]):
            if elem["kind"] == "text":
                elem["text"] = sub(elem["text"])
            if elem["kind"] == "table":
                elem["rows"] = [[sub(text) for text in row] for row in elem["rows"]]
    if data.get("notes"):
        data["notes"] = sub(data["notes"])
    return Scene.model_validate(data)


def recompose(
    source: Path,
    output: Path,
    plan: Narrative | dict,
    *,
    links: list[Link] | None = None,
    adaptive: bool = True,
) -> dict:
    """Build selected scenes only. Source identity and chart provenance are mandatory."""
    from .narrative_io import Rebuild
    from .relations import apply_links

    spec = apply_links(Narrative.model_validate(plan), links)
    src = Rebuild(Path(source))
    if spec.source_sha256 != src.digest:
        raise ValueError("原稿与设计计划摘要不符")
    if abs(src.width / src.height - W / H) > 0.004:
        raise ValueError("目前仅支持 16:9 稿件")
    original = Presentation(io.BytesIO(src.raw))
    charts = [
        [shape.chart for shape in slide.shapes if shape.has_chart] for slide in original.slides
    ]
    bound = []
    for scene in spec.scenes:
        p = scene.page
        if p > len(src.slides):
            raise ValueError("计划页码超出原稿")
        try:
            bound.append(_bind(scene, charts))
        except (ValueError, LayoutError) as e:
            raise LayoutError(f"第 {p} 页 · {e}") from e
    from .quality_loop import deliver

    return deliver(src, source, output, bound, adaptive)


def read_plan(path: Path) -> Narrative:
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".json":
        raise ValueError("需要普通 JSON 设计计划")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("只读普通文件")
        data = f.read(8_388_609)
    if len(data) > 8_388_608:
        raise ValueError("设计计划超过 8 MiB")
    return Narrative.model_validate_json(data)


def inspect_source(source: Path):
    """Return local inputs for an author. Never return slide text to an MCP caller."""
    src = Package(source)
    deck = Presentation(io.BytesIO(src._raw))
    return {
        "source_sha256": src.digest,
        "pages": [
            {
                "page": i,
                "text": [sh.text for sh in s.shapes if sh.has_text_frame and sh.text],
                "charts": [
                    {
                        "index": j,
                        "series": [{"name": z.name, "values": list(z.values)} for z in c.series],
                        "categories": [[a.label for a in plot.categories] for plot in c.plots],
                    }
                    for j, c in enumerate((sh.chart for sh in s.shapes if sh.has_chart), 1)
                ],
            }
            for i, s in enumerate(deck.slides, 1)
        ],
    }
