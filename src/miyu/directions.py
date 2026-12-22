"""Verify immutable author sessions, render real proofs, and return distinct choices."""

import json
import math
import shutil
import subprocess
from dataclasses import asdict, replace
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops

from .composition_distance import compare_designs
from .composition_mcp import _pack, _sha, check_approval
from .composition_svg import art_signature
from .precompose import Concept, _solve, render_composition
from .quality_repair import repairs
from .quality_surface import _publish, _render, _Trial


def sealed_sources(folder: Path):
    """No unverified HTML or CSS from the host may be opened for proofing."""
    folder = Path(folder)
    events = [json.loads(s) for s in (folder / "calls.jsonl").read_text().splitlines()]
    events = [e for e in events if e["action"] != "ready"]
    if events and events[0].get("hold_for_review"):
        events = check_approval(folder, events, json.loads((folder / "plans.json").read_bytes()))
    if [e["action"] for e in events] != ["plan", "draw", "draw", "draw", "finish"]:
        raise ValueError("missing or unordered precompositions")
    raw = (folder / "plans.json").read_text()
    if _sha(raw) != events[0]["sha256"]:
        raise ValueError("plan changed")
    plans = json.loads(raw)
    inputs = [{k: p[k] for k in Concept.model_fields} for p in plans]
    for plan, concept in zip(plans, inputs, strict=True):
        if "requested_ink" in plan:
            concept["ink"] = plan["requested_ink"]
        elif plan["correction"] is True:
            # Early sessions saved the correction flag and final ink only.
            # All low-contrast inputs map to the same deterministic extreme.
            # Recheck this branch without claiming to know the requested ink.
            concept["ink"] = plan["paper"]
    from .delivery import scope_for

    scope = scope_for(plans)
    current = _solve(
        inputs,
        size=plans[0]["size"],
        terms=plans[0].get("required", []),
        revision=plans[0].get("layout_revision", 1),
        cohesive=plans[0].get("type", {}).get("policy") == "cohesive",
        material=plans[0]["type"]["material"] if plans[0].get("layout_revision") == 4 else "flat",
    )
    for old, verified in zip(plans, current, strict=True):
        if scope is not None:
            verified["delivery"] = {
                "requirements": scope.model_dump(mode="json"),
                "brief_sha256": plans[0]["delivery"]["brief_sha256"],
            }
        if "layout_revision" not in old:
            verified.pop("layout_revision", None)
        if "requested_ink" not in old:
            verified.pop("requested_ink", None)
            verified.pop("required", None)
    if current != plans:
        raise ValueError("input, font environment or measurement changed")
    sources = []
    for slot, plan in enumerate(plans, 1):
        (record,) = [e for e in events[1:-1] if e["slot"] == slot]
        art = (folder / f"art-{slot}.svg").read_text()
        source = render_composition(plan, art)
        if (
            _sha(art) != record["art"]
            or art_signature(art) != record["signature"]
            or _sha(source) != record["html"]
            or source != (folder / f"direction-{slot}.html").read_text()
        ):
            raise ValueError("artwork or draft changed")
        sources.append(source)
    if len({e["signature"] for e in events[1:-1]}) != 3 or events[-1]["sha256"] != list(
        map(_sha, sources)
    ):
        raise ValueError("duplicate or unsealed set")
    return plans, sources


def _leading_space(scene):
    """Use only free space below text. Never move ink or encroach on a neighbour."""
    growth = {}
    for n in scene.nodes:
        if (
            n.locked
            or not n.overflow
            or not n.ink
            or n.role not in {"title", "subtitle", "source", "meta", "body"}
        ):
            continue
        b = n.box
        pad = max(3.0, 0.05 * n.font)
        gap = (
            min(
                [
                    other.box.y
                    for other in scene.nodes
                    if other.id != n.id
                    and other.role != "background"
                    and other.box.right > b.x
                    and other.box.x < b.right
                    and other.box.bottom > b.bottom
                ]
                + [scene.height]
            )
            - b.bottom
        )
        delta = math.ceil(n.overflow) + 1
        if delta + pad <= gap and delta <= max(4, n.font * 0.35):
            growth[n.id] = {"box": asdict(replace(b, h=b.h + delta))}
    return growth


def _proof(source, size, output):
    """Limit corrections to local paint and padding. Never relocate or resize type or artwork."""
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp).resolve()
        original = _Trial("authored", {})
        _render(source, size, root / "raw", [original])
        trials = [original]
        fixed = []
        for moves, why in repairs(original.scene, original.evidence, {}):
            patch = {
                n: {k: v for k, v in m.items() if k in {"labelHalo", "runColors", "color"}}
                for n, m in moves.items()
            }
            patch = {n: m for n, m in patch.items() if m}
            if patch and all(t.moves != patch for t in fixed):
                fixed.append(
                    _Trial(
                        f"paint-{len(fixed) + 1}",
                        patch,
                        tuple(r for r in why if r in ("occlusion", "contrast")),
                    )
                )
        growth = _leading_space(original.scene)
        if growth:
            for trial in (original, *fixed.copy()):
                patch = dict(trial.moves)
                for key, extra in growth.items():
                    patch[key] = {**patch.get(key, {}), **extra}
                fixed.append(_Trial(f"padding-{trial.name}", patch, (*trial.reasons, "overflow")))
        _render(source, size, root / "paint", fixed)
        # The trial renderer can normalize a line box. Reject any glyph or
        # object relocation, even if that would clear a hard issue.
        fixed = [
            t
            for t in fixed
            if all(
                a.ink == b.ink and a.font == b.font and (a.id in growth or a.box == b.box)
                for a, b in zip(original.scene.nodes, t.scene.nodes, strict=True)
            )
        ]
        trials += fixed
        return _publish(source, output, root / "published", trials, False)


def artwork_audits(sources, size, *, label_bounds=False):
    script = Path(__file__).with_name("runtime") / "art_audit.cjs"
    cmd = shutil.which("node")
    if not cmd:
        raise RuntimeError("Node missing")
    request = [{"size": size, "html": source, "label_bounds": label_bounds} for source in sources]
    response = subprocess.run(
        [cmd, str(script)],
        input=_pack(request).encode(),
        capture_output=True,
        timeout=40,
        check=True,
    )
    return json.loads(response.stdout)


def _check_artwork(proofs, size):
    audits = artwork_audits([Path(p["html"]).read_text() for p in proofs], size)
    for proof, audit in zip(proofs, audits, strict=True):
        with Image.open(proof["preview"]) as png:
            x, y, w, h = audit["boxes"]["art"]
            rgb = png.convert("RGB").crop((x, y, x + w, y + h)).resize((96, 96))
            delta = ImageChops.difference(rgb, Image.new("RGB", rgb.size, rgb.getpixel((0, 0))))
            channels = delta.split()
            peak = ImageChops.lighter(channels[0], ImageChops.lighter(channels[1], channels[2]))
            if sum(peak.histogram()[13:]) < 40:
                audit["problems"].append(["empty_picture"])
    return audits


def _check_delivery(plan, proof, extra, brief):
    from .composition_gate import copy_flags, missing_copy, required_copy
    from .delivery import delivered_hits

    hits = delivered_hits(plan, extra.pop("blocks", {}))
    extra["problems"].extend(copy_flags(plan))
    chosen = plan.get("type")
    if chosen:
        if chosen["display"] not in extra["loadedFaces"]:
            extra["problems"].append(["missing_display_font", chosen["display"]])
        if chosen["missing"]:
            extra["warnings"].append(["system_glyph_fallback", chosen["missing"]])
    required = list(dict.fromkeys([*plan.get("required", []), *required_copy(brief)]))
    for phrase in missing_copy(required, Path(proof["html"]).read_text()):
        extra["problems"].append(["missing_required_copy", phrase])
    data = json.loads(Path(proof["report"]).read_bytes())
    candidate = next(c for c in data["candidates"] if c["name"] == proof["selected"])
    ok = proof["status"] == "verified" and not extra["problems"]
    return {
        **hits,
        "passed": ok,
        "quality": proof["status"],
        "hard": candidate["hard"],
        "selected": proof["selected"],
        "layout": plan["direction"],
        "preflight": extra,
    }


def assess_directions(folder: Path, output: Path, *, brief="", reviews=(), locked=()):
    """Run the original hard checks plus clip, visible picture and diversity checks."""
    from .creative_review import inspect_set, seal_proof
    from .delivery import decision_input, evaluate_set, scope_for

    plans, sources = sealed_sources(folder)
    scope = scope_for(plans, brief)
    locked = tuple(locked)
    size = plans[0]["size"]
    output = Path(output)
    output.mkdir(parents=True, mode=0o700)
    proofs = [_proof(src, size, output / str(i)) for i, src in enumerate(sources, 1)]
    checks = _check_artwork(proofs, size)
    rows = []
    for i, (proof, extra) in enumerate(zip(proofs, checks, strict=True), 1):
        check = _check_delivery(plans[i - 1], proof, extra, brief)
        rows.append({"slot": i, **check, "file": f"{i}/index.png"})
    pairs = []
    for a, b in combinations(rows, 2):
        diff = compare_designs(
            output / a["file"], output / b["file"], a["preflight"]["boxes"], b["preflight"]["boxes"]
        )
        pairs.append(
            dict(
                pair=[a["slot"], b["slot"]],
                passed=bool(a["passed"] and b["passed"] and diff["distinct"]),
                **diff,
            )
        )
    count = (
        3
        if all(p["passed"] for p in pairs)
        else 2
        if any(p["passed"] for p in pairs)
        else int(any(r["passed"] for r in rows))
    )
    result = {
        "schema": "miyu.directions/1",
        "directions": rows,
        "comparisons": pairs,
        "usable_count": count,
        "technical_pass": count >= 2,
        "creative_review": inspect_set(
            plans,
            rows,
            pairs,
            [output / r["file"] for r in rows],
            brief=brief,
            reviews=reviews,
            locked=locked,
        ),
    }
    if scope is not None:
        result["scope_index"] = decision_input(scope)
        result["delivery"] = evaluate_set(result, result["creative_review"], locked)
    result["proof_key"] = seal_proof(result)
    (output / "directions.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result
