"""Inspect the structure behind a deck's visual rhythm, independent of the authoring model.

All geometry is a fraction of the slide. Font checks use a 540 pt high reference
canvas; contrast uses only resolved, opaque colors. Counts are review signals,
never an overall design grade or a substitute for rendered-page checks.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from unicodedata import east_asian_width

from defusedxml.ElementTree import fromstring
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from .reading import contrast as _contrast

Box = tuple[float, float, float, float]


def _color(node, palette):
    """Unknown fills, tint transforms, and transparency are deliberately not scored."""
    if node is None or not len(node):
        return None
    item = node[0]
    if len(item):
        return None
    value = item.get("val", "")
    if item.tag.endswith("}schemeClr"):
        return palette.get(value)
    if item.tag.endswith("}sysClr"):
        value = item.get("lastClr", "")
    elif not item.tag.endswith("}srgbClr"):
        return None
    return value.upper() if re.fullmatch("[a-fA-F0-9]{6}", value) else None


def _colors(slide):
    layout = slide.slide_layout
    master = layout.slide_master
    palette = {}
    try:
        theme = fromstring(master.part.part_related_by(RT.THEME).blob)
    except (KeyError, ValueError):
        theme = None
    if theme is not None:
        for tone in theme.findall("{*}themeElements/{*}clrScheme/*"):
            palette[tone.tag.split("}")[-1]] = _color(tone, {})
    for node in (master._element, layout._element, slide._element):
        for path in ("{*}clrMap", "{*}clrMapOvr/{*}overrideClrMapping"):
            mapping = node.find(path)
            if mapping is not None:
                palette.update({key: palette.get(value) for key, value in mapping.attrib.items()})
    for node in (slide._element, layout._element, master._element):
        bg = node.find("{*}cSld/{*}bg")
        if bg is not None:
            ref = bg.find("{*}bgRef")
            if ref is not None and ref.get("idx") == "1001":
                return palette, _color(ref, palette)
            return palette, _color(bg.find("{*}bgPr/{*}solidFill"), palette)
    return palette, None


@dataclass
class Zone:
    box: Box
    chars: int
    units: float
    sizes: Counter

    @property
    def large(self):
        return max(self.sizes, default=0)

    @property
    def cy(self):
        return self.box[1] + self.box[3] / 2


def _backdrop(layers, box):
    x, y, w, h = box
    for ident, (a, b, c, d), color, panel in reversed(layers):
        overlap = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
        if overlap >= 0.75 * w * h:
            return color, ident if panel else None
        if overlap > 0.2 * w * h:
            # No reliable single background color behind this text.
            return None, None
    return None, None


def _page(slide, index, width, height):
    palette, bg = _colors(slide)
    layers = [(None, (0, 0, 1, 1), bg, False)]
    text = []
    cards = {}
    visuals = Counter()
    low = set()
    tested = 0
    minimum = None
    unresolved = 0
    scale = 540 / height.pt
    for shape in slide.shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            # Children use their own coordinate system. Do not invent positions.
            unresolved += 1
            continue
        if None in (shape.left, shape.top, shape.width, shape.height):
            unresolved += 1
            continue
        box = (shape.left / width, shape.top / height, shape.width / width, shape.height / height)
        _x, _y, w, h = box
        if min(w, h) <= 0:
            continue
        if shape.has_chart or shape.has_table or shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            kind = "chart" if shape.has_chart else "table" if shape.has_table else "picture"
            visuals[kind] += w * h
            layers.append((shape.shape_id, box, None, False))
            continue
        if not shape.has_text_frame:
            continue
        props = shape._element.find("{*}spPr")
        if props is not None:
            fill = props.find("{*}solidFill")
            rect = props.find("{*}prstGeom")
            if fill is not None or any(
                props.find("{*}" + name) is not None
                for name in ("gradFill", "blipFill", "pattFill")
            ):
                solid = _color(fill, palette)
                is_rect = rect is not None and rect.get("prst") in {
                    "rect",
                    "roundRect",
                    "round1Rect",
                    "round2SameRect",
                }
                under, _ = _backdrop(layers, box)
                visible = solid and (not under or _contrast(under, solid) > 1.03)
                panel = bool(
                    is_rect and visible and w >= 0.09 and h >= 0.065 and 0.012 <= w * h < 0.38
                )
                layers.append((shape.shape_id, box, solid if is_rect else None, panel))
        if not shape.text.strip():
            continue
        background, card = _backdrop(layers, box)
        chars = 0
        units = 0
        sizes = Counter()
        for paragraph in shape.text_frame.paragraphs:
            default = paragraph._p.find("{*}pPr/{*}defRPr")
            for run in paragraph.runs:
                value = "".join(run.text.split())
                if not value:
                    continue
                chars += len(value)
                units += sum(1 if east_asian_width(c) in "WF" else 0.5 for c in value)
                props = run._r.find("{*}rPr")
                parents = [p for p in (props, default) if p is not None]
                sz = next((p.get("sz") for p in parents if p.get("sz")), None)
                size = round(float(sz) * scale / 100, 1) if sz else None
                if size:
                    sizes[size] += len(value)
                fill = next(
                    (p.find("{*}solidFill") for p in parents if p.find("{*}solidFill") is not None),
                    None,
                )
                ink = _color(fill, palette)
                if ink and background:
                    tested += len(value)
                    ratio = _contrast(ink, background)
                    minimum = min(minimum or ratio, ratio)
                    if ratio < (3 if size and size >= 18 else 4.5):
                        low.add(shape.shape_id)
        if chars:
            text.append(Zone(box, chars, units, sizes))
            if card is not None:
                cards[card] = next(layer[1] for layer in reversed(layers) if layer[0] == card)
    heading = max(
        (z for z in text if z.cy < 0.245 and z.box[2] >= 0.3 and z.large >= 21),
        key=lambda z: z.large,
        default=None,
    )
    body = [z for z in text if z is not heading and 0.09 < z.cy < 0.92]
    sizes = Counter()
    for z in body:
        sizes.update(z.sizes)
    chars = sum(z.chars for z in body)
    units = sum(z.units for z in body)
    mid = median(sizes.elements()) if sizes else None
    small = sum(n for pt, n in sizes.items() if pt < 16)
    known = sizes.total()
    enough = known >= max(1, 0.5 * chars)
    peak = max(sizes, default=0)
    panel_boxes = list(cards.values())
    flow, signature = _flow(body, panel_boxes, visuals)
    signals = []
    if units >= 135:
        signals.append("dense")
    if enough and small >= 30 and small >= 0.4 * known:
        signals.append("small")
    if (
        enough
        and units >= 50
        and (len(body) >= 3 or heading is None)
        and peak < mid * 1.21
        and not visuals
    ):
        signals.append("flat")
    if low:
        signals.append("contrast")
    return {
        "page": index,
        "title_box": [round(v, 4) for v in heading.box] if heading else None,
        "body_chars": chars,
        "body_units": round(units, 1),
        "body_zones": len(body),
        "body_median_pt": mid,
        "body_max_pt": peak or None,
        "small_body_chars": small,
        "known_size_chars": known,
        "panel_count": len(cards),
        "flow": flow,
        "anchors": signature,
        "contrast_checked_chars": tested,
        "contrast_unknown_chars": sum(z.chars for z in text) - tested,
        "min_contrast": round(minimum, 2) if minimum is not None else None,
        "low_contrast_shape_ids": sorted(low),
        "unresolved_objects": unresolved,
        "signals": signals,
    }


def _flow(body, panels, visuals):
    # A dominant data display has legitimate reasons for a stable frame.
    if visuals and sum(visuals.values()) >= 0.115:
        return visuals.most_common(1)[0][0], []
    boxes = panels if len(panels) >= 2 else [z.box for z in body if z.units >= 3]
    if len(boxes) < 2:
        return "single", []
    signature = sorted(
        [
            [round(x + w / 2, 3), round(y + h / 2, 3), round(w, 3), round(h, 3)]
            for x, y, w, h in boxes
        ]
    )
    x, y, w, h = zip(*signature, strict=True)
    if max(y) - min(y) < 0.12:
        kind = "row"
    elif max(x) - min(x) < 0.12:
        kind = "stack"
    elif max(h) > min(h) * 1.8 or max(w) > min(w) * 1.8:
        kind = "split"
    else:
        kind = "grid"
    return kind, signature


def _streaks(pages, kind, match, least):
    """Match the first page of each run to prevent gradual drift hiding real changes."""
    i = 0
    while i < len(pages):
        j = i + 1
        while j < len(pages) and match(pages[i], pages[j]):
            j += 1
        if j - i >= least:
            yield {
                "kind": kind,
                "start": i + 1,
                "end": j,
                "length": j - i,
                "warning": kind != "title",
            }
        i = j if j - i >= least else i + 1


def _title(a, b):
    x, y = a["title_box"], b["title_box"]
    return bool(x and y and _distance(x, y) <= 0.025)


def _panels(a, b):
    return all(_has_panels(p) for p in (a, b))


def _has_panels(p):
    return p["panel_count"] >= 2 and bool(p["anchors"])


def _similar(a, b):
    left, right = a["anchors"], b["anchors"]
    if a["flow"] != b["flow"] or not left or len(left) != len(right):
        return False
    # A one-to-one nearest-neighbour match ignores layer order and minor nudges.
    right = right.copy()
    for box in left:
        nearest = min(range(len(right)), key=lambda n: _distance(box, right[n]))
        if _distance(box, right.pop(nearest)) > 0.075:
            return False
    return True


def _distance(a, b):
    return max(abs(x - y) for x, y in zip(a, b, strict=True))


def assess(path: str | Path) -> dict:
    """Return JSON diagnostics for trusted native decks, excluding document text.

    Only runs of three or more pages qualify for reported maxima. Text above
    and below the main reading area is checked for contrast but excluded
    from body density. Unknown inherited colors and groups remain unscored.
    """
    deck = Presentation(str(path))
    if not 1 <= len(deck.slides) <= 256:
        raise ValueError("仅支持 1 至 256 页演示文稿")
    pages = [_page(s, i, deck.slide_width, deck.slide_height) for i, s in enumerate(deck.slides, 1)]
    runs = []
    for kind, match in [("title", _title), ("panels", _panels), ("flow", _similar)]:
        runs.extend(_streaks(pages, kind, match, 3))
    warnings = []
    # An occasional data display can break a continuous streak while much
    # of the chapter remains a succession of identically framed cards.
    for run in runs:
        if run["kind"] == "title":
            subset = pages[run["start"] - 1 : run["end"]]
            affected = [p["page"] for p in subset if _has_panels(p)]
            run["panel_pages"] = affected
            if (
                len(affected) >= 4
                and len(affected) >= 0.7 * len(subset)
                and not any(
                    r["kind"] == "panels" and r["start"] <= run["start"] and r["end"] >= run["end"]
                    for r in runs
                )
            ):
                warnings.append(
                    f"第 {run['start']}–{run['end']} 页标题位置一致，{len(affected)} 页使用多组载文色块"
                )
                run["warning"] = True
    for run in runs:
        if not run["warning"] or run["kind"] == "title":
            continue
        prefix = f"第 {run['start']}–{run['end']} 页"
        if run["kind"] == "panels":
            if any(
                r["kind"] == "title"
                and r["warning"]
                and r["start"] <= run["start"]
                and r["end"] >= run["end"]
                for r in runs
            ):
                continue
            fixed = all(
                _title(pages[run["start"] - 1], other) for other in pages[run["start"] : run["end"]]
            )
            warnings.append(
                prefix
                + ("标题位置重复且" if fixed else "")
                + "连续使用多个载文色块，检查是否可用图形直接表达关系"
            )
        elif not any(
            r["kind"] == "panels" and r["start"] <= run["start"] and r["end"] >= run["end"]
            for r in runs
        ):
            warnings.append(prefix + "正文阅读区域的位置与大小反复相近，检查连续阅读是否需要变化")
    messages = {
        "dense": "正文较密，可把解释移至讲者备注",
        "small": "正文中小字号占比较高，请复核远距阅读",
        "flat": "正文缺少明显字号层级，可突出主要证据",
        "contrast": "文字与实色背景对比较低，请核对配色",
    }
    for p in pages:
        if p["signals"]:
            warnings.append(f"第 {p['page']} 页 " + "，".join(messages[s] for s in p["signals"]))
    counts = Counter(s for p in pages for s in p["signals"])
    summary = {
        "pages": len(pages),
        "panel_count": sum(p["panel_count"] for p in pages),
        "panel_pages": sum(p["panel_count"] >= 2 for p in pages),
        "dense_pages": counts["dense"],
        "small_text_pages": counts["small"],
        "flat_pages": counts["flat"],
        "low_contrast_pages": counts["contrast"],
        "flows": dict(Counter(p["flow"] for p in pages)),
        **{
            f"max_{kind}_run": max((r["length"] for r in runs if r["kind"] == kind), default=0)
            for kind in ("title", "panels", "flow")
        },
    }
    summary["max_panel_run"] = summary.pop("max_panels_run")
    summary["unresolved_objects"] = sum(p["unresolved_objects"] for p in pages)
    summary["contrast_unknown_chars"] = sum(p["contrast_unknown_chars"] for p in pages)
    return {"warnings": warnings, "pages": pages, "runs": runs, "summary": summary}
