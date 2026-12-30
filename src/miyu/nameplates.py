"""Versioned, offline design runs for a single two-sided event roster."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .fold_deck import fold_deck
from .guest_art import save_faces
from .identity import GUIDES, Brief, Style, propose, sample_style, snapshot
from .identity_review import corrected, review, verify_sheet
from .impose import impose
from .preview import PreviewError, preview_native
from .proof_spreads import spreads


def _render(folder, stem, brief, style, plans):
    deck = folder / f"{stem}.pptx"
    image = folder / f"{stem}.pdf"
    save_faces(brief, style, plans, deck)
    preview_native(deck, image, len(plans))
    return review(deck, image, plans, brief)


def _publish(staged, dest):
    # Do not replace a previous production job or files from a concurrent process.
    dest.mkdir(mode=0o700)
    linked = []
    try:
        for path in sorted(staged.iterdir()):
            target = dest / path.name
            os.link(path, target)
            linked.append((path, target))
    except BaseException:
        for path, target in linked:
            if not target.is_symlink() and target.exists() and path.samefile(target):
                target.unlink()
        if not any(dest.iterdir()):
            dest.rmdir()
        raise


def _write(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def _print(folder, stem, brief):
    faces = folder / f"{stem}.pdf"
    flat = folder / f"{stem}-A4.pdf"
    summary = impose(faces, flat)
    summary["pdf"] = flat.name
    summary["sides"] = verify_sheet(flat, faces, brief.guests)
    return summary


def _finish(work, staged, brief, style, selected, prior, rows):
    proposals = [corrected(p, review) for p, review in zip(selected, prior, strict=True)]
    first = _render(work, "adjusted", brief, style, proposals)
    accepted = []
    final = []
    for i, (before, after) in enumerate(zip(prior, first, strict=True)):

        def error(d):
            return sum(abs(d[k]["optical_dx"]) for k in ("main", "secondary") if d.get(k))

        # Prevent a change in one name from accepting regressions on other faces.
        keep = not after["issues"] and (after["cost"], error(after)) <= (
            before["cost"],
            error(before),
        )
        actual = proposals[i] if keep else selected[i]
        accepted.append(actual)
        final.append(after if keep else before)
        rows[i].update(
            adjusted=after,
            correction_accepted=actual != selected[i],
            layout=asdict(actual),
            final=final[-1],
        )
    if accepted == proposals:
        for ext in ("pptx", "pdf"):
            os.link(work / f"adjusted.{ext}", staged / f"design.{ext}")
    else:
        check = _render(staged, "design", brief, style, accepted)
        for i, (a, b) in enumerate(zip(check, final, strict=True)):
            if a["issues"] or a["pixel_sha256"] != b["pixel_sha256"]:
                raise PreviewError(f"第 {i + 1} 页重新排版后与选定画面不符")
    return _print(staged, "design", brief), accepted


def nameplates(
    brief: Brief | dict,
    output: Path,
    *,
    reference: Path | None = None,
    style: Style | dict | None = None,
    compare: bool = False,
) -> dict:
    """Create a new folder with proofs, editable faces, imposed sheets and an audit trail."""
    b = Brief.model_validate(brief)
    output = Path(output)
    if output.is_symlink() or output.exists():
        raise FileExistsError("请使用新的输出目录，保留上次成品")
    if style is not None and reference is not None:
        raise ValueError("请选择本地参考图或已有样式文件")
    if style is not None:
        palette, source = Style.model_validate(style), {"source": "style"}
    else:
        palette, source = sample_style(Path(reference) if reference else None)
    groups = [propose(n, palette) for n in b.guests]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        staged = work / "output"
        staged.mkdir(mode=0o700)
        plans = [p for group in groups for p in (group if compare else group[1:])]
        observed = _render(work, "proof", b, palette, plans)
        rows = []
        selected = []
        prior = []
        start = 0
        for i, group in enumerate(groups):
            count = len(group) if compare else len(group) - 1
            options = observed[start : start + count]
            start += count
            pairs = list(zip(group[1:], options[-(len(group) - 1) :], strict=True))
            usable = [(p, m) for p, m in pairs if not m["issues"]]
            if not usable:
                raise PreviewError(f"第 {i + 1} 位未找到可安全展示的排版，请复核姓名和字体")
            choice, metrics = min(usable, key=lambda item: item[1]["cost"])
            rows.append(
                {
                    "page": i + 1,
                    "role": choice.identity.role,
                    "candidates": options,
                    "selected": choice.route,
                }
            )
            selected.append(choice)
            prior.append(metrics)
        audit = {
            "profile": palette.model_dump(),
            "reference": source,
            "rules": [asdict(g) for g in GUIDES],
            "pages": rows,
        }
        audit["design"], winners = _finish(work, staged, b, palette, selected, prior, rows)
        if compare:
            control = [g[0] for g in groups]
            check = _render(staged, "basic", b, palette, control)
            for i, q in enumerate(check):
                if q["issues"] or q["pixel_sha256"] != rows[i]["candidates"][0]["pixel_sha256"]:
                    raise PreviewError(f"第 {i + 1} 页基础稿与对照画面不符")
            audit["basic"] = _print(staged, "basic", b)
            spreads(staged, rows)
        folded = staged / "design-A4.pptx"
        native = fold_deck(staged / "design.pptx", folded)
        native["pptx"] = folded.name
        rerender = preview_native(folded, work / "office-A4.pdf", len(b.guests))
        native["sides"] = verify_sheet(rerender, staged / "design.pdf", b.guests)
        audit["editable_print"] = native
        _write(staged / "style.json", snapshot(palette, winners).model_dump())
        _write(staged / "brief.json", b.model_dump())
        audit["files"] = {f.name: sha256(f.read_bytes()).hexdigest() for f in staged.iterdir()}
        _write(staged / "review.json", audit)
        _publish(staged, output)
    return {
        "folder": str(output),
        "pages": len(b.guests),
        "rendered_candidates": len(plans),
        "adjustments": sum(r["correction_accepted"] for r in rows),
        "audit": str(output / "review.json"),
        "print": str(output / "design-A4.pdf"),
        "folded": str(output / "design-A4.pptx"),
        **({"comparison": str(output / "comparison.pdf")} if compare else {}),
        "pptx": str(output / "design.pptx"),
    }
