"""Local, bounded proof loop for static model-authored surfaces."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .quality_eval import HARD, evaluate
from .quality_experience import experience
from .quality_input import normalize_design, render_design
from .quality_layout import propose
from .quality_repair import repairs, select, signature
from .quality_types import ROLES, Box, Node, Scene


@dataclass
class _Trial:
    name: str
    moves: dict
    reasons: tuple = ()
    scene: Scene | None = None
    evidence: dict | None = None
    path: Path | None = None
    auto: tuple = ()

    @property
    def faults(self):
        return tuple(self.evidence["hard"][key] for key in HARD)

    def export(self):
        return {
            "name": self.name,
            "reasons": self.reasons,
            "moves": self.moves,
            "structure": signature(self.scene),
            "sha256": sha256(self.path.with_suffix(".png").read_bytes()).hexdigest(),
            **self.evidence,
        }


def _size(size):
    w, h = size
    if not all(type(v) is int and 128 <= v <= 4096 for v in (w, h)) or w * h > 8_500_000:
        raise ValueError("画幅需在 128 至 4096 像素内且总面积不超过 850 万像素")
    return w, h


def _node(data):
    data["box"] = Box(**data["box"])
    data["ink"] = tuple(Box(**line) for line in data["ink"])
    data["borders"] = tuple(data.get("borders", []))
    return Node(**data)


def _render(source, size, folder, trials):
    if not trials:
        return
    folder.mkdir()
    cmd = shutil.which("node")
    if not cmd:
        raise RuntimeError("渲染需 Node.js 和 Playwright Chromium")
    payload = {
        "source": source,
        "width": size[0],
        "height": size[1],
        "directory": str(folder),
        "roles": sorted(ROLES),
        "plans": [t.moves for t in trials],
    }
    try:
        p = subprocess.run(
            [cmd, str(Path(__file__).with_name("runtime") / "quality.cjs")],
            input=json.dumps(payload, ensure_ascii=False).encode(),
            capture_output=True,
            timeout=35 + 4 * len(trials),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("浏览器复核超时，未交付") from exc
    if p.returncode:
        if b"active content" in p.stderr or b"external resource" in p.stderr:
            raise ValueError("仅允许无脚本、无外部资源的静态页面")
        if b"Cannot find module" in p.stderr or b"Executable doesn't exist" in p.stderr:
            raise RuntimeError("请安装 Playwright 和 Chromium，见 docs/design.md")
        raise RuntimeError("页面复核失败，请核对单个 main、直属图层数量及内嵌资源")
    for i, t in enumerate(trials):
        t.path = folder / str(i)
        data = json.loads(t.path.with_suffix(".json").read_bytes())
        t.auto = tuple(data["auto"])
        t.scene = Scene(*size, tuple(_node(n) for n in data["nodes"]))
        with (
            Image.open(t.path.with_suffix(".png")) as art,
            Image.open(folder / f"{i}-under.png") as under,
        ):
            t.evidence = evaluate(t.scene, art, backdrop=under, fragments=data["fragments"])


def _variants(initial, limit):
    if limit <= 0:
        return []
    results = []
    for plan in propose(initial, limit=limit):
        moves = {}
        for a, b in zip(initial.nodes, plan.scene.nodes, strict=True):
            if a == b or a.locked:
                continue
            moves[a.id] = {"box": asdict(b.box), "font": b.font, "align": b.align}
        if moves:
            results.append(_Trial(plan.name, moves, plan.reasons))
    return results


def _loop(source, size, work, budget, observe):
    original = _Trial("authored", {})
    _render(source, size, work / "initial", [original])
    trials = [original]
    if not observe and budget > 1:
        local = [] if original.auto else repairs(original.scene, original.evidence, original.moves)
        reserve = 1 if budget >= 4 else 0
        first = [_Trial("local", local[0][0], local[0][1])] if local else []
        if local and any(original.faults) and budget >= 4:
            urgent = repairs(
                original.scene,
                {"issues": [i for i in original.evidence["issues"] if i["kind"] in HARD]},
                original.moves,
            )
            if urgent and urgent[0][0] != local[0][0]:
                first.append(_Trial("essential", urgent[0][0], urgent[0][1]))
        first += _variants(original.scene, budget - 1 - len(first) - reserve)
        _render(source, size, work / "search", first)
        trials += first
        if len(trials) < budget:
            # A second correction is always relative to the original DOM. Never
            # accumulate CSS scaling across several render or editing cycles.
            later = []
            ranked = sorted(trials, key=lambda t: (bool(t.auto), t.faults, -t.evidence["score"]))
            for t in ranked:
                if t.auto:
                    continue
                for patch, why in repairs(t.scene, t.evidence, t.moves):
                    if patch and not any(patch == s.moves for s in trials + later):
                        later.append(
                            _Trial("repair-" + t.name + "-" + str(len(later) + 1), patch, why)
                        )
                    if len(later) + len(trials) >= budget:
                        break
                if len(later) + len(trials) >= budget:
                    break
            _render(source, size, work / "repair", later)
            trials += later
    return trials


def _publish(source, output, staged, trials, observe):
    original = trials[0]
    winner, short, why = select(trials)
    if observe:
        winner, short, why = original, [original], "observe"
    status = "needs_review" if any(winner.faults) or winner.auto else "verified"
    if original.auto and winner is original:
        status = "needs_review"
    staged.mkdir()
    (staged / "source.html").write_text(source, encoding="utf-8")
    choices = []
    for i, candidate in enumerate(short):
        stem = "index" if not i else f"alternative-{i}"
        shutil.copyfile(candidate.path.with_suffix(".html"), staged / f"{stem}.html")
        shutil.copyfile(candidate.path.with_suffix(".png"), staged / f"{stem}.png")
        choices.append({"name": candidate.name, "html": stem + ".html", "preview": stem + ".png"})
    shutil.copyfile(original.path.with_suffix(".png"), staged / "authored.png")
    receipt = {
        "schema": "miyu.quality/1",
        "status": status,
        "selected": winner.name,
        "reason": why,
        "width": original.scene.width,
        "height": original.scene.height,
        "alternatives": choices,
        "source_sha256": sha256(source.encode()).hexdigest(),
        "candidates": [t.export() for t in trials],
    }
    (staged / "report.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, allow_nan=False)
    )
    (staged / "experience.json").write_text(
        json.dumps(experience(receipt), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    output.mkdir(mode=0o700)
    # Publish index last. No replacement of an existing destination.
    for f in sorted(staged.iterdir(), key=lambda p: p.name == "index.html"):
        os.link(f, output / f.name)
    return {
        "html": str(output / "index.html"),
        "preview": str(output / "index.png"),
        "report": str(output / "report.json"),
        "status": status,
        "selected": winner.name,
        "candidates": len(trials),
        "alternatives": len(short),
    }


def optimize_surface(content, output: Path, *, size=None, budget=8, observe=False):
    """Review a static HTML surface or a structured intent, locally, in a new directory.

    Existing external HTML is for trusted local hosts only. Model API responses
    should use the restricted JSON contract. No generated JavaScript is run.
    """
    output = Path(output)
    if output.is_symlink() or output.exists():
        raise FileExistsError("不覆盖已有目录")
    if type(budget) is not int or not 1 <= budget <= 16:
        raise ValueError("每页允许 1 到 16 次渲染")
    if isinstance(content, str) and content.lstrip().startswith("<"):
        source = content
        size = _size((1280, 720) if size is None else size)
    else:
        if isinstance(content, str) and len(content.encode()) > 524288:
            raise ValueError("结构化输入过大")
        design = normalize_design(content)
        actual = (design["width"], design["height"])
        if size is not None and _size(size) != actual:
            raise ValueError("画幅与结构化输入不符")
        size = actual
        source = render_design(design)
    if len(source.encode()) > 2_000_000:
        raise ValueError("平面输入过大")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp).resolve()
        trials = _loop(source, size, work, budget, observe)
        return _publish(source, output, work / "deliver", trials, observe)
