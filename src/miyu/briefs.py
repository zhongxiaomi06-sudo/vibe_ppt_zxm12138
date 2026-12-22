"""Coordinate-free presentation intent. The host owns evidence, the engine owns placement."""

from __future__ import annotations

import os
import re
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from pptx import Presentation
from pydantic import Field, StrictBool, StrictFloat, ValidationError, field_validator

from .bridge import Page, create_deck
from .chart_guard import guard_signed_bars
from .composition import explain
from .critique import critique
from .design_audit import assess
from .models import Chart, Deck, Id, Model
from .preview import PreviewError, preview_native
from .quality_loop import _cost, _measure
from .quantity_audit import screen_claims
from .render import compile_deck
from .typography import LayoutError

BRIEF_HELP = (
    '交付可编辑 PPTX。传 {"title":"总题","pages":[{"title":"观点","body":"短说明"}]}。'
    "自动加封面，1–40 张内页。可选顶层 instruction 风格。各页除 title 外均可省略，"
    "支持 body、notes、source、url、items（2–4 个短语或 {label,text}）。"
    "图表页用 chart 引用宿主已提供的证据 ID，不能与 items 同用。不要填坐标或编造数值。"
)

_PDF_LOCK = Lock()  # PDFium is process-global and not thread safe.
_SIGNED = re.compile(r"[-−﹣－]\s*\d")


class _Evidence(Chart):
    values: list[StrictFloat] = Field(min_length=2, max_length=10)
    source: str = Field(min_length=1, max_length=180)
    url: str = Field(default="", max_length=1024)


class _Brief(Model):
    title: str = Field(min_length=1, max_length=96)
    pages: list[dict] = Field(min_length=1, max_length=40)
    instruction: str = Field(default="", max_length=2000)
    evidence: dict[Id, _Evidence] = Field(default_factory=dict, max_length=40)
    proof: StrictBool = False

    @field_validator("evidence", mode="before")
    @classmethod
    def exact_keys(cls, data):
        # Prevent silently binding a different dataset after key normalization.
        if isinstance(data, dict) and any(not isinstance(k, str) or k.strip() != k for k in data):
            raise ValueError("证据 ID 不应含首尾空白")
        return data


def _validation(error: ValidationError) -> str:
    first = error.errors(include_input=False, include_url=False)[0]
    field = ".".join(map(str, first["loc"]))
    return f"{field[:100]} · {first['msg']}"


def _page(raw: dict, evidence: dict[str, _Evidence]) -> Page:
    data = raw.copy()
    if "chart" in data:
        key = data["chart"]
        if not isinstance(key, str) or key not in evidence:
            raise ValueError("chart 须引用已提供的 evidence ID")
        if "source" in data or "url" in data:
            raise ValueError("图表出处须随 evidence 提供，页内不能替换")
        entry = evidence[key]
        data.update(
            chart=entry.model_dump(exclude={"source", "url"}),
            source=entry.source,
            url=entry.url,
        )
    if isinstance(data.get("items"), list):
        data["items"] = [{"label": v} if isinstance(v, str) else v for v in data["items"]]
    return Page.model_validate(data)


def _intent(spec: _Brief) -> Deck:
    pages = []
    for n, raw in enumerate(spec.pages, 2):
        try:
            pages.append(_page(raw, spec.evidence))
        except ValidationError as error:
            raise ValueError(f"第 {n} 页 {_validation(error)}") from None
        except ValueError as error:
            raise ValueError(f"第 {n} 页 {error}") from None
    deck = create_deck(spec.title, pages, spec.instruction)
    for slide in deck.slides:
        if slide.layout == "compare" and not all(item.text for item in slide.items):
            # A pair of bare labels has no opposing statements to set below them.
            slide.layout = "list"
    return deck


def _options(deck: Deck) -> dict[int, list[str]]:
    options = {}
    for i, (slide, report) in enumerate(zip(deck.slides, explain(deck), strict=True), 1):
        names = [c["name"] for c in report["candidates"]]
        # The older numeric spotlight extracts an unsigned substring. Keep the
        # entire signed claim together rather than enlarge a misleading magnitude.
        if "number" in names and _SIGNED.search(slide.title + " " + slide.body):
            names.remove("number")
        if not names:
            raise LayoutError(f"第 {i} 页没有能保留原意的排版，请拆页")
        slide.composition = names[0]
        options[i] = names
    return options


def _write(deck: Deck, file: Path):
    """Guard signed bars, then verify the serialized Office objects against their sources."""
    doc = compile_deck(deck)
    for slide in doc.slides:
        for shape in slide.shapes:
            if shape.has_chart:
                guard_signed_bars(shape.chart._element)
    doc.save(str(file))
    reopened = Presentation(str(file))
    sources = {s.id: s for s in deck.sources}
    if len(reopened.slides) != len(deck.slides):
        raise LayoutError("导出页数发生变化")
    for i, (slide, page) in enumerate(zip(reopened.slides, deck.slides, strict=True), 1):
        if page.layout != "chart":
            continue
        chart = sources[page.visual].chart
        native = [obj.chart for obj in slide.shapes if obj.has_chart]
        if (
            len(native) != 1
            or len(native[0].series) != 1
            or native[0].series[0].name != chart.name
            or list(native[0].series[0].values) != chart.values
            or [c.label for c in native[0].plots[0].categories] != chart.labels
        ):
            raise LayoutError(f"第 {i} 页导出图表不符")


def _review(deck: Deck, file: Path, proof: bool):
    _write(deck, file)
    if proof:
        pdf = preview_native(file, file.with_suffix(".pdf"), len(deck.slides))
        with _PDF_LOCK:
            result = critique(pdf, file)
        if "design" not in result or "bar_directions" not in result:
            raise PreviewError("渲染检查未完成")
        return result
    design = assess(file)
    hints = [f"第 {c['page']} 页 {c['reason']}" for c in screen_claims(file)]
    return {"design": design, "errors": [], "warnings": design["warnings"] + hints}


def _evaluate(report, deck):
    design = report["design"]
    pages = set(range(1, len(deck.slides) + 1))
    flags = _measure(design, pages)
    issues = (len(report["errors"]), *_cost(design, flags, pages), len(report["warnings"]))
    # Very short pages fall outside the density-based audit. Use repeated
    # constructions only as a tie-breaker after the measured defects.
    repeats = 0
    for _, run in groupby(enumerate(deck.slides, 1), key=lambda x: x[1].composition):
        indices = [i for i, _ in run]
        if len(indices) >= 3:
            repeats += len(indices) - 2
            for i in indices:
                flags.setdefault(i, set()).add("repeat")
    return (*issues, repeats), flags


def _best(deck: Deck, stage: Path, proof: bool):
    options = _options(deck)
    path = stage / "first.pptx"
    report = _review(deck, path, proof)
    cost, flags = _evaluate(report, deck)
    # Stagger alternatives within repeated runs, avoiding an all-page swap
    # from one repeated layout to another. Retry at most once, entirely locally.
    retry = {i for i, kinds in flags.items() if kinds != {"repeat"} or i % 2 == 0}
    for error in report["errors"]:
        if match := re.search(r"第 (\d+) 页", error):
            i = int(match[1])
            if i in options:
                retry.add(i)
    changes = {i: options[i][1] for i in retry if len(options[i]) > 1}
    if changes:
        alt = deck.model_copy(deep=True)
        for i, name in changes.items():
            alt.slides[i - 1].composition = name
        candidate = stage / "alternative.pptx"
        try:
            revision = _review(alt, candidate, proof)
        except (LayoutError, PreviewError):
            # The initial candidate was checked independently. Never publish
            # an unchecked alternative, even when the initial candidate fails.
            pass
        else:
            if _evaluate(revision, alt)[0] < cost:
                path, report = candidate, revision
    if report["errors"]:
        raise PreviewError("渲染检查未通过。" + "，".join(report["errors"][:3]))
    return path, report["warnings"]


def compile_brief(brief: dict, output: Path) -> dict:
    """Compile a trusted host brief locally. No model, URL fetch or overwrite."""
    output = Path(output)
    if output.suffix.lower() != ".pptx":
        raise ValueError("请指定 .pptx 文件名")
    if output.is_symlink() or output.exists():
        raise FileExistsError("不覆盖已有文件")
    try:
        spec = _Brief.model_validate(brief)
    except ValidationError as error:
        # No rejected values or complete schema in a model's context.
        raise ValueError(_validation(error)) from None
    deck = _intent(spec)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        winner, warnings = _best(deck, Path(temp), spec.proof)
        os.link(winner, output)
    return {"pptx": str(output), "pages": len(deck.slides), "warnings": warnings}
