"""Content intent -> measured, jointly selected directions -> art slots.

The model supplies words and picture ideas. Geometry is fixed before any picture
exists. There are no task IDs, theme names, or prompt modifications in this path.
"""

import html
import json
import math
import shutil
import subprocess
from itertools import combinations, product
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .quality_surface import _size


class Concept(BaseModel):
    """A direction, with no user-provided HTML, coordinates, or font URLs."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)
    idea: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=150)
    eyebrow: str = Field(default="", max_length=64)
    lead: str = Field(default="", max_length=230)
    note: str = Field(default="", max_length=96)
    focus: Literal["type", "art", "pair", "balanced"] = "balanced"
    face: Literal["sans", "serif", "mono", "heavy", "humanist"] = "sans"
    align: Literal["auto", "center", "left", "right"] = "auto"
    aspect: float = Field(default=1, ge=0.2, le=5)
    bleed: bool = False
    paper: str = Field(pattern=r"^#[\da-fA-F]{6}$")
    ink: str = Field(pattern=r"^#[\da-fA-F]{6}$")
    accent: str = Field(pattern=r"^#[\da-fA-F]{6}$")

    @field_validator("idea", "title", "eyebrow", "lead", "note")
    @classmethod
    def printable(cls, v):
        if not all(c.isprintable() or c in "\n\u00a0\u3000\u200d" for c in v):
            raise ValueError("invalid text")
        return v


FACES = {
    "sans": ("'Helvetica Neue',Arial,'PingFang SC',sans-serif", 700, "-.04em"),
    "serif": ("Georgia,'Times New Roman','Songti SC',serif", 700, "-.035em"),
    "mono": ("Menlo,Consolas,'PingFang SC',monospace", 700, "-.05em"),
    "heavy": ("'Arial Black','Helvetica Neue',Arial,'PingFang SC',sans-serif", 900, "-.05em"),
    "humanist": ("'Trebuchet MS',Optima,'PingFang SC',sans-serif", 700, "-.03em"),
}


def _luma(c):
    def linear(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.05 + sum(
        linear(int(c[k : k + 2], 16) / 255) * m
        for k, m in zip((1, 3, 5), (0.2126, 0.7152, 0.0722), strict=True)
    )


def _prepare(c, revision):
    palette = c.model_dump()
    bg = _luma(c.paper)

    def contrast(x):
        l = _luma(x)
        return max(l / bg, bg / l)

    ink = c.ink if contrast(c.ink) >= 4.5 else max(("#FFFFFF", "#000000"), key=contrast)
    palette["requested_ink"] = c.ink
    palette["ink"] = ink
    palette["correction"] = ink != c.ink
    font, weight, tracking = FACES[c.face]
    if revision == 2:
        tracking = "-.018em" if c.face != "mono" else "0"
    sans = FACES["sans"][0]
    cjk = any("\u2e80" <= s <= "\u9fff" for s in c.title)
    style = "white-space:pre-wrap;text-wrap:balance;word-break:normal;line-break:strict;overflow-wrap:normal;"
    styles = {}
    for role, f, w, space, line in [
        ("title", font, weight, ".012em" if cjk else tracking, 1.18 if cjk else 1.08),
        ("eyebrow", sans, 700, ".095em", 1.28),
        ("lead", sans, 500, "-.005em", 1.32),
        ("note", sans, 500, ".018em", 1.3),
    ]:
        color = c.accent if role == "eyebrow" and contrast(c.accent) >= 4.5 else ink
        styles[role] = (
            style
            + f"font-family:{f};font-weight:{w};letter-spacing:{space};line-height:{line};color:{color};"
        )
    return {**palette, "styles": styles}


def _distance(a, b, size):
    def diff(role):
        x, y, w, h = a["boxes"][role]
        u, v, s, t = b["boxes"][role]
        return math.hypot(
            (x + w / 2 - u - s / 2) / size[0], (y + h / 2 - v - t / 2) / size[1]
        ) + 0.15 * abs(math.log(w * h / (s * t)))

    return 0.52 * diff("art") + 0.48 * diff("title")


def plan_compositions(
    concepts,
    *,
    size,
    brief="",
    required=(),
    typography="auto",
    layout_revision=3,
    material="flat",
    scope=None,
):
    """Preflight the joint assignment, before handing the illustrator any drawing space."""
    from .composition_gate import check_concepts, required_copy

    if isinstance(required, str) or not all(isinstance(t, str) and t.strip() for t in required):
        raise ValueError("required must be a list of nonempty strings")
    from .delivery import plan_scope

    concepts = [Concept.model_validate(c).model_dump() for c in concepts]
    if len(concepts) != 3:
        raise ValueError("three concepts required")
    check_concepts(concepts)
    bound = plan_scope(concepts, scope, brief)
    terms = list(dict.fromkeys([*required_copy(brief), *required]))
    from .type_material import system_brief

    if typography not in ("auto", "cohesive", "explore"):
        raise ValueError("Unknown typography policy")
    cohesive = typography == "cohesive" or (typography == "auto" and system_brief(brief))
    plans = _solve(
        concepts,
        size=size,
        terms=terms,
        cohesive=cohesive,
        revision=layout_revision,
        material=material,
    )
    for plan in plans:
        if bound is not None:
            plan["delivery"] = bound
    return plans


def _intent_details(c, p, size):
    """Check measured geometry and face coverage. Keep text out of the summary."""
    t = p["type"]
    x, y, w, h = p["boxes"]["art"]
    bleed = x == 0 or y == 0 or x + w == size[0] or y + h == size[1]
    align = p["css"]["title"].rsplit("text-align:", 1)[1].split(";")[0]
    fallback = []
    if c["align"] not in ("auto", align):
        fallback.append("alignment")
    if c["bleed"] != bleed:
        fallback.append("frame_edge")
    if not t["face_match"]:
        fallback.append("face_substitution")
    if t["missing"]:
        fallback.append("uncovered_title")
    if c["face"] == "mono" and t["han"]:
        fallback.append("mono_nonlatin")
    return {"align": align, "bleed": bleed, "latin": t["latin"], "fallback": fallback}


def _select_intent(inputs, sets, size, cohesive):
    """Rank within the feasible set, preserving requests before applying style bonuses."""
    from .type_material import MATERIALS

    for c, group in zip(inputs, sets, strict=True):
        for p in group:
            p["intent"] = _intent_details(c, p, size)
    # At most 42 retained candidates per slot. Cache pair distances once and
    # track a single winner instead of allocating a list of all joint layouts.
    distances = {}
    for left, right in combinations(sets, 2):
        for a, b in product(left, right):
            if a["direction"] != b["direction"]:
                distances[id(a), id(b)] = _distance(a, b, size)
    count = all_feasible = 0
    feasible = [0, 0, 0]
    best = winner = None
    for items in product(*sets):
        gaps = [distances.get((id(a), id(b)), 0) for a, b in combinations(items, 2)]
        if min(gaps) < 0.19:
            continue
        count += 1
        misses = [len(p["intent"]["fallback"]) for p in items]
        all_feasible += not any(misses)
        for i, n in enumerate(misses):
            feasible[i] += not n
        score = sum(p["value"] - 1.25 * p["word_splits"] for p in items)
        score += min(gaps) * 1.45 + 0.35 * sum(gaps)
        score += 0.15 * len({p["family"] for p in items})
        if cohesive:
            score -= 0.55 * len({p["type"]["display"] for p in items})
        key = (-sum(bool(p["type"]["missing"]) for p in items), -sum(misses), score)
        if best is None or key > best:
            best, winner = key, items
    if winner is None:
        raise ValueError("no feasible joint layout at this type scale and text length")
    for i, (p, group) in enumerate(zip(winner, sets, strict=True)):
        p["intent"].update(
            measured=len(group),
            feasible=feasible[i],
            all_feasible=all_feasible,
            body_options=sorted({a["type"]["body"] for a in group}),
            material_options=list(MATERIALS),
        )
    return count, winner


def _solve(concepts, *, size, terms, revision=3, cohesive=False, material="flat"):
    from .type_material import MATERIALS

    if revision not in (1, 2, 3, 4):
        raise ValueError("unknown layout revision")
    if material not in MATERIALS or (material != "flat" and revision != 4):
        raise ValueError("unsupported material for this layout revision")
    w, h = _size(size)
    if len(concepts) != 3:
        raise ValueError("three concepts required")
    inputs = [_prepare(Concept.model_validate(c), revision) for c in concepts]
    if len({c["idea"].casefold() for c in inputs}) != 3:
        raise ValueError("duplicate idea")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node + Playwright are required")
    script = Path(__file__).with_name("runtime") / "measure_composition.cjs"
    payload = {"concepts": inputs, "size": [w, h], "revision": revision}
    if revision >= 3:
        from .type_material import cast, font_styles, intent_profiles, profiles

        variants = []
        for c in inputs:
            options = (
                intent_profiles(c, cohesive=cohesive, material=material)
                if revision == 4
                else profiles(c, cohesive=cohesive)
            )
            variants.append([cast(c, p) for p in options])
        payload["concepts"] = [v for family in variants for v in family]
        payload["fonts"] = font_styles(v["cast"] for v in payload["concepts"])
    result = subprocess.run(
        [node, str(script)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        timeout=30,
        check=True,
    )
    sets = json.loads(result.stdout)
    if revision >= 3:
        # Retain a representative per orientation and face. Avoid selecting three
        # repeated orientations, even if they happen to maximize headline size.
        measured = iter(sets)
        sets = []
        for family in variants:
            candidates = []
            for _ in family:
                seen = set()
                for item in next(measured):
                    if item["direction"] in seen:
                        continue
                    seen.add(item["direction"])
                    candidates.append(item)
            sets.append(candidates)
    count, plans = (
        _select_intent(inputs, sets, (w, h), cohesive)
        if revision == 4
        else _select_legacy(sets, (w, h), revision, cohesive)
    )
    return [
        dict(
            **p,
            **{k: v for k, v in c.items() if k != "styles"},
            size=[w, h],
            choices=count,
            required=terms,
            layout_revision=revision,
        )
        for c, p in zip(inputs, plans, strict=True)
    ]


def _select_legacy(sets, size, revision, cohesive):
    feasible = []
    for items in product(*sets):
        if len({p["direction"] for p in items}) != 3:
            continue
        gaps = [_distance(a, b, size) for a, b in combinations(items, 2)]
        if min(gaps) < 0.19:
            continue
        score = sum(p["value"] for p in items) + min(gaps) * 1.45 + 0.35 * sum(gaps)
        if revision >= 2:
            families = {p["family"] for p in items}
            score += 0.55 * len(families) - 1.25 * sum(p["word_splits"] for p in items)
        if revision == 3:
            weight = -0.55 if cohesive else 0.86
            score += weight * len({p["type"]["display"] for p in items})
            score += 0.12 * len({p["type"]["material"] for p in items})
        feasible.append((score, items))
    if not feasible:
        raise ValueError("no feasible joint layout at this type scale and text length")
    _, plans = max(feasible, key=lambda x: x[0])
    return len(feasible), plans


def artwork_slot(plan):
    from .composition_gate import missing_copy
    from .delivery import slot_notes

    x, y, w, h = plan["boxes"]["art"]
    page = (
        "<main>"
        + "".join(
            "<div>" + html.escape(plan[role]) + "</div>" for role in plan["boxes"] if role != "art"
        )
        + "</main>"
    )
    return {
        **slot_notes(plan),
        "required_in_art": missing_copy(plan.get("required", ()), page),
        "idea": plan["idea"],
        "frame": [x, y, w, h],
        "viewBox": f"0 0 {w} {h}",
        "paper": plan["paper"],
        "ink": plan["ink"],
        "accent": plan["accent"],
        "direction": plan["direction"],
        "title": plan["title"],
        "face": plan["face"],
        "title_box": plan["boxes"]["title"],
        "title_lines": plan["lines"]["title"],
        **(
            {"typography": {k: plan["type"][k] for k in ("display", "body", "detail", "material")}}
            if "type" in plan
            else {}
        ),
    }


def render_composition(plan, svg):
    """Internal compiler for a trusted engine plan and untrusted isolated artwork."""
    from .composition_svg import clean_svg

    W, H = plan["size"]
    font_css = surface = ""
    if "type" in plan:
        from .type_material import font_styles, headline, texture

        font_css = font_styles([plan["type"]])
        surface = texture(plan["type"]["material"], _luma(plan["paper"]) < 0.24)
    out = [
        '<!doctype html><html><head><meta charset="utf-8"><style>*{box-sizing:border-box}body,figure,div{margin:0;padding:0}'
        + font_css
        + "</style></head><body>",
        f'<main style="position:relative;width:{W}px;height:{H}px;background:{plan["paper"]}'
        + (";" + surface if surface else "")
        + '">',
    ]
    for key, (x, y, w, h) in plan["boxes"].items():
        box = f"position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;"
        if key == "art":
            art = clean_svg(svg, width=w, height=h)
            out.append(f'<figure data-role="visual" style="{box}">{art}</figure>')
        else:
            role = {"title": "title", "lead": "subtitle", "eyebrow": "meta", "note": "source"}[key]
            rule = plan["css"][key] + f"font-size:{plan['font'][key]}px;"
            caption = (
                headline(plan[key], plan["type"])
                if key == "title" and "type" in plan
                else html.escape(plan[key])
            )
            out.append(f'<div data-role="{role}" style="{box}{rule}">{caption}</div>')
    return "".join(out) + "</main></body></html>"
