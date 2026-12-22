"""Reflow one verified illustration across canvases. A format is never a new concept."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from defusedxml.ElementTree import fromstring
from lxml import html
from PIL import Image

from .composition_svg import clean_svg
from .directions import _check_artwork, _check_delivery, _proof, sealed_sources
from .format_change import classify_format_change
from .precompose import Concept, _prepare, render_composition
from .quality_surface import _render, _size, _Trial
from .type_material import cast, font_styles


def _fit_bleed(frame, size, ratio):
    """Keep the viewBox inside its reserved rectangle, hiding paths beyond its edges."""
    x, y, w, h = frame
    width = min(w, max(1, round(h * ratio)))
    height = min(h, max(1, round(w / ratio)))

    def origin(start, span, content, canvas):
        # Close narrow seams at a single exposed edge. Retain centered placement
        # for large gutters or two opposing edges, so extra space stays balanced.
        gap = span - content
        if gap <= 0.046 * min(size) and span < canvas:
            if start == 0:
                return 0
            if start + span == canvas:
                return start + gap
        return start + gap // 2

    return [origin(x, w, width, size[0]), origin(y, h, height, size[1]), width, height]


def _reflow(original, size, ratio):
    """The approved role cast is the only candidate. Measure the actual picture ratio."""
    if list(size) == original["size"]:
        return original
    revision = original.get("layout_revision", 1)
    fields = {k: original[k] for k in Concept.model_fields}
    item = _prepare(Concept.model_validate(fields), revision)
    item["aspect"] = ratio
    payload = {"size": size, "revision": revision}
    if "type" in original:
        item = cast(item, original["type"])
        payload["fonts"] = font_styles([original["type"]])
    payload["concepts"] = [item]
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node + Playwright are required")
    script = Path(__file__).with_name("runtime") / "measure_composition.cjs"
    measured = subprocess.run(
        [node, str(script)],
        input=json.dumps(payload, allow_nan=False).encode(),
        capture_output=True,
        timeout=30,
        check=True,
    )
    (options,) = json.loads(measured.stdout)
    if not options:
        return None

    def rank(candidate):
        # Preserve a deliberate alignment before breaking it to get a larger title.
        align = original["align"]
        match = align == "auto" or f"text-align:{align};" in candidate["css"]["title"]
        return (
            match,
            candidate["value"]
            - 1.25 * candidate.get("word_splits", 0)
            + 0.35 * (candidate["direction"] == original["direction"]),
        )

    choice = max(options, key=rank)
    if choice.get("type") != original.get("type"):
        raise ValueError("adaptation changed the approved type")
    # Stable layer order also preserves the scope of any approved label corrections.
    choice["boxes"] = {k: choice["boxes"][k] for k in original["boxes"]}
    if original["bleed"]:
        choice["boxes"]["art"] = _fit_bleed(choice["boxes"]["art"], size, ratio)
    return {**fields, **choice, "required": original.get("required", []), "size": list(size)}


def _palette(report):
    """Copy only the proved paint edits, never the old size's box adjustments."""
    data = json.loads(Path(report).read_bytes())
    selected = next(c for c in data["candidates"] if c["name"] == data["selected"])
    paint = {}
    for key, patch in selected["moves"].items():
        colors = {k: v for k, v in patch.items() if k in {"color", "runColors", "labelHalo"}}
        if colors:
            paint[key] = colors
    return paint


def _preserve(source, size, paint):
    if paint:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proof"
            _render(source, size, folder, [_Trial("master", paint)])
            source = (folder / "0.html").read_text()
    # The source is recompiled locally. Do not recolor an approved mark at a new size.
    return source.replace("<main ", '<main data-lock="" ', 1)


def _check(source, plan, root, name, brief):
    size = plan["size"]
    proof = _proof(source, size, root / name)
    (audit,) = _check_artwork([proof], size)
    with Image.open(proof["preview"]) as png:
        if list(png.size) != size:
            audit["problems"].append(["wrong_dimensions"])
    return {
        **_check_delivery(plan, proof, audit, brief),
        "size": size,
        "file": f"{name}/index.png",
        "html": f"{name}/index.html",
        "sha256": sha256(Path(proof["preview"]).read_bytes()).hexdigest(),
    }


def _observation(row, output, artwork_sha256, viewbox):
    """Use the proof's measured boxes and actual copy, not the solver's draft."""
    page = html.fromstring((output / row["html"]).read_text())
    pictures = page.xpath("//main/figure/svg")
    if (
        len(pictures) != 1
        or pictures[0].get("viewbox") != viewbox
        or pictures[0].get("preserveaspectratio") != "xMidYMid meet"
    ):
        return None
    roles = {"title": "title", "subtitle": "lead", "meta": "eyebrow", "source": "note"}
    copy = {}
    for element in page.xpath("//main/div"):
        role = roles.get(element.get("data-role"))
        if not role or role in copy:
            return None
        copy[role] = element.text_content()
    return {
        "artwork_sha256": artwork_sha256,
        "size": row["size"],
        "boxes": row["preflight"]["boxes"],
        "text": copy,
        # The compiler fits the whole frozen SVG. Letterboxing is not cropping.
        "window": [0, 0, 1, 1],
    }


def adapt_artwork(
    folder: Path, slot: int, sizes: list[tuple[int, int]], output: Path, *, brief=""
) -> dict:
    """Proof one sealed master and each requested size in a new, local directory."""
    if type(slot) is not int or not 1 <= slot <= 3:
        raise ValueError("select one approved slot from 1 to 3")
    dimensions = [_size(size) for size in sizes]
    if not dimensions or len(set(dimensions)) != len(dimensions):
        raise ValueError("request one or more distinct sizes")
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)

    from .delivery import evaluate_formats, scope_for

    plans, sources = sealed_sources(folder)
    scope = scope_for(plans, brief)
    master, source = plans[slot - 1], sources[slot - 1]
    raw = (Path(folder) / f"art-{slot}.svg").read_text()
    if render_composition(master, raw) != source:
        raise ValueError("artwork changed after seal verification")
    # Freeze the original viewport once. A fragment lacking a viewBox must not
    # silently acquire each new frame's coordinate system.
    w, h = master["boxes"]["art"][2:]
    artwork = clean_svg(raw, width=w, height=h)
    box = fromstring(artwork).attrib["viewBox"]
    _, _, width, height = map(float, re.split(r"[\s,]+", box))
    ratio = width / height
    if not math.isfinite(ratio) or not ratio:
        raise ValueError("invalid artwork ratio")

    output.mkdir(parents=True, mode=0o700)
    original = _check(source, master, output, "source", brief)
    artwork_sha256 = sha256(raw.encode()).hexdigest()
    reference = _observation(original, output, artwork_sha256, box)
    paint = _palette(output / "source/report.json")
    rows = []
    for size in dimensions:
        plan = _reflow(master, size, ratio)
        if not plan:
            rows.append(
                {
                    "size": list(size),
                    "passed": False,
                    "quality": "needs_review",
                    "change": {"kind": "unknown", "evidence": {"reason": "no_feasible_layout"}},
                    "preflight": {"problems": [["no_feasible_layout"]], "warnings": []},
                }
            )
            continue
        if scope is not None:
            plan = {**plan, "delivery": master["delivery"]}
        adapted = _preserve(render_composition(plan, artwork), size, paint)
        row = _check(adapted, plan, output, f"{size[0]}x{size[1]}", brief)
        row["change"] = classify_format_change(
            reference, _observation(row, output, artwork_sha256, box)
        )
        rows.append(row)
    count = sum(r["passed"] for r in rows) if original["passed"] else 0
    result = {
        "schema": "miyu.adaptations/1",
        "slot": slot,
        "source_sha256": sha256(source.encode()).hexdigest(),
        "artwork_sha256": artwork_sha256,
        "viewBox": box,
        "source": original,
        "sizes": rows,
        "usable_count": count,
        "technical_pass": count == len(rows),
        "creative_count": int(count > 0),
    }
    if scope is not None:
        result["delivery"] = evaluate_formats(scope, original, rows)
    with (output / "adaptations.json").open("x") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
    return result
