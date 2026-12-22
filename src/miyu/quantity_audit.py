"""Heuristics for quantitative claims in visible slide copy, not source verification."""

import re
import unicodedata
from decimal import Decimal
from pathlib import Path

from pptx import Presentation
from pptx.oxml.ns import qn

_NUM = r"\d{1,12}(?:\.\d{1,8})?"
_DOWN = "下降|下滑|减少|降低|下跌|缩短|降幅|跌幅|减幅"
_MOVE = _DOWN + "|上升|增长|提高|增加|上涨|提升|增幅|涨幅|变化"
_PAIR = re.compile(
    rf"(?<![\d.-])(?P<a>{_NUM})(?P<u>%|[A-Za-z\u4e00-\u9fff]{{1,5}}?)??"
    rf"(?:→|->|(?:{_MOVE})?[到至])(?P<b>{_NUM})(?P<pct>%?)(?![\d.])"
)
_CHANGE = re.compile(
    rf"(?P<verb>{_MOVE})(?:了|为|约|约为|达)?(?P<value>[+-]?{_NUM})(?P<kind>个百分点|%)"
)
_AMOUNT = re.compile(rf"(?<![\d.])([+-]?{_NUM})(%?)(?![\d.])")
_BASE = re.compile(r"同比|环比|相比|相较|[较比]上|基期为|基数为")
_FORECAST = re.compile(r"预测|预计|预期|目标|假设|估算|模拟")
_OBSERVED = re.compile(r"实测|实际|已实现|已完成|已达到|已达成")


def _check_pair(m, claim):
    a, b, value = map(Decimal, (m["a"], m["b"], claim["value"]))
    if re.fullmatch(_DOWN, claim["verb"]):
        value = -abs(value)
    points = claim["kind"] == "个百分点"
    rates = m["u"] == "%" and m["pct"] == "%"
    delta = b - a
    # A shown integer can represent a rounded value. Preserve displayed precision.
    tolerance = Decimal("0.5").scaleb(value.as_tuple().exponent)
    if points:
        if not rates or abs(value - delta) > tolerance:
            yield "percentage_points", "请核对百分点。只有两个百分率直接相减才能得到百分点差。"
        return
    if a == 0:
        yield "zero_base", "起点为零，不能直接计算相对变化率。"
        return
    expected = 100 * delta / a
    if abs(value - expected) <= tolerance:
        return
    if rates and abs(value - delta) <= tolerance:
        yield "percentage_points", "所标变化量接近两百分率之差，请区分百分比和百分点。"
    elif b and abs(abs(value) - abs(100 * delta / b)) <= tolerance:
        yield (
            "inverse_ratio",
            "变化幅度接近以终值为分母的结果，请复核比率方向。倒数的相对变化通常不等幅。",
        )
    elif value * expected < 0:
        yield "direction", "文字中的增减方向与同句起止值相反，请核对方向及单位。"
    else:
        yield "relative_change", "所标百分比与按起点计算的相对变化不一致，请核对基准、单位与取整。"


def _review(sentence):
    reciprocal = re.search("倒数|逆向比率|反向比率", sentence)
    if reciprocal:
        # Do not infer a reciprocal relationship from metric names.
        changes = [Decimal(c["value"]) for c in _CHANGE.finditer(sentence) if c["kind"] == "%"]
        if len(changes) == 2:
            x, y = map(abs, changes)
            rounding = Decimal(1).scaleb(max(x.as_tuple().exponent, y.as_tuple().exponent))
            if x == y and x - 100 * x / (100 + x) > rounding:
                yield "inverse_ratio", "互为倒数的两项读数标了相同变化幅度，请复核各自的分母。"
    for pair in _PAIR.finditer(sentence):
        if pair["u"] in ("年", "月", "日", "季度"):
            continue
        # Never link arithmetic across separate text boxes or unrelated numbers.
        tail = sentence[pair.end() : pair.end() + 48]
        claim = _CHANGE.match(tail.lstrip(",:，()即相对累计"))
        if not claim and pair["u"] and tail.startswith(pair["u"]):
            claim = _CHANGE.match(tail[len(pair["u"]) :].lstrip(",:，()即相对累计"))
        if claim:
            yield from _check_pair(pair, claim)
    for p in _AMOUNT.finditer(sentence):
        left = sentence[max(0, p.start() - 24) : p.start()]
        right = sentence[p.end() : p.end() + 12]
        local = left + p[0] + right
        if (
            p[2]
            and abs(Decimal(p[1])) >= 50
            and not reciprocal
            and not _BASE.search(local)
            and not _PAIR.search(local)
            and not left.endswith(("到", "至"))
            and (re.search(rf"{_MOVE}|幅度|变动", left) or re.search("幅度|降幅|增幅", right))
        ):
            yield "missing_base", "大幅变化未见明确比较基准，请复核起止值、分母和比率方向。"
        clause = re.split(r"[,|]", left)[-1]
        if _FORECAST.search(clause) and _OBSERVED.search(clause):
            yield "forecast_context", "同一读数附近同时出现预期和实测表述，请核对是否已发生。"


def screen_claims(path: Path) -> list[dict]:
    """Return one review hint per page and code. Ignore hidden notes and chart internals."""
    results = []
    for page, slide in enumerate(Presentation(str(path)).slides, 1):
        blocks = []
        for shape in slide._element.iter(qn("p:sp"), qn("a:tc")):
            text = "".join(t.text or "" for t in shape.iter(qn("a:t")))
            if text.strip():
                blocks.append(text)
        text = unicodedata.normalize("NFKC", "|".join(blocks)).replace("−", "-")
        text = re.sub(r"\s+", "", text)
        reasons = {}
        for sentence in re.split(r"[。;!?]", text):
            reasons.update(_review(sentence))
        results.extend(
            {"page": page, "code": code, "reason": reason} for code, reason in reasons.items()
        )
    return results
