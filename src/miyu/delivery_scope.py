"""Explicit content obligations for a delivered subset of the internal candidates.

Evidence is a list of term indices per rule. It documents text presence, never
the factual accuracy of a claim, the meaning of a picture or visual legibility.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Literal

from lxml import html
from pydantic import BaseModel, ConfigDict, Field, model_validator


def _normal(text: str, case_sensitive: bool = False) -> str:
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    return text if case_sensitive else text.casefold()


class ContentRule(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, revalidate_instances="always"
    )

    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,47}$")
    scope: Literal["each", "set"]
    stage: Literal["copy", "visible"] = "visible"
    terms: list[Annotated[str, Field(min_length=1, max_length=180)]] = Field(
        min_length=1, max_length=64
    )
    minimum: int = Field(default_factory=lambda data: len(data.get("terms", [])), ge=1)
    same_block: bool = False
    case_sensitive: bool = False

    @model_validator(mode="after")
    def validate_rule(self):
        if self.minimum > len(self.terms):
            raise ValueError("minimum exceeds term count")
        if self.scope == "set" and self.same_block:
            raise ValueError("same_block requires each scope")
        terms = {_normal(t, self.case_sensitive) for t in self.terms}
        if "" in terms or len(terms) != len(self.terms):
            raise ValueError("rule terms must be distinct after normalization")
        return self


class DeliveryScope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")

    ideas: int = Field(ge=1, le=3)
    rules: list[ContentRule] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({r.id for r in self.rules}) != len(self.rules):
            raise ValueError("duplicate rule id")
        return self


# Count concepts only. Sizes, publications, pages and versions are separate units.
_VALUES = {"one": 1, "一": 1, "two": 2, "二": 2, "两": 2, "兩": 2, "three": 3, "三": 3}
_COUNT = (
    r"(?:[0-9]+|[零〇一二两兩三四五六七八九十百千]+|"
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
)
_DISTINCT = r"(?:(?:完全|相互|彼此)?(?:独立|獨立|不同|相異|相异|互不相同)(?:的)?\s*)"
_UNIT = r"(?:组|組|种|種|个|個|套|款|份|条|條|版|张|張)"
_REQUEST = re.compile(
    rf"(?<![a-z0-9_零〇一二两兩三四五六七八九十百千])(?<!\d\.)(?P<count>{_COUNT})"
    rf"(?:\s*{_UNIT}?\s*"
    rf"(?:{_DISTINCT}(?:方向|方案)|{_DISTINCT}?(?:[创創]意(?!海报|海報|图片|圖片|素材|文案|广告|廣告)|"
    r"(?:設計|设计|视觉|視覺)(?:方案|方向|概念)))"
    r"|\s+(?:completely\s+)?"
    r"(?:(?:distinct|different|independent|separate|alternative|unique|original)\s+)?"
    r"(?:(?:creative|design|visual)\s+)?(?:ideas?|concepts?|directions?)\b)"
)
_UNCERTAIN = re.compile(
    rf"(?:{_COUNT}\s*{_UNIT}?\s*(?:[-–—~至到或、/]|to|or|and)|"
    r"第|同|无需|不必|不做|不需|不需要|不要|并非|不是|至少|至多|最多|大约|约|"
    r"\b(?:not|no|avoid|about|roughly|up to|at least|at most|between|one of))\s*$"
)


_DISTRIBUTED = re.compile(
    r"(?:每|各|分别|分別|\b(?:each|per|every|apiece)\b)[^。！？.!?;；]{0,64}$"
)
_TOTAL = re.compile(r"(?:共|合计|合計|总计|總計|总共|總共|\btotal(?: of)?)\s*$")
_PER_TAIL = re.compile(r"^\s*(?:(?:for\s+)?(?:each|per|every|apiece)\b|/\s*[a-z])")


def _local_quantity(before, after):
    # A count per subject cannot certify an aggregate, even if the multiplier
    # is mentioned. Keep an explicitly stated overall total authoritative.
    if _TOTAL.search(before) or re.match(r"^\s+in total\b", after):
        return False
    return bool(_DISTRIBUTED.search(before) or _PER_TAIL.search(after))


def resolve_scope(scope: DeliveryScope | dict | None, brief: str) -> DeliveryScope | None:
    """Resolve unambiguous independent counts without silently overriding caller input."""
    resolved = DeliveryScope.model_validate(scope) if scope is not None else None
    text = _normal(brief)
    counts = set()
    for match in _REQUEST.finditer(text):
        before = text[max(0, match.start() - 72) : match.start()]
        if _UNCERTAIN.search(before) or _local_quantity(
            before, text[match.end() : match.end() + 30]
        ):
            continue
        token = match["count"]
        if token in ("一两", "一兩", "一二", "二三", "两三", "兩三", "三四"):
            continue
        value = _VALUES.get(token, 0)
        if token.isascii() and token.isdigit():
            value = int(token.lstrip("0")[:2] or "0")
        if value not in (1, 2, 3):
            raise ValueError("independent creative count must be 1 to 3")
        counts.add(value)
    if resolved is not None:
        counts.add(resolved.ideas)
    if len(counts) > 1:
        raise ValueError("conflicting independent creative counts")
    return resolved or (DeliveryScope(ideas=counts.pop()) if counts else None)


def copy_blocks(concept: dict | BaseModel) -> list[str]:
    """Only fields the compositor prints, excluding the model's private art idea."""
    if isinstance(concept, BaseModel):
        concept = concept.model_dump()
    return [concept[k] for k in ("eyebrow", "title", "lead", "note") if concept.get(k)]


_EXCLUDED = {
    "defs",
    "clippath",
    "mask",
    "symbol",
    "pattern",
    "marker",
    "title",
    "desc",
    "style",
    "script",
    "template",
    "metadata",
}


def _style(tag):
    css = dict(tag.attrib)
    for declaration in tag.get("style", "").lower().split(";"):
        key, sep, value = declaration.partition(":")
        if sep:
            css[key.strip()] = value.strip().removesuffix("!important").strip()
    return css


def _hidden(tag) -> bool:
    if not isinstance(tag.tag, str) or tag.tag.lower() in _EXCLUDED:
        return True
    if "hidden" in tag.attrib or tag.get("aria-hidden", "").lower() == "true":
        return True
    css = _style(tag)
    if css.get("display") == "none" or css.get("visibility") in {"hidden", "collapse"}:
        return True
    if css.get("content-visibility") == "hidden":
        return True
    # Geometry of the text carrier cannot prove which words survive a mask.
    if any(css.get(key, "none").lower() != "none" for key in ("clip-path", "mask", "mask-image")):
        return True
    return _zero(css.get("opacity", ""))


def _zero(value: str) -> bool:
    return bool(re.fullmatch(r"[-+]?(?:0+(?:\.0*)?|\.0+)(?:%|px|em|pt)?", value.strip()))


def _transparent(value):
    value = value.strip().lower()
    alpha = re.fullmatch(r"(?:rgba?|hsla?)\(.+[,/]\s*([^,/]+)\)", value)
    return (
        value in {"none", "transparent"}
        or bool(re.fullmatch(r"#[0-9a-f]{3}0|#[0-9a-f]{6}00", value))
        or (alpha is not None and ("/" in value or value.count(",") == 3) and _zero(alpha[1]))
    )


def _painted(node) -> bool:
    # A child's explicit fill can override an unpainted SVG root.
    css = {}
    for parent in reversed(list(node.iterancestors())):
        css.update(_style(parent))
    css.update(_style(node))
    if _zero(css.get("font-size", "")):
        return False
    if node.tag in {"div", "span"}:
        return not _transparent(css.get("color", "black"))
    return (
        not _transparent(css.get("fill", "black")) and not _zero(css.get("fill-opacity", "1"))
    ) or (
        not _transparent(css.get("stroke", "none"))
        and not _zero(css.get("stroke-opacity", "1"))
        and not _zero(css.get("stroke-width", "1"))
    )


def _inline(node):
    painted = _painted(node)
    if node.text and painted:
        yield node.text
    for child in node:
        if not _hidden(child):
            yield from _inline(child)
        if child.tail and painted:
            yield child.tail


def visible_blocks(source: str) -> list[str]:
    """Extract separate text carriers from Miyu's compiled HTML and static SVG."""
    if not source.strip():
        return []
    doc = html.fromstring(source)
    blocks = []
    for node in doc.xpath("//main/div | //main/figure//*[local-name()='text']"):
        if _hidden(node) or any(_hidden(p) for p in node.iterancestors()):
            continue
        text = " ".join("".join(_inline(node)).split())
        if text:
            blocks.append(text)
    return blocks


_LATIN = r"[a-zA-Z0-9_\u00c0-\u024f]"


def _pattern(term: str) -> re.Pattern:
    # A Latin token may adjoin a Han character, but must not match part of 'artist'.
    left = rf"(?<!{_LATIN})" if re.match(_LATIN, term[0]) else ""
    right = rf"(?!{_LATIN})" if re.match(_LATIN, term[-1]) else ""
    return re.compile(left + re.escape(term) + right)


def evidence(
    scope: DeliveryScope | None, copy: list[str], visible: list[str] | None
) -> dict[str, list[int]]:
    """Keep the strongest single block for bindings. Never join across carriers."""
    result = {}
    if scope is None:
        return result
    for rule in scope.rules:
        blocks = copy if rule.stage == "copy" else visible
        if blocks is None:
            continue
        patterns = [_pattern(_normal(t, rule.case_sensitive)) for t in rule.terms]
        found = set()
        for block in blocks:
            text = _normal(block, rule.case_sensitive)
            hits = {i for i, p in enumerate(patterns) if p.search(text)}
            if not rule.same_block:
                found.update(hits)
            elif len(hits) > len(found):
                found = hits
        result[rule.id] = sorted(found)
    return result
