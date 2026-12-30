"""Conservative line breaking in points. PowerPoint and Impress use their own metrics."""

from __future__ import annotations

import re
from functools import lru_cache
from unicodedata import east_asian_width


class LayoutError(ValueError):
    """Fail closed if the slide cannot be typeset at the minimum readable size."""


_END = set("，。！？、：；）》」』】〕…,.!?;:%)]”’")
_OPEN = set("（《「『【〔(“‘[")
_TOKEN = re.compile(
    r"\d+(?:[.,]\d+)*(?: ?(?:万人|千米|公里|个月|小时|分钟|亿元|美元|年|元|米|%))?|[a-zA-Z0-9]+(?:[./_'\-][a-zA-Z0-9]+)*|.",
    re.DOTALL,
)


@lru_cache(maxsize=2048)
def _advance(c: str) -> float:
    if east_asian_width(c) in "FW":
        return 1.02
    if c in " ilI1.,;:'!|":
        return 0.35 if c != "1" else 0.58
    if c in "mwMW@%&":
        return 0.93
    if c.isascii():
        return 0.72 if c.isupper() else 0.58
    return 1.0


def _width(s: str) -> float:
    return sum(_advance(c) for c in s)


def _wrap(text: str, capacity: float) -> list[str]:
    result = []
    for paragraph in text.split("\n"):
        line = ""
        tokens = _TOKEN.findall(paragraph.strip())
        for token in tokens:
            # Split long identifiers instead of losing their suffix.
            parts = [token] if _width(token) <= capacity else list(token)
            for part in parts:
                if line and _width(line + part) > capacity:
                    if part in _END and _width(line + part) < capacity + 0.72:
                        line += part
                        continue
                    carry = ""
                    if len(line) > 1 and (line[-1] in _OPEN or part in _END):
                        line, carry = line[:-1], line[-1]
                    result.append(line.rstrip())
                    line = carry
                line = (line + part).lstrip()
        result.append(line)
    return result


def fit(
    text: str, width: float, height: float, maximum: int, minimum: int, *, leading: float, name: str
) -> tuple[int, list[str]]:
    """Respect explicit breaks. Prefer balanced headline lines over a one-glyph final line."""
    fallback = None
    for size in range(maximum, minimum - 1, -1):
        capacity = 0.91 * width / size
        if len(text) > 3 * capacity * height / size + 4:
            continue
        lines = _wrap(text, capacity)
        if not all(_width(line) * size <= width * 0.975 for line in lines):
            continue
        if len(lines) * leading * size > height:
            continue
        if maximum >= 26 and "\n" not in text and 1 < len(lines) <= 3:
            # Prefer an existing phrase boundary or word gap in a two-line title.
            for ratio in (0.78, 0.84, 0.90, 0.96):
                candidate = _wrap(text, capacity * ratio)
                if len(candidate) == len(lines):
                    lines = candidate
                    break
            if len(lines) == 2:
                offsets = [m.end() for m in re.finditer(r"[，？！。、：, ]", text)]
                for j in sorted(offsets, key=lambda k: abs(_width(text[:k]) - _width(text[k:]))):
                    left, right = text[:j].strip(), text[j:].strip()
                    span = max(_width(left), _width(right))
                    if (
                        min(_width(left), _width(right)) >= capacity * 0.45
                        and span <= capacity * 1.13
                    ):
                        candidate_size = min(size, int(0.91 * width / span))
                        if candidate_size >= minimum:
                            return candidate_size, [left, right]
        if fallback is None:
            fallback = size, lines
        if size < 0.77 * maximum and fallback[0] > size + int(maximum * 0.23):
            return fallback
        if maximum >= 23 and "\n" in text and len(lines) > text.count("\n") + 1:
            continue
        if (
            len(lines) > 1
            and len(lines[-1].strip(" ，。！？、：；）》」』】〕…,.!?;:%)]”’")) <= 1
            and len(text) > 3
        ):
            continue
        return size, lines
    if fallback:
        return fallback
    raise LayoutError(f"{name} 在 {minimum} pt 仍装不下，请缩短文字或拆成多页")
