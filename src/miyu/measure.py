"""Measured text and solvable column constraints. All lengths are in PowerPoint points."""

import re
import subprocess
from functools import lru_cache
from math import inf

import kiwisolver as kiwi
from PIL import ImageFont
from uniseg.linebreak import line_break_boundaries

from .typography import _TOKEN, LayoutError, _width


@lru_cache(maxsize=48)
def face(name, bold=False):
    # Resolve TTC face as well as file. Ignore silent family substitution by fontconfig.
    if not re.fullmatch(r"[\w .-]{1,80}", name) or name.startswith("-"):
        return None
    try:
        result = subprocess.run(
            [
                "fc-match",
                "-f",
                r"%{file}\n%{index}\n%{family}",
                name + (":weight=bold" if bold else ""),
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        path, index, names = result.stdout.splitlines()[:3]
        if name.casefold() in names.casefold().split(","):
            return ImageFont.truetype(path, 256, index=int(index))
    except (OSError, subprocess.SubprocessError, ValueError, UnicodeError):
        pass
    return None


@lru_cache(maxsize=16384)
def length(string, font, bold=False, latin="Arial"):
    total = 0
    for run in re.findall(r"[\x00-\x7f]+|[^\x00-\x7f]+", string):
        ft = face(latin if run.isascii() else font, bold)
        total += ft.getlength(run) / 256 if ft else _width(run)
    return total


@lru_cache(maxsize=1024)
def word_boundaries(text):
    if not re.search(r"[\u3400-\u9fff]", text):
        return set()
    import jieba

    # Use the bundled dictionary only. No uploaded text is added to it.
    jieba.setLogLevel(30)
    return {end for _, _, end in jieba.tokenize(text, HMM=False)}


@lru_cache(maxsize=4096)
def _units(text):
    blocked = set()
    for m in _TOKEN.finditer(text):
        if m.end() - m.start() > 1:
            blocked.update(range(m.start() + 1, m.end()))
    for m in re.finditer(r"\d[\d.,]*\s*(?:亿美?元|万人|万公里|米|个|页|份|年|公里|%|美元)", text):
        blocked.update(range(m.start() + 1, m.end()))
    start = 0
    groups = []
    for n in line_break_boundaries(text):
        if n not in blocked:
            groups.append(text[start:n])
            start = n
    return groups


def _lines(text, width, font, bold, latin):
    items = _units(text)
    if not items:
        return [""]

    # Greedy line count followed by a balanced two-line break for display type.
    def span(value):
        return length(value.strip(), font, bold, latin)

    current = ""
    lines = []
    for unit in items:
        if span(unit) > width:
            return None
        if current and span(current + unit) > width:
            lines.append(current.strip())
            current = ""
        current += unit
    lines.append(current.strip())
    if 2 < len(lines) <= 5 and len(items) < 100:
        # Preserve the feasible line count while moving breaks off Chinese words.
        boundaries = word_boundaries(text)
        offsets = [0]
        for item in items:
            offsets.append(offsets[-1] + len(item))
        target = span(text) / len(lines)
        states = {0: (0, [])}
        for row in range(len(lines)):
            nxt = {}
            for start, (cost, parts) in states.items():
                for end in offsets:
                    if end <= start:
                        continue
                    piece = text[start:end].strip()
                    width_used = span(piece)
                    if width_used > width:
                        break
                    if not piece or (row == len(lines) - 1 and end != len(text)):
                        continue
                    score = cost + (width_used - target) ** 2
                    if end != len(text):
                        if boundaries and end not in boundaries:
                            score += 24
                        if piece[-1] in "，、。？！":
                            score -= 5
                    if end not in nxt or score < nxt[end][0]:
                        nxt[end] = (score, [*parts, piece])
            states = nxt
        if len(text) in states:
            lines = states[len(text)][1]
    if len(lines) == 2 and len(items) < 100:
        best = inf
        boundaries = word_boundaries(text)
        for i in range(1, len(items)):
            a, b = "".join(items[:i]).strip(), "".join(items[i:]).strip()
            left, right = span(a), span(b)
            if max(left, right) > width or not a or not b:
                continue
            cost = abs(left - right) + 2 * (min(left, right) < 2.2)
            if boundaries and len(a) not in boundaries:
                cost += 8
            if a[-1] in "，、：？。！, ":
                cost -= 3.4
            if a[-1] in "的与和在了" or b[0] in "，。！？":
                cost += 1.6
            if cost < best:
                best = cost
                lines = [a, b]
    return lines


@lru_cache(maxsize=4096)
def fit_measured(text, width, height, maximum, minimum, leading, font, bold=False, latin="Arial"):
    fallback = None
    for size in range(int(maximum), int(minimum) - 1, -1):
        if size * leading > height:
            continue
        lines = []
        for part in text.splitlines():
            result = _lines(part, 0.944 * width / size, font, bold, latin)
            if result is None:
                break
            lines.extend(result)
        else:
            if lines and size * leading * len(lines) <= height + 0.001:
                if len(lines) > 2 and maximum >= 26 and size > maximum * 0.89:
                    # Try a slightly smaller headline before cutting two phrases into three.
                    fallback = fallback or (size, tuple(lines))
                    continue
                if not (len(lines) > 1 and len(lines[-1].strip("。？！")) <= 1):
                    return size, tuple(lines)
                fallback = fallback or (size, tuple(lines))
    if fallback:
        return fallback
    raise LayoutError(f"文字在 {minimum} pt 仍装不下，请缩短、拆段或切换构图")


def columns(total, demands, minimums, gap=32):
    """Find a feasible split while trying to preserve visual weight and a shared grid."""
    solver = kiwi.Solver()
    cols = [kiwi.Variable() for _ in demands]
    free = total - gap * (len(cols) - 1)
    try:
        solver.addConstraint(sum(cols) == free)
        for var, need, low in zip(cols, demands, minimums, strict=True):
            solver.addConstraint(var >= low)
            solver.addConstraint((var == free * need / sum(demands)) | kiwi.strength.strong)
            solver.addConstraint((var == free / len(cols)) | kiwi.strength.weak)
        solver.updateVariables()
    except kiwi.UnsatisfiableConstraint:
        raise LayoutError("列宽约束不可满足") from None
    return [round(x.value(), 3) for x in cols]
