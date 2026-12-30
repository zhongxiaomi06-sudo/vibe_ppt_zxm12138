"""Lossless-content reformatting. Complex pages keep their geometry and original assets."""

import re
import unicodedata
from copy import deepcopy
from pathlib import Path

from .knowledge import PALETTES, THEMES, palette
from .package import Package
from .printart import NS, STAMP, Press, add, arc, tag

# Inks, spot colour, paper, half-tone, reverse stock, reverse accent.
STOCK = {
    "technical": ("121F37", "193FCD", "F2F4F8", "4C5D74", "193FCD", "F9D666"),
    "editorial": ("251D18", "BC3420", "FBF8F2", "65584E", "A82B19", "FFCB95"),
    "ledger": ("102C24", "006450", "F5F6EF", "486557", "073B34", "C9EE89"),
    "documentary": ("25241F", "865217", "F6F1E7", "685C4B", "28271F", "EEC573"),
}
STYLES = {
    "technical": r"technical|科技|技术|蓝色?|钴蓝|代码|理工|工程",
    "editorial": r"editorial|杂志|编辑|朱红|红色?|人文|海报|报刊",
    "ledger": r"ledger|财经|金融|绿色?|松绿|商务|商业|财报",
    "documentary": r"documentary|纪实|学术|论文|书卷|暖色?|米白|极简|素雅",
}


def choose_style(instruction: str) -> str:
    for key, pattern in STYLES.items():
        if re.search(pattern, instruction, re.IGNORECASE):
            return key
    return "editorial"


def _scope(text, n):
    clean = re.sub(r"\s+", "", text.lower())
    clean = clean.replace("最后一页", f"第{n}页").replace("首页", "封面").replace("末页", "封底")
    for i, word in enumerate("一二三四五六七八九十", 1):
        clean = clean.replace(f"第{word}页", f"第{i}页")
    if re.search(
        r"不要|不重排|不动|别改|别动|不修改|禁止|除去|保持|不变|删|换图|替换|改写|翻译|添加|插入|新增|改成.{0,3}字[体号]|[0-9]+(?:pt|磅)|不要.{0,3}(红|蓝|绿|暖)|除.{1,12}外|跳过|保留.{0,3}页|不改.{0,4}页",
        clean,
    ):
        raise ValueError("重排只处理版式和配色，不改正文。请明确要处理的页码和风格")
    selection = set()
    clean = clean.replace("封面", "第1页").replace("封底", f"第{n}页")

    def collect(m):
        lo, hi = int(m[1]), int(m[2] or m[1])
        if not 1 <= lo <= hi <= n:
            raise ValueError(f"页码范围须在 1 至 {n} 内")
        selection.update(range(lo, hi + 1))
        return ""

    rest = re.sub(r"第?(\d+)(?:页?[-~～—–至到]第?(\d+))?页", collect, clean)
    rest = (
        rest.replace("全部页面", "").replace("所有页面", "").replace("全页", "").replace("整页", "")
    )
    if (
        re.search(
            r"第|[0-9]|几页|前.{0,4}页|后.{0,4}页|[一二三四五六七八九十]页|[单双奇偶]数?页|内页|本页|当前页|这页|那页|页[码数]?",
            rest,
        )
        or ("仅" in rest or "只" in rest)
        and not selection
    ):
        raise ValueError("范围不明确。请写成「第2页」「第3-5页」或「封面」")
    return selection or set(range(1, n + 1))


def _units(t):
    return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.61 for c in t)


def _color(r, c):
    fill = r.find("a:solidFill", NS)
    if fill is None:
        fill = add(r, "a:solidFill")
        r.insert(1 if r.find("a:ln", NS) is not None else 0, fill)
    fill.clear()
    add(fill, "a:srgbClr", val=c)


class Text:
    def __init__(self, sp, w, h):
        self.sp, self.w, self.h = sp, w, h
        self.value = "".join(t.text or "" for t in sp.findall(".//a:t", NS))
        self.runs = sp.findall("p:txBody/a:p/a:r", NS)
        self.props = sp.findall("p:txBody/a:p/a:r/a:rPr", NS)
        self.size = max([int(x.get("sz", 0)) / 100 for x in self.props] + [0]) * 12700 / h
        self.offset = sp.find("p:spPr/a:xfrm/a:off", NS)
        self.ext = sp.find("p:spPr/a:xfrm/a:ext", NS)
        self.y = float(self.offset.get("y")) / h if self.offset is not None else 0

    def place(self, x, y, w, h, size, color, bold=False, font="PingFang SC", align="l", split=0):
        # All sizes are fractions of slide height. Never resize the text of a chart.
        self.offset.attrib.update({"x": str(round(x * self.w)), "y": str(round(y * self.h))})
        self.ext.attrib.update({"cx": str(round(w * self.w)), "cy": str(round(h * self.h))})
        body = self.sp.find("p:txBody/a:bodyPr", NS)
        body.attrib.update({"anchor": "ctr", "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"})
        for p in self.sp.findall("p:txBody/a:p", NS):
            pp = p.find("a:pPr", NS)
            if pp is None:
                pp = add(p, "a:pPr")
                p.insert(0, pp)
            pp.set("algn", align)
        for r in self.props:
            r.set("b", "1" if bold else "0")
            r.set("sz", str(round(size * self.h / 127)))
            _color(r, color)
            for kind in ("latin", "ea"):
                f = r.find("a:" + kind, NS)
                if f is None:
                    tails = {"cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst"}
                    if kind == "latin":
                        tails.add("ea")
                    pos = next(
                        (i for i, ch in enumerate(r) if ch.tag in {tag("a:" + t) for t in tails}),
                        len(r),
                    )
                    f = add(r, "a:" + kind)
                    r.insert(pos, f)
                f.set(
                    "typeface",
                    font if kind == "ea" else ("Georgia" if font == "Songti SC" else "Arial"),
                )
        if split and len(self.runs) == 1:
            old = self.runs[0]
            new = deepcopy(old)
            old.find("a:t", NS).text = self.value[:split]
            new.find("a:t", NS).text = self.value[split:]
            old.addnext(new)
            old.addnext(old.makeelement(tag("a:br")))


def _split(text):
    cut = min(
        (m.end() for m in re.finditer("[，。？！：、]", text) if 2 <= m.end() <= len(text) - 2),
        key=lambda n: abs(len(text) / 2 - n),
        default=0,
    )
    if not cut:
        cut = next((m.start() for m in re.finditer("「|『|“", text) if m.start() > 2), 0)
    return cut


def _ink(sp, ink, accent, mute):
    for s in sp.findall(".//a:srgbClr", NS):
        val = s.get("val", "").upper()
        if val in {"C0392B", *[p[1] for p in STOCK.values()]}:
            s.set("val", accent)
        elif val in {"1A1A1A", "000000", *[p[0] for p in STOCK.values()]}:
            s.set("val", ink)
        elif val in {"595959", "4B5563", *[p[3] for p in STOCK.values()]}:
            s.set("val", mute)


def _background(slide, c):
    slide.find("p:cSld/p:bg/p:bgPr/a:solidFill/a:srgbClr", NS).set("val", c)


def _talk(slide, press, ts, style, first):
    ink, spot, paper, mute, night, flash = STOCK[style]
    num, title, *rest = ts
    footer = next((s for s in rest if re.fullmatch(r"\s*\d+\s*/\s*\d+\s*", s.value)), None)
    if not footer or not re.fullmatch(r"\d{1,3}", num.value):
        return False
    data = [t for t in rest if t != footer]
    if _units(title.value) > 17:
        return False
    serif = "Songti SC" if style in ("editorial", "documentary") else "PingFang SC"
    if (
        first
        and len(data) == 2
        and _units(title.value) < 9
        and all(_units(d.value) < 24 for d in data)
    ):
        _background(slide, night)
        num.place(0.06, 0.058, 0.12, 0.06, 0.035, flash, True)
        press.rule(0.06, 0.15, 0.88, 0.0025, paper)
        title.place(
            0.055, 0.285, 0.575, 0.24, min(0.125, 0.96 / _units(title.value)), paper, True, serif
        )
        data[0].place(0.06, 0.536, 0.57, 0.1, 0.041, flash, True)
        data[1].place(0.06, 0.835, 0.52, 0.09, 0.03, paper)
        footer.place(0.77, 0.835, 0.17, 0.09, 0.025, paper, False, align="r")
        press.frame(0.626, 0.204, 0.331, 0.588).folio(ink, paper, flash)
        return True
    num.place(0.060, 0.056, 0.08, 0.07, 0.036, spot, True)
    footer.place(0.78, 0.882, 0.16, 0.065, 0.025, mute, align="r")
    if len(data) == 1 and _units(data[0].value) < 23:
        main = data[0]
        cut = _split(main.value)
        lines = [main.value[:cut], main.value[cut:]]
        measure = max(map(_units, lines))
        f = min(0.126, 0.994 / max(1, measure))
        reverse = bool(re.search("留|拒绝|停止|失败|风险|不可", main.value))
        fg, bg, accent = (paper, night, flash) if reverse else (ink, paper, spot)
        _background(slide, bg)
        num.place(0.06, 0.067, 0.065, 0.07, 0.037, accent, True)
        title.place(0.131, 0.067, 0.68, 0.07, 0.037, fg, False)
        footer.place(0.76, 0.86, 0.18, 0.07, 0.025, fg, align="r")
        label = main.value
        if re.search("拒绝|停止|禁止", label):
            press.frame(0.452, 0.187, 0.096, 0.171).fill(accent, arc(50, 50, 48))
            press.rule(0.47, 0.262, 0.06, 0.02, bg)
            main.place(
                0.06,
                0.38,
                0.88,
                0.41,
                min(0.137, 1.44 / max(1, measure)),
                fg,
                True,
                serif,
                align="ctr",
                split=cut,
            )
            return True
        if re.search("带走|留|作品|复制|交付", label):
            press.frame(0.057, 0.269, 0.248, 0.441).folio(ink if reverse else spot, paper, flash)
            main.place(0.362, 0.228, 0.599, 0.54, f, fg, True, serif, split=cut)
            return True
        main.place(0.055, 0.227, 0.59, 0.55, f, fg, True, serif, split=cut)
        art = press.frame(0.674, 0.285, 0.247, 0.439)
        if re.search("小时|时间|周期|周末|倒计时|分钟", label):
            art.clock(paper, spot) if not reverse else art.clock(night, flash)
        elif re.search("拒绝|选择|对面|边界|开关|工作", label):
            art.gates(accent, bg)
        else:
            art.orbit(accent, bg)
        return True
    title.place(
        0.055, 0.124, 0.88, 0.13, min(0.079, 1.42 / max(1, _units(title.value))), ink, True, serif
    )
    if len(data) == 6 and all(re.fullmatch(r"\d+", s.value) for s in data[::2]):
        for i, (n, description) in enumerate(zip(data[::2], data[1::2])):
            y = 0.323 + i * 0.17
            press.rule(0.06, y, 0.875, 0.0023, spot if i == 0 else mute)
            n.place(0.06, y + 0.012, 0.11, 0.14, 0.049, spot, True)
            description.place(
                0.193,
                y + 0.012,
                0.74,
                0.14,
                min(0.059, 1.24 / max(1, _units(description.value))),
                ink,
                True,
            )
    elif len(data) == 6 and data[0].y < 0.3 and all(d.y > 0.47 for d in data[1:]):
        data[0].place(0.06, 0.269, 0.85, 0.082, 0.035, mute)
        for d in data[1:]:
            for run in d.props:
                run.set("sz", str(round(0.042 * d.h / 127)))
    elif len(data) == 4 and max(_units(d.value) for d in data) < 9:
        press.rule(0.06, 0.357, 0.88, 0.004, ink)
        press.rule(0.5, 0.36, 0.001, 0.39, mute)
        for i, (n, v) in enumerate(zip(data[::2], data[1::2])):
            x = 0.06 + i * 0.48
            n.place(x, 0.406, 0.37, 0.07, 0.035, mute)
            v.place(
                x,
                0.493,
                0.4,
                0.193,
                min(0.112, 0.67 / max(_units(v.value), 1)),
                spot if i else ink,
                True,
                serif,
            )
    elif len(data) == 2 and data[0].value in ("?", "？"):
        data[0].place(0.054, 0.324, 0.28, 0.42, 0.31, spot, True, "Songti SC")
        data[1].place(
            0.29, 0.316, 0.606, 0.44, 0.057, ink, True, serif, split=_split(data[1].value)
        )
    return True


def _compose(slide, w, h, style, first):
    root = slide.find("p:cSld/p:spTree", NS)
    background = slide.find("p:cSld/p:bg/p:bgPr/a:solidFill/a:srgbClr", NS)
    if root is None or len(root) < 3 or not 1.70 < w / h < 1.82:
        return "protected"
    # Protect complex hierarchies, inherited and photographic grounds from recolouring.
    if background is None or any(
        root.find(q, NS) is not None for q in ("p:pic", "p:grpSp", "p:contentPart")
    ):
        return "protected"
    if any(
        r.find("a:" + fill, NS) is not None
        for r in root.findall(".//a:rPr", NS)
        for fill in ("noFill", "gradFill", "blipFill", "pattFill", "grpFill")
    ):
        return "protected"
    for original in [*THEMES.values(), *(palette(s, "miyu") for s in PALETTES)]:
        if background.get("val") in (original.paper, original.night):
            target = palette(style, "miyu")
            colors = {getattr(original, c): getattr(target, c) for c in vars(original)}
            for node in slide.findall("p:cSld//a:srgbClr", NS):
                if node.get("val") in colors:
                    node.set("val", colors[node.get("val")])
            return "native-palette"
    allowed = {"FFFFFF", *[c[i] for c in STOCK.values() for i in (2, 4)]}
    if background.get("val", "").upper() not in allowed:
        return "protected"
    shapes = root.findall("p:sp", NS)
    ts = [
        Text(sp, w, h)
        for sp in shapes
        if any((a.text or "").strip() for a in sp.findall(".//a:t", NS))
    ]
    if not ts:
        return "protected"
    for sp in shapes:
        nv = sp.find("p:nvSpPr/p:cNvPr", NS)
        if (
            nv is not None
            and nv.get("name", "").startswith(STAMP)
            and sp.find("p:txBody", NS) is None
        ):
            root.remove(sp)
    press = Press(root, w, h)
    ink, spot, paper, mute, night, flash = STOCK[style]
    safe = all(
        t.offset is not None
        and t.ext is not None
        and t.props
        and t.sp.find("p:txBody/a:bodyPr", NS) is not None
        and (i > 1 and len(ts) > 10 or t.sp.find("p:spPr/a:noFill", NS) is not None)
        for i, t in enumerate(ts)
    )
    simple = not any(sp.tag in (tag("p:graphicFrame"), tag("p:cxnSp")) for sp in root)
    _background(slide, paper if simple and len(ts) < 11 else "FFFFFF")
    for sp in root.findall("p:sp", NS):
        _ink(sp, ink, spot, mute)
    if (
        safe
        and simple
        and len(ts) == 2
        and re.fullmatch(r"Q\s*&\s*A|答疑|谢谢", ts[0].value, re.IGNORECASE)
    ):
        _background(slide, night)
        ts[0].place(0.055, 0.24, 0.60, 0.52, 0.207, paper, True, "Songti SC")
        ts[1].place(0.76, 0.86, 0.18, 0.07, 0.025, paper, align="r")
        press.frame(0.636, 0.213, 0.307, 0.546).orbit(flash, night)
        return "closing"
    if safe and len(ts) >= 3 and re.fullmatch(r"\d{1,3}", ts[0].value):
        num, title = ts[:2]
        if len(ts) < 11 and simple and _talk(slide, press, ts, style, first):
            return "speech"
        if title.y < 0.18 or first:
            if (
                first
                and len(ts) == 6
                and _units(title.value) < 12
                and root.find("p:graphicFrame/p:xfrm/a:off", NS) is not None
                and int(root.find("p:graphicFrame/p:xfrm/a:off", NS).get("y", "0")) >= 0.60 * h
                and _units(ts[2].value) < 37
                and _units(ts[3].value) < 47
                and not simple
                and len(root.findall("p:graphicFrame", NS)) == 1
            ):
                title.place(
                    0.048,
                    0.179,
                    0.66,
                    0.175,
                    min(0.111, 1.06 / _units(title.value)),
                    ink,
                    True,
                    "Songti SC" if style in ("editorial", "documentary") else "PingFang SC",
                )
                ts[2].place(
                    0.052, 0.376, 0.64, 0.091, min(0.033, 1.07 / max(1, _units(ts[2].value))), ink
                )
                ts[3].place(
                    0.052, 0.489, 0.64, 0.07, min(0.025, 1.1 / max(1, _units(ts[3].value))), mute
                )
                num.place(0.052, 0.055, 0.122, 0.055, 0.03, spot, True)
                press.rule(0.095, 0.081, 0.855, 0.002, ink)
                art = press.frame(0.707, 0.157, 0.246, 0.438)
                if re.search("日元|日本|东京|富士", title.value):
                    art.ridge(ink, spot, "FFFFFF")
                else:
                    art.folio(ink, paper, spot)
                return "market-cover"
            if title.y < 0.1 and 0.033 < title.size < 0.09 and all(t.y > 0.175 for t in ts[2:]):
                size = min(0.062, 1.44 / max(1, _units(title.value)))
                num.place(0.874, 0.043, 0.078, 0.092, 0.045, spot, True, "Songti SC", align="r")
                title.place(
                    0.044,
                    0.029,
                    0.824,
                    0.116,
                    size,
                    ink,
                    True,
                    "Songti SC" if style in ("editorial", "documentary") else "PingFang SC",
                )
                press.rule(0.045, 0.159, 0.91, 0.0019, ink)
                press.rule(0.045, 0.155, 0.064, 0.006, spot)
                return "report"
    return "palette"


def restyle(source: Path, output: Path, instruction: str = "auto") -> dict:
    """Reformat selected pages, publishing an immutable new file. No cloud or LLM."""
    text = instruction.strip()
    if not text or len(text) > 2000:
        raise ValueError("请输入简短的排版要求")
    if not re.search(
        "重排|排版|格式化|优化|美化|留白|风格|重新设计|重做|自动|auto|" + "|".join(STYLES.values()),
        text,
        re.IGNORECASE,
    ):
        raise ValueError("可选自动排版、杂志红、技术蓝、财经绿或暖色纪实")
    pkg = Package(source)
    selected = _scope(text, len(pkg.slides))
    explicit = any(re.search(p, text, re.IGNORECASE) for p in STYLES.values())
    style = (
        choose_style(text)
        if explicit
        else (
            "editorial"
            if any(s.find(".//p:graphicFrame", NS) is not None for s in pkg.slides)
            else "technical"
        )
    )
    decisions = {}
    for i, s in enumerate(pkg.slides, 1):
        if i in selected:
            decisions[str(i)] = _compose(s, pkg.width, pkg.height, style, i == 1)
    if all(v == "protected" for v in decisions.values()):
        raise ValueError("所选页面含复杂背景、分组或图片，无法安全重排，请选择其他页面")
    return {**pkg.save(output), "style": style, "layouts": decisions}
