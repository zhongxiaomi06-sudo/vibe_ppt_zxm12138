"""Publish local narrative edits without round-tripping original Office assets.

The caller supplies native, already laid out XML. Only a static subset is accepted.
A replacement may reposition an existing chart but cannot rebind or omit it.
"""

from __future__ import annotations

import io
import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

from .chart_guard import guard_signed_bars
from .package import (
    _A,
    _BOOK,
    _P,
    _R,
    Package,
    _content,
    _read,
    _relationships,
    _validate_xml,
    _xml,
)
from .sources import SourceError

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_RID = f"{{{_R}}}id"
_CHART = re.compile(r"ppt/charts/chart[0-9]+\.xml")
_NOTES = re.compile(r"ppt/notesSlides/notesSlide[0-9]+\.xml")
_TABLE_URI = "http://schemas.openxmlformats.org/drawingml/2006/table"
_PTAGS = {
    _P + tag
    for tag in (  # noqa: SIM905
        "sld cSld bg bgPr bgRef spTree nvGrpSpPr cNvPr cNvGrpSpPr nvPr grpSpPr sp nvSpPr "
        "cNvSpPr spPr style txBody cxnSp nvCxnSpPr cNvCxnSpPr graphicFrame nvGraphicFramePr "
        "cNvGraphicFramePr xfrm clrMapOvr ph"
    ).split()
}
_ATAGS = {
    _A + tag
    for tag in (  # noqa: SIM905
        "masterClrMapping overrideClrMapping xfrm off ext chOff chExt prstGeom avLst gdLst gd "
        "custGeom ahLst cxnLst rect pathLst path moveTo lnTo pt close arcTo quadBezTo cubicBezTo "
        "solidFill noFill srgbClr schemeClr sysClr shade tint lumMod lumOff alpha ln prstDash "
        "headEnd tailEnd round bevel miter effectLst lnRef fillRef effectRef fontRef spLocks "
        "cxnSpLocks graphicFrameLocks stCxn endCxn bodyPr noAutofit normAutofit spAutoFit lstStyle "
        "p pPr lnSpc spcPts spcPct spcBef spcAft buNone buChar defRPr r rPr br t endParaRPr "
        "latin ea cs sym graphic graphicData tbl tblPr tableStyleId tblGrid gridCol tr tc txBody "
        "tcPr lnL lnR lnT lnB lnTlToBr lnBlToTr"
    ).split()
}
_OBJECTS = {_P + k for k in ("sp", "cxnSp", "graphicFrame")}


def _serialize(element):
    return ET.tostring(element, encoding="UTF-8", xml_declaration=True, with_tail=False)


def _check_slide(slide, expected):
    _validate_xml(slide)
    _content(slide)
    for n in slide.iter():
        if n.tag not in _PTAGS and n.tag not in _ATAGS and n.tag != _C + "chart":
            raise SourceError("重建页不接受动画、过渡、媒体或未知对象")
        if n.tag == _P + "cNvPr" and not re.fullmatch(r"[0-9]{1,10}", n.get("id", "")):
            raise SourceError("形状 ID 必须为原生整数")
        for key in n.attrib:
            if n.tag == _C + "chart" and key == _RID:
                continue
            if key.startswith("{") and key != "{http://www.w3.org/XML/1998/namespace}space":
                raise SourceError("重建页出现未授权的关系或外部引用")
            if key in {"href", "src", "action", "target", "Target", "TargetMode", "url"}:
                raise SourceError("重建页不支持超链接或外部操作")
    tree = slide.find(_P + "cSld/" + _P + "spTree")
    if (
        len(slide.findall(_P + "cSld")) != 1
        or len(slide.findall(".//" + _P + "spTree")) != 1
        or len(tree) < 3
        or [t.tag for t in tree[:2]] != [_P + "nvGrpSpPr", _P + "grpSpPr"]
    ):
        raise SourceError("页面必须有且仅有一个非空对象树")
    for n in tree[2:]:
        if n.tag not in _OBJECTS:
            raise SourceError("对象树结构无效")
        if len(n.findall("./*/" + _P + "cNvPr")) != 1:
            raise SourceError("页面对象缺少原生 ID")
    for n in slide.iter(*_OBJECTS):
        if n.getparent() is not tree:
            raise SourceError("不能嵌套重建页对象")
    actual = []
    frames = tree.findall(_P + "graphicFrame")
    if any(
        len(slide.findall(".//" + _A + tag)) != len(frames) for tag in ("graphic", "graphicData")
    ):
        raise SourceError("原生数据对象须绑定各自的容器")
    for frame in frames:
        data = frame.findall(_A + "graphic/" + _A + "graphicData")
        if len(data) != 1 or len(data[0]) != 1:
            raise SourceError("原生图表或表格缺少单一数据对象")
        child = data[0][0]
        if child.tag == _C + "chart" and data[0].get("uri") == _C[1:-1] and not len(child):
            actual.append(child.get(_RID))
        elif child.tag != _A + "tbl" or data[0].get("uri") != _TABLE_URI:
            raise SourceError("仅支持原生表格及原图表")
    if len(slide.findall(".//" + _A + "tbl")) != len(frames) - len(actual):
        raise SourceError("表格缺少原生容器")
    if len(actual) != len(slide.findall(".//" + _C + "chart")) or Counter(actual) != Counter(
        expected.keys()
    ):
        raise SourceError("须逐一保留原页图表，不能遗漏、重复或改绑引用")


def _notes(data, body):
    if not isinstance(body, str) or len(body) > 32_000:
        raise SourceError("讲者备注仅支持 32000 字以内的纯文本")
    notes = _xml(data)
    boxes = []
    for shape in notes.iter(_P + "sp"):
        ph = shape.find(_P + "nvSpPr/" + _P + "nvPr/" + _P + "ph")
        if ph is not None and ph.get("type") == "body":
            boxes.append(shape.find(_P + "txBody"))
    if len(boxes) != 1 or boxes[0] is None:
        raise SourceError("无法定位唯一的讲者备注正文")
    box = boxes[0]
    for paragraph in box.findall(_A + "p"):
        box.remove(paragraph)
    for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        paragraph = ET.SubElement(box, _A + "p")
        if line:
            run = ET.SubElement(paragraph, _A + "r")
            ET.SubElement(run, _A + "rPr", lang="zh-CN")
            ET.SubElement(run, _A + "t").text = line
    return _serialize(notes)


def _chart_data(root):
    """Comparison signature for every original label, category, source and cached value."""
    tags = (
        "tx",
        "cat",
        "val",
        "xVal",
        "yVal",
        "f",
        "v",
        "strCache",
        "numCache",
        "multiLvlStrCache",
        "externalData",
        "numFmt",
        "formatCode",
        "axId",
        "order",
    )
    return [
        ET.tostring(node, method="c14n", exclusive=True)
        for node in root.iter(*(_C + k for k in tags))
    ]


def _child(parent, tag, earlier=()):
    child = parent.find(tag)
    if child is None:
        child = ET.Element(tag)
        idx = next(
            (i for i, sibling in enumerate(parent) if sibling.tag not in earlier), len(parent)
        )
        parent.insert(idx, child)
    return child


def _fill(parent, color):
    for child in list(parent):
        if child.tag in {
            _A + v for v in ("solidFill", "gradFill", "pattFill", "blipFill", "noFill")
        }:
            parent.remove(child)
    if color is None:
        _child(parent, _A + "noFill")
    else:
        ET.SubElement(_child(parent, _A + "solidFill"), _A + "srgbClr", val=color)


def _paint(props, color, width=None):
    _fill(props, color)
    if width is not None:
        line = _child(props, _A + "ln", (_A + "solidFill", _A + "noFill"))
        line.set("w", str(round(width * 12700)))
        _fill(line, color)


def _polish(payload: bytes, ink: str, accent: str, muted: str) -> bytes:
    root = _xml(payload)
    data = _chart_data(root)
    plot = root.find(_C + "chart/" + _C + "plotArea")
    if plot is None:
        raise SourceError("图表缺少原生绘图区")
    lines = plot.findall(_C + "lineChart/" + _C + "ser")
    bars = plot.findall(_C + "barChart/" + _C + "ser")
    areas = plot.findall(_C + "areaChart/" + _C + "ser")
    if not (lines or bars):
        raise SourceError("仅支持原生折线、柱形或利差组合图的样式调整")
    before = tuple(_C + n for n in ("idx", "order", "tx"))
    for i, ser in enumerate(lines):
        color = accent if len(lines) > 1 and i == 0 else ink
        _paint(_child(ser, _C + "spPr", before), color, 2.25)
        marker = _child(ser, _C + "marker", (*before, _C + "spPr"))
        _child(marker, _C + "symbol").set("val", "circle")
        _child(marker, _C + "size", (_C + "symbol",)).set("val", "6")
        dot = _child(marker, _C + "spPr", (_C + "symbol", _C + "size"))
        _paint(dot, accent if len(lines) == 1 else color, 0.75)
    # Only the helper pair used to draw a band behind two actual series can be hidden.
    if areas:
        labels = [s.findtext(_C + "tx//" + _C + "v", "").lower() for s in areas]
        if labels != ["base", "gap"] or len(lines) != 2:
            raise SourceError("不能自动隐藏含真实数据的面积系列")
        for ser in areas:
            _paint(_child(ser, _C + "spPr", before), None, 0)
    # Integer labels on fractional time series can contradict exact callouts.
    # Leave formats and values intact so users can turn them back on in Office.
    for plotline in plot.findall(_C + "lineChart"):
        series_values = [v.text or "" for v in plotline.findall(f"{_C}ser/{_C}val//{_C}v")]
        for labels in plotline.iter(_C + "dLbls"):
            fmt = labels.find(_C + "numFmt")
            rounded = (
                fmt is not None
                and fmt.get("formatCode") in ("0", "#,##0")
                and any("." in v for v in series_values)
            )
            # Many decimal labels sit on the adjoining segment when the line is steep.
            dense = len(series_values) >= 7 and any(len(v) >= 5 for v in series_values)
            if rounded or dense:
                for toggle in labels.iter(_C + "showVal"):
                    toggle.set("val", "0")
    for ser in bars:
        _paint(_child(ser, _C + "spPr", before), muted)
        for point in ser.findall(_C + "dPt"):
            _paint(_child(point, _C + "spPr", (_C + "idx", _C + "invertIfNegative")), accent)
    for parent in plot.iter(_C + "catAx", _C + "valAx", _C + "dLbls"):
        color = ink if parent.tag == _C + "dLbls" else muted
        for text in parent.findall(_C + "txPr"):
            for props in text.iter(_A + "defRPr", _A + "rPr", _A + "endParaRPr"):
                props.set("sz", str(max(1550, int(props.get("sz", "1100")))))
            for node in text.iter(_A + "srgbClr"):
                node.set("val", color)
        for grid in parent.findall(_C + "majorGridlines"):
            for tone in grid.iter(_A + "srgbClr"):
                tone.clear()
                tone.set("val", muted)
                ET.SubElement(tone, _A + "alpha", val="24000")
    result = _serialize(root)
    if data != _chart_data(_xml(result)):
        raise SourceError("图表样式影响了标签、原始数值或数据关联")
    return result


class Rebuild:
    """Bind local edits to the ordered slides and relationships in an immutable snapshot."""

    def __init__(self, source: Path):
        pkg = self._pkg = Package(source)
        self.digest = pkg.digest
        self.width, self.height = pkg.width, pkg.height
        self.slides: list[ET._Element] = list(pkg.slides)
        self._charts, self._notes, self._colors = {}, {}, {}
        # A chart also used by a layout or a master may not be styled in isolation.
        all_links = {
            name: _relationships(_xml(payload), name, pkg._files)
            for name, payload in pkg._files.items()
            if name.endswith(".rels")
        }
        self._owners = Counter(target for rels in all_links.values() for _, target in rels.values())
        for i, name in enumerate(pkg._names, 1):
            part = PurePosixPath(name)
            file = str(part.parent / "_rels" / (part.name + ".rels"))
            links = all_links.get(file, {})
            chart_ids = [n.get(_RID) for n in self.slides[i - 1].iter(_C + "chart")]
            if len(set(chart_ids)) != len(chart_ids):
                raise SourceError("原稿同页多次指向同一图表")
            bound = {}
            for rid in chart_ids:
                kind, target = links.get(rid, ("", ""))
                if kind != "chart" or not _CHART.fullmatch(target):
                    raise SourceError("原生图表引用无效")
                bound[rid] = target
            self._charts[i] = bound
            self._notes[i] = [v for k, v in links.values() if k == "notesSlide"]

    @property
    def raw(self) -> bytes:
        """Original validated bytes, for reading data from the same snapshot."""
        return self._pkg._raw

    def _index(self, page):
        if type(page) is not int or page not in self._charts:
            raise SourceError("重建页码超出原稿范围")

    def polish(self, page: int, ink: str, accent: str, muted: str):
        """Opt in to native chart styling. Data, formulas and workbooks are immutable."""
        self._index(page)
        colors = (ink, accent, muted)
        if any(not isinstance(c, str) or not re.fullmatch(r"[0-9A-Fa-f]{6}", c) for c in colors):
            raise SourceError("图表配色需使用六位十六进制 RGB")
        if self._charts[page]:
            self._colors[page] = tuple(c.upper() for c in colors)

    def publish(self, output: Path, pages: dict[int, tuple[ET._Element, str | None]]) -> dict:
        output = Path(output)
        if output.suffix.lower() != ".pptx" or not isinstance(pages, dict) or not pages:
            raise SourceError("需要至少一页设计和一个新的 .pptx 文件名")
        for page in pages:
            self._index(page)
        if self._colors.keys() - pages.keys():
            raise SourceError("未选择的页面不能修改图表样式")
        pkg = self._pkg
        edits, changed, guards = {}, [], []
        for i in sorted(pages):
            pair = pages[i]
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or not isinstance(pair[0], ET._Element)
            ):
                raise SourceError("重建页应提供完整的幻灯片和可选备注")
            xml, notes = pair
            name = pkg._names[i - 1]
            fresh = _serialize(xml)
            replacement = _xml(fresh)
            _check_slide(replacement, self._charts[i])
            changes = {name: fresh} if ET.tostring(replacement) != pkg._initial[i - 1] else {}
            if notes is not None:
                names = self._notes[i]
                if len(names) != 1 or not _NOTES.fullmatch(names[0]) or self._owners[names[0]] != 1:
                    raise SourceError("该页没有单独的备注部件，请保留原备注")
                changes[names[0]] = _notes(pkg._files[names[0]], notes)
            for position, chart in enumerate(self._charts[i].values(), 1):
                payload = pkg._files[chart]
                if i in self._colors:
                    if self._owners[chart] != 1:
                        raise SourceError("共享图表无法单页改色")
                    payload = _polish(payload, *self._colors[i])
                original = _xml(payload)
                signature = _chart_data(original)
                fix = guard_signed_bars(original)
                if fix:
                    if self._owners[chart] != 1:
                        raise SourceError("共享图表无法单页调整负数显示")
                    payload = _serialize(original)
                    if signature != _chart_data(_xml(payload)):
                        raise SourceError("图表纠偏影响了原始数据或公式")
                    guards.append({"page": i, "chart": position, **fix})
                changes[chart] = payload
            changes = {k: v for k, v in changes.items() if pkg._files[k] != v}
            if changes:
                changed.append(i)
                edits.update(changes)
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as temp:
            candidate = Path(temp) / "candidate.pptx"
            with candidate.open("xb") as f:
                if edits:
                    with ZipFile(io.BytesIO(pkg._raw)) as src, ZipFile(f, "w") as dst:
                        dst.comment = src.comment
                        for item in src.infolist():
                            n = item.filename
                            dst.writestr(item, edits.get(n, pkg._files.get(n, b"")))
                else:
                    f.write(pkg._raw)
                f.flush()
                os.fsync(f.fileno())
            saved = Package(candidate)
            if saved._names != pkg._names or saved._files != pkg._files | edits:
                raise SourceError("重建副本的页序或部件校验失败")
            if _read(pkg._source) != pkg._raw:
                raise SourceError("文件已变更，请重新打开原稿")
            os.link(candidate, output)
        return {
            "pages": len(pkg._names),
            "changed": changed,
            **({"chart_guards": guards} if guards else {}),
            "charts": sum(bool(_CHART.fullmatch(n)) for n in pkg._files),
            "workbooks": sum(bool(_BOOK.fullmatch(n)) for n in pkg._files),
            "source_sha256": pkg.digest,
            "output_sha256": saved.digest,
        }
