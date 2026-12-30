"""照稿排版. Turn a small Markdown subset into source-linked slides without a model."""

from __future__ import annotations

import re

from .models import Deck, Item, Slide, Source

_HEADING = re.compile(r"(##?) +(.+)")
_POINT = re.compile(r"(-|[0-9]+\.) +(.+)")
# Retain numeric ratios, times, URLs and drive paths as literal text.
_DIVIDER = re.compile(r"：|(?<![0-9]):(?![/\\])|:(?![0-9/\\])")
_UNSUPPORTED = re.compile(
    r"^(?:[>*+|~]|-{3,}|_{3,}|={3,}|[0-9]+\) |[-+*] \[[ xX]\])"
    r"|\x60|\*\*|__|~~|\*[^*]+\*|(?<!\w)_[^_]+_(?!\w)"
    r"|\[[^\[\]]*\][(\[:]|<[/!a-zA-Z][^<>]*>|\| *:?-{3,}"
)
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f\ufffe\uffff\ud800-\udfff]")


def _sections(lines: list[str]) -> list[list[tuple[int, str]]]:
    blocks: list[list[tuple[int, str]]] = []
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if len(raw) > 8000 or _CONTROL.search(raw):
            raise ValueError(f"第 {number} 行过长或含控制字符，请检查讲稿")
        if not line:
            continue
        if raw.startswith(" ") or _UNSUPPORTED.search(line):
            raise ValueError(f"第 {number} 行含缩进、特殊字符或不支持的 Markdown，请改成纯文字")
        if line.startswith("#"):
            match = _HEADING.fullmatch(line)
            if not match or (match[1] == "#" and blocks):
                raise ValueError(f"第 {number} 行标题格式错误，首行可用 # 标题，后续请用 ## 章节题")
            if blocks and not blocks[0][0][1].startswith("#"):
                raise ValueError(f"第 {number} 行前已有纯文本，请在首行加上 # 和空格")
            blocks.append([])
        elif not blocks:
            if _POINT.fullmatch(line):
                raise ValueError(f"第 {number} 行的列表前需要一个标题")
            blocks.append([])
        blocks[-1].append((number, line))
    if not 1 <= len(blocks) <= 64:
        raise ValueError("讲稿需要 1 至 64 节非空内容")
    return blocks


def _slide(block: list[tuple[int, str]], index: int, last: bool) -> Slide:
    start, heading = block[0]
    cover = heading.startswith("# ")
    title = heading.split(" ", 1)[1].strip() if heading.startswith("#") else heading
    if len(title) > 96:
        raise ValueError(f"第 {start} 行标题超过 96 字，请将正文另起一行")

    body, points = [], []
    ordered = False
    for number, line in block[1:]:
        point = _POINT.fullmatch(line)
        if not point:
            if points or re.fullmatch(r"-|[0-9]+\.", line):
                raise ValueError(f"第 {number} 行请写完整列表项，正文须放在列表前")
            body.append(line)
            continue
        if cover:
            raise ValueError(f"第 {number} 行列表不能放在封面，请在前面加 ## 章节题")
        if len(points) == 4:
            raise ValueError(f"第 {number} 行超过每页 4 项，请另起 ## 章节题")
        if points and ordered != (point[1] != "-"):
            raise ValueError(f"第 {number} 行混用了有序和无序列表")
        ordered = point[1] != "-"
        if ordered and point[1] != f"{len(points) + 1}.":
            raise ValueError(f"第 {number} 行步骤应从 1. 开始连续编号")
        points.append((number, point[2]))

    layout = "cover" if cover else "closing" if last and index > 1 else "focus"
    items = []
    if len(points) == 1:
        body.append(points[0][1])
    elif points:
        layout = "steps" if ordered else "compare" if len(points) == 2 else "list"
        for number, text in points:
            pair = _DIVIDER.split(text, maxsplit=1)
            if not all(part.strip() for part in pair) or len(pair[0]) > 60 or len(pair[-1]) > 180:
                raise ValueError(f"第 {number} 行请写不超过 60 字的标签和 180 字的说明")
            items.append(Item(label=pair[0], text=pair[1] if len(pair) == 2 else ""))
    text = "\n".join(body)
    if len(text) > 360:
        raise ValueError(f"第 {start} 行起的正文超过 360 字，请拆成多页")
    return Slide(
        id=f"p{index}", layout=layout, title=title, body=text, items=items, refs=[f"s{index}"]
    )


def compose(markdown: str, *, theme: str = "miyu", label: str = "讲稿") -> Deck:
    """Compose literal text. No file reads, network, inference or invented headings."""
    if not isinstance(markdown, str) or len(markdown) > 128_000:
        raise ValueError("请传入最多 128000 字的讲稿文本")
    if (
        not isinstance(label, str)
        or not label.strip()
        or len(label) > 150
        or not label.isprintable()
    ):
        raise ValueError("讲稿来源名称需要 1 至 150 个可打印字符")
    lines = markdown.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks = _sections(lines)
    slides, sources = [], []
    for index, block in enumerate(blocks, 1):
        start, end = block[0][0], block[-1][0]
        span = str(start) if start == end else f"{start}–{end}"
        raw = "\n".join(lines[start - 1 : end])
        if len(raw) > 8000:
            raise ValueError(f"第 {start} 行起的原文超过 8000 字，请拆成多页")
        slides.append(_slide(block, index, index == len(blocks)))
        sources.append(Source(id=f"s{index}", label=f"{label} · 第 {span} 行", text=raw))
    return Deck(title=slides[0].title, theme=theme, sources=sources, slides=slides)
