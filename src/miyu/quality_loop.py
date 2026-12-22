"""Small closed loop: audit the native package, retry flagged scenes, publish once."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .adaptive import choose
from .design_audit import assess
from .narrative import W, _compile
from .package import _read
from .quantity_audit import screen_claims
from .typography import LayoutError


def _measure(report, selected):
    flags = {}
    for p in report["pages"]:
        if p["page"] in selected and p["signals"]:
            flags[p["page"]] = set(p["signals"])
    for run in report["runs"]:
        if run["warning"]:
            for index in range(run["start"], run["end"] + 1):
                if index in selected:
                    flags.setdefault(index, set()).add("repeat")
    return flags


def _cost(report, issues, selected):
    # Ordered constraints prevent a more varied layout from buying illegibility.
    hard = sum("contrast" in s for s in issues.values())
    tiny = sum("small" in s for s in issues.values())
    soft = sum("dense" in s or "flat" in s for s in issues.values())
    repeated = sum("repeat" in s for s in issues.values())
    return (
        hard,
        tiny,
        soft + repeated,
        sum(p["panel_count"] for p in report["pages"] if p["page"] in selected),
    )


def _emit(src, scenes, dest):
    pages = {}
    stats = {}
    for scene in scenes:
        p = scene.page
        try:
            root, polish, metadata = _compile(src.slides[p - 1], scene, src.width / (W * 12700))
            if polish:
                src.polish(p, *polish)
            pages[p] = (root, scene.notes)
            stats[str(p)] = metadata
        except (ValueError, LayoutError) as e:
            raise LayoutError(f"第 {p} 页 · {e}") from e
    return {**src.publish(dest, pages), "scene_metrics": stats}


def deliver(src, source, output, bound, adaptive):
    output = Path(output)
    if output.suffix.lower() != ".pptx":
        raise ValueError("需要 .pptx 输出")
    if output.is_symlink() or output.exists():
        raise FileExistsError("不覆盖原件或已有文件")
    output.parent.mkdir(parents=True, exist_ok=True)
    eligible = {s.page for s in bound if s.notes is not None}
    chosen, meta = choose(bound, eligible) if adaptive else (bound, {})
    with TemporaryDirectory(dir=output.parent) as tmp:
        file = Path(tmp) / "proof.pptx"
        result = _emit(src, chosen, file)
        report = assess(file)
        selected = {k for k, v in meta.items() if v["candidates"] > 1}
        issues = _measure(report, selected)
        history = {"reconsidered": sorted(issues), "accepted": False}
        if issues:
            alt, metrics = choose(bound, eligible, avoid={i: meta[i] for i in issues})
            # Hold every page outside the review boundary bit-stable.
            revision = {s.page: s for s in alt if s.page in issues}
            proposal = [revision.get(s.page, s) for s in chosen]
            test = Path(tmp) / "alternative.pptx"
            other = _emit(src, proposal, test)
            review = assess(test)
            gain = _cost(review, _measure(review, selected), selected)
            prior = _cost(report, issues, selected)
            history.update(before=prior, alternative=gain)
            if gain < prior:
                history["accepted"] = True
                file, report, result = test, review, other
                meta.update({k: metrics[k] for k in issues})
        result.update(
            composition=meta,
            review_pass=history,
            structural_check=report["summary"],
            warnings=report["warnings"],
            quantity_review=screen_claims(file),
        )
        if _read(Path(source)) != src.raw:
            raise ValueError("生成期间原件变更")
        os.link(file, output)
        return result
