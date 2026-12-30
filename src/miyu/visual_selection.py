"""Opt-in, local Impress proofing. Rank observed defects, never an aesthetic score."""

from __future__ import annotations

import os
from dataclasses import dataclass
from hashlib import sha256
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory

from pptx import Presentation

from .critique import critique
from .narrative import Band, Narrative, Plot, recompose
from .narrative_io import Rebuild
from .package import _read
from .preview import PreviewError, preview_native


@dataclass
class _Proof:
    deck: Path
    result: dict
    review: dict

    @property
    def pdf(self):
        return self.deck.with_suffix(".pdf")


def _render(deck, result):
    pdf = preview_native(deck, deck.with_suffix(".pdf"), result["pages"])
    report = critique(pdf, deck)
    # A partially completed audit may have valid page readings but no chart checks.
    if "bar_directions" not in report or len(report["pages"]) != result["pages"]:
        raise PreviewError("渲染检查未完成。" + "，".join(report["errors"]))
    return _Proof(deck, result, report)


def _evidence(report, number):
    raster = report["pages"][number - 1]
    design = report["design"]["pages"][number - 1]
    # The rendered 32 x 18 mask detects detail on dark or light backgrounds.
    # Ignore the outer ring (rules, footers). Assess crowding and confinement
    # only on substantial text pages, not on deliberately sparse covers.
    bits = f"{int(raster['occupancy'], 16):0576b}"
    cells = [(i % 32, i // 32) for i, bit in enumerate(bits) if bit == "1"]
    core = [(x, y) for x, y in cells if 1 <= x <= 30 and 1 <= y <= 16]
    occupied = len({((x - 1) // 10, (y - 1) // 8) for x, y in core})
    dense = design["body_chars"] >= 60
    quiet = raster["quiet_ratio"]
    errors = [e for e in report["errors"] if e.startswith(f"第 {number} 页")]
    repeated = any(
        run["warning"] and run["start"] <= number <= run["end"] for run in report["design"]["runs"]
    )
    # Order is intentional. No gain in whitespace can compensate for a lost glyph.
    costs = {
        "render_errors": len(errors),
        "missing_chars": raster["missing_chars"],
        "outside_glyphs": raster["outside_glyphs"],
        "flat_glyphs": raster["flat_glyphs"],
        "collision_pairs": raster["collision_pairs"],
        "low_contrast_shapes": len(design["low_contrast_shape_ids"]),
        "small_body_chars": design["small_body_chars"],
        "projection_deficit_pt": round(max(0, 16 - raster["median_pt"]), 1) if dense else 0,
        "hierarchy_alerts": len({"flat", "dense"}.intersection(design["signals"])),
        "white_space_alerts": int(quiet < 0.2) + int(dense and (occupied < 3 or quiet > 0.93)),
        "repeated_structure": int(repeated),
    }
    return {
        "costs": costs,
        "errors": errors,
        "occupied_sectors": occupied,
        "quiet_ratio": quiet,
        "median_pt": raster["median_pt"],
        "min_contrast": design["min_contrast"],
        "pixel_sha256": raster["pixel_sha256"],
        "visual_center": raster.get("visual_center"),
        "detail_density": raster.get("detail_density"),
        "body_chars": design["body_chars"],
        "text_chars": raster.get("text_chars"),
        "visual_objects": [raster.get("pictures"), raster.get("charts")],
    }


def _pixel_tie(original, alternative):
    """Prefer a material optical improvement only on comparable, text-heavy pages.

    Density is local RGB variation at projected size, not a count of objects.
    Preserve intentionally sparse, asymmetric artwork and all higher-priority
    decisions. Require non-regression of type size and observed contrast.
    """
    if (
        any(original["costs"].values())
        or original["costs"] != alternative["costs"]
        or original["pixel_sha256"] == alternative["pixel_sha256"]
        or original["body_chars"] < 60
        or not original["text_chars"]
        or original["text_chars"] != alternative["text_chars"]
        or original["visual_objects"] != alternative["visual_objects"]
        or alternative["median_pt"] < original["median_pt"]
        or (alternative["min_contrast"] or 0) < (original["min_contrast"] or 0)
        or any(
            c["visual_center"] is None or c["detail_density"] is None
            for c in (original, alternative)
        )
    ):
        return None
    before, after = (
        hypot(c["visual_center"][0] - 0.5, c["visual_center"][1] - 0.48)
        for c in (original, alternative)
    )
    old, new = original["detail_density"], alternative["detail_density"]
    if not 0.07 <= new <= 0.68:
        return None
    if before >= 0.17 and before - after >= 0.075 and abs(new - old) <= 0.075:
        return "pixel_balance"
    if after <= before + 0.015 and (
        (old > 0.68 and old - new >= 0.1) or (old < 0.07 and new - old >= 0.05)
    ):
        return "pixel_density"
    return None


def _select(proofs, selected):
    choices, pages = {}, []
    for number in selected:
        candidates = {key: _evidence(value.review, number) for key, value in proofs.items()}
        costs = {k: v["costs"] for k, v in candidates.items()}
        # Authored is considered first and wins exact ties.
        winner = min(costs, key=lambda k: tuple(costs[k].values()))
        why = "single_candidate"
        if len(costs) > 1:
            why = next(
                (key for key in costs[winner] if len({v[key] for v in costs.values()}) > 1),
                "authored_tie",
            )
            if why == "authored_tie" and set(candidates) == {"authored", "adaptive"}:
                change = _pixel_tie(candidates["authored"], candidates["adaptive"])
                winner = "adaptive" if change else "authored"
                why = change or why
        choices[number] = winner
        pages.append({"page": number, "selected": winner, "reason": why, "candidates": candidates})
    return choices, pages


def _deck_cost(mode, pages):
    # A hundred tied pages should not outvote a single important contrast repair.
    rows = [p["candidates"][mode]["costs"].values() for p in pages]
    return tuple(sum(column) for column in zip(*rows, strict=True))


def _combine(source, spec, dest, proofs, choices):
    """Republish verified native pages from the original, retaining the original relationships."""
    original = Rebuild(source)
    if original.digest != spec.source_sha256:
        raise ValueError("渲染期间原稿变更")
    slides = {name: Presentation(proof.deck).slides for name, proof in proofs.items()}
    pages, metrics, composition = {}, {}, {}
    for scene in spec.scenes:
        i = scene.page
        mode = choices[i]
        selected = slides[mode][i - 1]
        notes = None
        if scene.notes is not None:
            if not selected.has_notes_slide or selected.notes_slide.notes_text_frame is None:
                raise PreviewError(f"第 {i} 页缺少讲者备注")
            notes = selected.notes_slide.notes_text_frame.text
        pages[i] = selected._element, notes
        # Only the original, explicit chart styling may be replayed.
        for node in scene.layers:
            for item in node.children if isinstance(node, Band) else [node]:
                if isinstance(item, Plot) and item.colors:
                    original.polish(i, *item.colors)
        result = proofs[mode].result
        metrics[str(i)] = result["scene_metrics"][str(i)]
        if i in result["composition"]:
            composition[i] = result["composition"][i]
    result = original.publish(dest, pages)
    proof = _render(dest, result)
    report = proof.review
    result.update(
        scene_metrics=metrics,
        composition=composition,
        review_pass=proofs["adaptive"].result["review_pass"],
        structural_check=report["design"]["summary"],
        warnings=report["design"]["warnings"],
        quantity_review=report["claims"],
    )
    for page in report["pages"]:
        i = page["page"]
        expected = proofs[choices.get(i, "authored")].review["pages"][i - 1]
        if page["pixel_sha256"] != expected["pixel_sha256"]:
            raise PreviewError(f"合并复核时第 {i} 页像素与选中版本不一致")
    return proof


def _install(proof, output, pdf):
    # Both paths live on the staging filesystem. Hard links cannot replace a
    # concurrent writer, including one who created a dangling symlink.
    os.link(proof.deck, output)
    try:
        os.link(proof.pdf, pdf)
    except BaseException:
        if not output.is_symlink() and output.exists() and output.samefile(proof.deck):
            output.unlink()
        raise


def refine(source: Path, output: Path, plan: Narrative | dict) -> dict:
    """Explicit local rendering of a trusted deck. Publish only a verified PPTX/PDF pair."""
    source, output = Path(source), Path(output)
    if output.suffix.lower() != ".pptx":
        raise ValueError("需要 .pptx 输出")
    pdf = output.with_suffix(".pdf")
    if any(p.is_symlink() or p.exists() for p in (output, pdf)):
        raise FileExistsError("不覆盖原稿、已有 PPTX 或 PDF")
    spec = Narrative.model_validate(plan)
    selected = sorted(s.page for s in spec.scenes)
    output.parent.mkdir(parents=True, exist_ok=True)
    failures, proofs = {}, {}
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp)
        for mode in ("authored", "adaptive"):
            deck = folder / f"{mode}.pptx"
            try:
                result = recompose(source, deck, spec, adaptive=mode == "adaptive")
                proofs[mode] = _render(deck, result)
            except (ValueError, RuntimeError, OSError) as err:
                failures[mode] = str(err)
        if not proofs:
            raise PreviewError("两种排版均无法完成渲染检查。" + "，".join(failures.values()))
        choices, pages = _select(proofs, selected)
        mode = next(iter(choices.values()))
        if len(set(choices.values())) > 1:
            try:
                winner = _combine(source, spec, folder / "mixed.pptx", proofs, choices)
                if not winner.review["ok"]:
                    raise PreviewError("，".join(winner.review["errors"]))
                mode = "mixed"
            except (ValueError, RuntimeError, OSError) as err:
                failures["mixed"] = str(err)
                valid = {key: p for key, p in proofs.items() if p.review["ok"]}
                if not valid:
                    raise PreviewError("合并复核失败，未发布文件。" + str(err)) from err
                mode = min(valid, key=lambda k: _deck_cost(k, pages))
                winner = valid[mode]
                for page in pages:
                    if page["selected"] != mode:
                        page.update(selected=mode, reason="whole_deck_fallback")
        else:
            winner = proofs[mode]
        # Re-open the exact files about to be linked. Even errors on pages outside
        # the edit boundary must be disclosed, never silently "fixed" by editing them.
        review = critique(winner.pdf, winner.deck)
        if not review["ok"] or len(review["pages"]) != winner.result["pages"]:
            raise PreviewError("最终渲染复核失败，未发布文件。" + "，".join(review["errors"]))
        if any(
            before["pixel_sha256"] != after["pixel_sha256"]
            for before, after in zip(winner.review["pages"], review["pages"], strict=True)
        ):
            raise PreviewError("最终复核时投影画面发生变化，未发布文件")
        if sha256(_read(source)).hexdigest() != spec.source_sha256:
            raise ValueError("渲染期间原稿变更")
        if sha256(_read(winner.deck)).hexdigest() != winner.result["output_sha256"]:
            raise ValueError("渲染期间候选文件变更")
        _install(winner, output, pdf)
        return {
            **winner.result,
            "pdf": str(pdf),
            "review": review,
            "visual_selection": {"mode": mode, "pages": pages, "failures": failures},
        }
