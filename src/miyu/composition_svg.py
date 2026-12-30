"""A bounded, static SVG subset for model artwork inside a trusted HTML figure."""

from __future__ import annotations

import math
import re
from hashlib import sha256
from xml.etree import ElementTree as ET

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import DefusedXMLParser

_SVG = "http://www.w3.org/2000/svg"
_XLINK = "http://www.w3.org/1999/xlink"
_XML = "http://www.w3.org/XML/1998/namespace"
_LIMIT = 256 * 1024


def _names(s):
    return frozenset(s.split())


_SHAPES = _names("path circle ellipse line polygon polyline rect text use")
_RESOURCES = _names("defs symbol clipPath mask marker pattern linearGradient radialGradient filter")
_NON_GEOMETRY = _names("title desc linearGradient radialGradient filter stop")
_TAGS = _SHAPES | _names("""
    svg defs g title desc symbol tspan textPath clipPath mask marker pattern
    linearGradient radialGradient stop filter feBlend feColorMatrix feComponentTransfer
    feComposite feConvolveMatrix feDiffuseLighting feDisplacementMap feDistantLight
    feDropShadow feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur feMerge feMergeNode
    feMorphology feOffset fePointLight feSpecularLighting feSpotLight feTile feTurbulence
""")
_STYLE = _names("""
    fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-dasharray
    stroke-dashoffset stroke-linecap stroke-linejoin stroke-miterlimit opacity color
    stop-color stop-opacity flood-color flood-opacity lighting-color color-interpolation
    color-interpolation-filters clip-path clip-rule mask mask-type filter mix-blend-mode
    isolation marker marker-start marker-mid marker-end vector-effect paint-order
    width height background-color font font-size font-family font-style font-weight font-variant font-stretch
    text-anchor dominant-baseline alignment-baseline baseline-shift letter-spacing
    word-spacing text-decoration text-rendering shape-rendering white-space writing-mode
    direction unicode-bidi transform transform-origin transform-box display visibility
""")
_ATTRS = _STYLE | _names("""
    x y x1 y1 x2 y2 cx cy r rx ry fx fy fr dx dy d points rotate pathLength
    width height viewBox preserveAspectRatio version baseProfile textLength
    lengthAdjust startOffset spacing method side offset spreadMethod gradientUnits
    gradientTransform patternUnits patternTransform patternContentUnits clipPathUnits
    maskUnits maskContentUnits markerWidth markerHeight markerUnits orient refX refY
    filterUnits primitiveUnits in in2 result stdDeviation mode values type operator
    k1 k2 k3 k4 radius scale seed baseFrequency numOctaves stitchTiles edgeMode
    xChannelSelector yChannelSelector tableValues slope intercept amplitude exponent
    bias divisor order kernelMatrix kernelUnitLength targetX targetY preserveAlpha
    surfaceScale diffuseConstant specularConstant specularExponent azimuth elevation
    z pointsAtX pointsAtY pointsAtZ limitingConeAngle
""")
_NAME = r"[\w.-]{1,128}"
_URL = re.compile(r"""url\(\s*(['"]?)#(""" + _NAME + r""")\1\s*\)""", re.IGNORECASE)
_FUNCTIONS = re.compile(
    r"(?:rgba?|hsla?|hwb|translate[xy]?|rotate|scale[xy]?|skew[xy]?|matrix|"
    r"blur|brightness|contrast|grayscale|hue-rotate|invert|opacity|saturate|sepia)"
    r"\([\w.,%+\s/-]+\)",
    re.IGNORECASE,
)
_CLASS = re.compile(r"\s*(\.[\w-]+(?:\s*,\s*\.[\w-]+)*)\s*\{([^{}]*)\}")
_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?"


class _Builder(ET.TreeBuilder):
    depth = count = 0

    def start(self, tag, attrs):
        self.depth += 1
        self.count += 1
        if self.depth > 49 or self.count > 1501:
            raise ValueError("SVG 超过 48 层或 1500 个元素，请简化路径和分组")
        return super().start(tag.removeprefix("{" + _SVG + "}"), attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag.removeprefix("{" + _SVG + "}"))

    def pi(self, target, text):
        raise ValueError("SVG 不允许处理指令或外部样式表")


def _parse(source):
    if not isinstance(source, str) or len(source) > _LIMIT or len(source.encode()) > _LIMIT:
        raise ValueError("请提供不超过 256 KiB 的 SVG 文本")
    raw = source.strip().lstrip("\ufeff").strip()
    fence = re.fullmatch(r"\x60{3}(?:svg|xml|html)?(.*)\x60{3}", raw, re.IGNORECASE | re.DOTALL)
    raw = re.sub(r"^<\?xml\s+[^?]*\?>", "", fence[1].strip() if fence else raw)
    parser = DefusedXMLParser(target=_Builder(), forbid_dtd=True)
    try:
        parser.feed(f'<svg xmlns:xlink="{_XLINK}" xmlns:svg="{_SVG}">{raw}</svg>')
        wrapper = parser.close()
    except (ET.ParseError, DefusedXmlException) as exc:
        raise ValueError("SVG 解析失败，请检查 XML 闭合标签、转义和命名空间，禁用 DTD") from exc
    for node in wrapper.iter():
        if node.tag not in {"text", "tspan", "textPath", "title", "desc", "style"} and (
            (node.text or "").strip() or any((child.tail or "").strip() for child in node)
        ):
            raise ValueError("仅提交 SVG，文字请置于 text 或 tspan 中")
        if node.tag in {"title", "desc", "style"} and len(node):
            raise ValueError("SVG 的标题、说明与样式中不允许嵌套标签")
    if len(wrapper) == 1 and wrapper[0].tag == "svg":
        return wrapper[0]
    return wrapper


def _declarations(style):
    result = {}
    for item in style.split(";"):
        if not item.strip():
            continue
        key, _, value = item.partition(":")
        key = key.strip().lower()
        if key not in _STYLE or not value.strip():
            raise ValueError("SVG 仅支持静态绘图属性，请移除布局、动画或自定义 CSS")
        value = value.strip()
        if not _URL.fullmatch(value):
            _check_value(value)
        result[key] = value
    return result


def _classes(root):
    # Compile simple classes into inline styles. No selector reaches the host DOM.
    rules = []
    for parent in list(root.iter()):
        for node in parent.findall("style"):
            if set(node.attrib) - {"type"}:
                raise ValueError("请用普通 SVG 行内样式")
            css = (node.text or "").strip()
            pos = 0
            while pos < len(css):
                match = _CLASS.match(css, pos)
                if not match or len(rules) >= 128:
                    raise ValueError("SVG 样式表仅支持简单 .类名 选择器，请改用行内样式")
                rules.append((set(re.findall(r"\.([\w-]+)", match[1])), _declarations(match[2])))
                pos = match.end()
            parent.remove(node)
    return rules


def _check_value(value):
    # Reject escapes, comments, custom functions, at-rules and declaration delimiters.
    if not re.fullmatch(r"""[\w\s.,#%+'"-]*""", _FUNCTIONS.sub("", value)):
        raise ValueError("SVG 属性仅支持静态值及 url(#id)，请移除外链和复杂 CSS")


def _value(value, ids, links):
    if match := _URL.fullmatch(value):
        links.append(match[2])
        if match[2] not in ids:
            raise ValueError("SVG 样式只能引用本图内已定义的 ID")
        return f"url(#{ids[match[2]]})"
    _check_value(value)
    return value


def _attributes(node, rules, ids, links):
    attrs = dict(node.attrib)
    node.attrib.clear()
    styles = {}
    names = set(attrs.pop("class", "").split())
    for selectors, values in rules:
        if names & selectors:
            styles.update(values)
    styles.update(_declarations(attrs.pop("style", "")))
    if styles:
        node.set("style", ";".join(f"{k}:{_value(v, ids, links)}" for k, v in styles.items()))
    for key, value in attrs.items():
        if key == "viewbox":
            if "viewBox" in attrs:
                raise ValueError("请仅保留一个 viewBox")
            key = "viewBox"
        if key == "id":
            node.set("id", ids[value])
        elif key in {"href", f"{{{_XLINK}}}href"}:
            if not value.startswith("#") or value[1:] not in ids or "href" in node.attrib:
                raise ValueError("SVG href 只能引用本图内唯一的 #id")
            links.append(value[1:])
            node.set("href", "#" + ids[value[1:]])
        elif key in {f"{{{_XML}}}space", f"{{{_XML}}}lang", "role", "aria-label", "aria-hidden"}:
            node.set(key, value)
        elif key in _ATTRS:
            node.set(key, _value(value.strip(), ids, links))
        else:
            raise ValueError("SVG 含不支持的属性，请移除事件、外部资源及自定义属性")


def _check_links(root, targets, links):
    """Account for expansion through use, pattern, filter and gradient references."""
    remaining = 12000

    def walk(node, depth):
        nonlocal remaining
        remaining -= 1
        if depth > 64 or remaining < 0:
            raise ValueError("SVG 内部引用循环或展开过大，请减少嵌套引用")
        for child in node:
            walk(child, depth + 1)
        for key in links[node]:
            walk(targets[key], depth + 1)

    walk(root, 0)


def _has_drawing(node):
    if node.tag in _RESOURCES:
        return False
    if node.tag == "use":
        return bool(node.get("href"))
    if node.tag == "text":
        return bool("".join(node.itertext()).strip())
    return node.tag in _SHAPES or any(_has_drawing(child) for child in node)


def _validated(source, *, scope):
    root = _parse(source)
    prefix = "art" + sha256(source.encode()).hexdigest()[:16] + "-" if scope else "ref"
    rules = _classes(root)
    targets = {}
    for node in root.iter():
        if node.tag not in _TAGS:
            raise ValueError("仅支持静态 SVG 图元，请移除脚本、图像、动画和外部元素")
        if (key := node.get("id")) is not None:
            if not re.fullmatch(_NAME, key) or key in targets:
                raise ValueError("SVG 的 ID 必须有效且不重复")
            targets[key] = node
    ids = {name: f"{prefix}{i}" for i, name in enumerate(targets)}
    links = {}
    budget = _LIMIT
    for node in root.iter():
        links[node] = []
        _attributes(node, rules, ids, links[node])
        budget -= len(node.get("style", ""))
        if budget < 0:
            raise ValueError("SVG 展开样式过大")
    _check_links(root, targets, links)
    if not _has_drawing(root):
        raise ValueError("SVG 需要至少一个可绘制图元")
    return root


def _viewbox(root, width, height):
    if (box := root.get("viewBox")) is not None:
        parts = re.split(r"(?:\s*,\s*|\s+)", box)
        if len(parts) == 4 and all(re.fullmatch(_NUMBER, part) for part in parts):
            x, y, w, h = map(float, parts)
            if all(map(math.isfinite, (x, y, w, h))) and w > 0 and h > 0:
                return box
        raise ValueError("SVG viewBox 需要四个有限数值，宽高须为正")
    dims = [re.fullmatch(f"({_NUMBER})(?:px)?", root.get(k, "")) for k in ("width", "height")]
    if all(m and math.isfinite(float(m[1])) and float(m[1]) > 0 for m in dims):
        return f"0 0 {dims[0][1]} {dims[1][1]}"
    return f"0 0 {width} {height}"


def clean_svg(source: str, *, width: int, height: int) -> str:
    """Check and fit a complete SVG or a fragment to its reserved figure."""
    if not all(type(v) is int and v > 0 for v in (width, height)):
        raise ValueError("SVG 画框宽高必须是正整数")
    root = _validated(source, scope=True)
    root.set("xmlns", _SVG)
    root.set("viewBox", _viewbox(root, width, height))
    root.set("width", "100%")
    root.set("height", "100%")
    root.set("preserveAspectRatio", "xMidYMid meet")
    style = _declarations(root.get("style", ""))
    style.pop("width", None)
    style.pop("height", None)
    style["display"] = "block"
    root.set("style", ";".join(f"{k}:{v}" for k, v in style.items()))
    out = ET.tostring(root, encoding="unicode")
    if len(out.encode()) > _LIMIT:
        raise ValueError("展开后的 SVG 超过 256 KiB，请简化素材")
    return out


_GEOMETRY = _names("""
    x y x1 y1 x2 y2 cx cy r rx ry dx dy d points rotate transform width height
    href textLength startOffset
""")


def art_signature(svg: str) -> str:
    """Conservative geometry fingerprint. Pixel and layout comparisons remain independent."""
    root = _validated(svg, scope=False)
    targets = {}
    nodes = []

    def shape(node):
        if node.tag in _NON_GEOMETRY:
            return None
        attrs = {**node.attrib, **_declarations(node.get("style", ""))}
        children = [result for child in node if (result := shape(child))]
        if node.tag == "defs" and not children:
            return None
        if "id" in attrs:
            targets["#" + attrs["id"]] = str(len(nodes))
        keys = _GEOMETRY.intersection(attrs) if node is not root else ()
        geometry = {k: re.sub(r"[\s,]+", " ", attrs[k]) for k in sorted(keys)}
        nodes.append(geometry)
        return node.tag, geometry, children

    tree = shape(root)
    for geometry in nodes:
        if "href" in geometry:
            geometry["href"] = targets.get(geometry["href"], "")
    return sha256(repr(tree).encode()).hexdigest()
