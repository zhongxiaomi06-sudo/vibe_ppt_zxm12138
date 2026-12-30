"""Offline review of four sealed first submissions per design brief."""

import argparse
import json
import math
import re
import time
from hashlib import sha256
from pathlib import Path
from secrets import SystemRandom

from PIL import Image, ImageDraw, ImageFont

from miyu.quality_surface import optimize_surface

if __package__:
    from .collect import HERE, submission
else:
    from collect import HERE, submission

_ARMS = {"A": "Kimi Code", "B": "Kimi Code", "C": "Codex", "D": "Codex"}
_TREATED = ("B", "D")
_COMMON = ("prompt.txt", "tool.txt", "transport.py")
_FILES = (
    *_COMMON,
    "agent.md",
    "raw.html",
    "site/index.html",
    "run.json",
    "usage.json",
    "calls.jsonl",
)
_BUDGET = 8


def _digest(data):
    return sha256(data).hexdigest()


def _read(path):
    if path.is_symlink():
        raise ValueError("拒绝通过符号链接读取实验输入")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError("输入须为普通文件")
    return path.read_bytes()


def _check_inputs(key, arm, expected, profiles, row):
    """A conflicting input invalidates the comparison. Missing evidence leaves one hole."""
    run = row["run"]
    hashes = row["sha256"]
    label = f"{key}/{arm}"
    for name, value in expected.items():
        if name in hashes and hashes[name] != value:
            raise ValueError(f"{label} 的 {name} 与指定任务不一致，拒绝比较")
    if not isinstance(run, dict):
        return
    kimi = arm in "AB"
    program = "Kimi Code" if kimi else "Codex CLI"
    for field, value in (
        ("program", program),
        ("arm", arm),
        ("prompt_sha256", expected["prompt.txt"]),
    ):
        if field in run and run[field] != value:
            raise ValueError(f"{label} 的 {field} 不符，拒绝比较")
    usage = run.get("usage")
    if isinstance(usage, dict) and usage.get("status") == "unexpected prompt":
        raise ValueError(f"{label} 的实际提示记录与收集输入不符")
    inputs = run.get("inputs")
    required = {*_COMMON, "agent.md"} if kimi else set(_COMMON)
    if "inputs" in run:
        if not isinstance(inputs, dict) or set(inputs) - required:
            raise ValueError(f"{label} 记录了非实验输入")
        for name, digest in inputs.items():
            if name in hashes and hashes[name] != digest:
                raise ValueError(f"{label} 的 {name} 与收集记录不一致")
    if row["status"] != "ready":
        return
    settings = ("model", "version") if kimi else ("model", "version", "effort")
    if (
        not inputs
        or not required <= inputs.keys()
        or not required <= hashes.keys()
        or not all(run.get(field) for field in ("program", "arm", "prompt_sha256"))
        or not all(isinstance(run.get(field), str) and run[field].strip() for field in settings)
    ):
        row["status"] = "missing_inputs"
        return
    # Compare the two independent runs under each provider, and their shared transport.
    profile = {field: run[field] for field in settings}
    if kimi:
        profile["agent.md"] = hashes["agent.md"]
    if kimi and isinstance(usage, dict) and usage.get("status") == "observed":
        models = usage.get("models")
        if models and profiles.setdefault("observed_models", models) != models:
            raise ValueError(f"{label} 的实际模型记录不同，拒绝比较")
    if (
        profiles.setdefault(program, profile) != profile
        or profiles.setdefault("transport.py", hashes["transport.py"]) != hashes["transport.py"]
    ):
        raise ValueError(f"{label} 的模型、版本或工具配置不同，拒绝比较")


def _preflight(cases, root, out):
    """Read each file once before rendering, so a resumed run cannot change the review."""
    if not root.is_dir() or root.is_symlink():
        raise ValueError("必须提供已有的实验目录")
    if out.is_symlink() or out.exists():
        raise FileExistsError("请指定未使用的输出目录")
    cells, profiles = {}, {}
    for case in cases:
        key = case["id"]
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", key) or key in cells:
            raise ValueError("任务 ID 必须唯一并适合用作目录名")
        w, h = case["width"], case["height"]
        if not all(type(v) is int and 128 <= v <= 4096 for v in (w, h)) or w * h > 8_500_000:
            raise ValueError("画幅与质量引擎的范围不符")
        if not isinstance(case["brief"], str) or not case["brief"].strip():
            raise ValueError("缺少任务说明")
        folder = root / key
        if folder.is_symlink() or out.resolve().is_relative_to(folder.resolve()):
            raise ValueError("原稿和输出路径必须分离")
        prompt, tool = submission(case)
        expected = {"prompt.txt": _digest(prompt.encode()), "tool.txt": _digest(tool.encode())}
        cells[key] = {}
        for arm in _ARMS:
            directory = folder / arm
            if directory.is_symlink() or (directory / "site").is_symlink():
                raise ValueError("拒绝重定向实验单元")
            files = {name: _read(directory / name) for name in _FILES}
            row = _record(directory, arm, files)
            _check_inputs(key, arm, expected, profiles, row)
            cells[key][arm] = row, files
    return cells


def _metadata(raw):
    if raw is None:
        return None, "missing"
    try:
        result = json.loads(raw.decode("utf-8"))
        json.dumps(result, allow_nan=False, ensure_ascii=False).encode()
        return result, "present"
    except (ValueError, RecursionError, OverflowError):
        return None, "invalid"


def _record(folder, arm, files):
    hashes = {name: _digest(raw) for name, raw in files.items() if raw is not None}
    run, run_state = _metadata(files["run.json"])
    usage, usage_state = _metadata(files["usage.json"])
    if usage_state == "present" and not isinstance(usage, list):
        usage_state = "invalid"
    row = {
        "author": _ARMS[arm],
        "observe": arm not in _TREATED,
        "sha256": hashes,
        "run": run,
        "seconds": run.get("seconds", run.get("elapsed_s")) if isinstance(run, dict) else None,
        "usage": usage,
        "usage_state": usage_state,
        "review_seconds": None,
    }
    if not folder.is_dir():
        return dict(row, status="missing_arm")
    if not isinstance(run, dict):
        return dict(row, status="missing_run" if run_state == "missing" else "invalid_run")
    if "ok" not in run or run.get("exit") == 124:
        return dict(row, status="interrupted")
    if type(run["ok"]) is not bool:
        return dict(row, status="invalid_run")
    if not run["ok"] or type(run.get("exit")) is not int or run["exit"] != 0:
        return dict(row, status="generation_failed")
    if not (files["prompt.txt"] or b"").strip():
        return dict(row, status="missing_prompt")
    raw = files["raw.html"]
    if not raw or not raw.strip():
        return dict(row, status="missing_draft")
    if run.get("sealed") is not True or files["site/index.html"] is None:
        return dict(row, status="unsealed")
    if files["site/index.html"] != raw:
        return dict(row, status="seal_mismatch")
    if run.get("html_sha256") != hashes["raw.html"]:
        return dict(row, status="hash_mismatch", field="html_sha256")
    try:
        source = raw.decode("utf-8")
    except UnicodeError:
        return dict(row, status="invalid_encoding")
    if not source.lstrip().startswith("<"):
        return dict(row, status="invalid_html")
    return dict(row, status="ready")


def _snapshot(cells, out):
    for key, arms in cells.items():
        for arm, (row, files) in arms.items():
            folder = out / "private" / key / arm / "input"
            folder.mkdir(parents=True)
            row["input_dir"] = folder.relative_to(out).as_posix()
            for name, raw in files.items():
                if raw is not None:
                    # Preserve even partial drafts and collector code as inert data.
                    target = name + ".txt" if name.endswith((".html", ".py")) else name
                    path = folder / target
                    path.parent.mkdir(exist_ok=True)
                    path.write_bytes(raw)


def _render(row, files, out, size):
    if row["status"] != "ready":
        return row
    private = (out / row["input_dir"]).parent
    source = files["raw.html"].decode("utf-8")
    observed = row["observe"]
    proof = private / "proof"
    start = time.perf_counter()
    try:
        optimize_surface(source, proof, size=size, budget=_BUDGET, observe=observed)
    except Exception as exc:  # noqa: BLE001 - isolate host errors per arm and retain evidence
        # Record a failed cell. No new model call, fallback design or second render.
        return dict(
            row,
            status="render_failed",
            error_type=type(exc).__name__,
            review_seconds=time.perf_counter() - start,
        )
    row["review_seconds"] = time.perf_counter() - start
    report = proof / "report.json"
    row["report"] = report.relative_to(out).as_posix()
    try:
        receipt = json.loads(report.read_bytes())
        if receipt["source_sha256"] != row["sha256"]["raw.html"]:
            return dict(row, status="source_mismatch")
        candidates = {c["name"]: c["sha256"] for c in receipt["candidates"]}
        if (
            receipt["schema"] != "miyu.quality/1"
            or (receipt["width"], receipt["height"]) != size
            or receipt["status"] not in ("verified", "needs_review")
            or not 1 <= len(receipt["candidates"]) <= _BUDGET
            or (receipt["reason"] == "observe") != observed
        ):
            return dict(row, status="invalid_proof")
        pictures = {}
        for name in ("authored", "index"):
            path = proof / f"{name}.png"
            with Image.open(path) as img:
                if img.size != size or img.format != "PNG":
                    raise ValueError("非预期画幅")
                img.load()
            pictures[name] = {
                "file": path.relative_to(out).as_posix(),
                "sha256": _digest(path.read_bytes()),
            }
            winner = "authored" if name == "authored" else receipt["selected"]
            if candidates[winner] != pictures[name]["sha256"]:
                return dict(row, status="invalid_proof")
        changed = pictures["authored"]["sha256"] != pictures["index"]["sha256"]
        if observed and (
            changed or receipt["selected"] != "authored" or len(receipt["candidates"]) != 1
        ):
            return dict(row, status="observation_changed")
        return dict(
            row,
            status=receipt["status"],
            selected=receipt["selected"],
            changed=changed,
            pictures=pictures,
            report_sha256=_digest(report.read_bytes()),
        )
    except (KeyError, TypeError, ValueError, OSError, Image.DecompressionBombError):
        return dict(row, status="invalid_proof")


def _sheet(out, key, size, name, arms, rows, shuffle):
    """Anonymous contact sheet, numbered in reading order. Never draw on the work."""
    shuffle(arms)
    ratio = min(1, 1080 / max(size))
    w, h = (round(v * ratio) for v in size)
    gutter, heading = 24, 48
    pitch = w + gutter, h + heading + gutter
    width = pitch[0] * 2 + gutter
    banner = 38
    height = pitch[1] * math.ceil(len(arms) / 2) + gutter + banner
    board = Image.new("RGB", (width, height), "#e8e9eb")
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default(size=21)
    kind = "independent" if name == "independent" else "same_draft"
    heading_text = "Independent drafts" if kind == "independent" else "Same draft"
    draw.text(
        (width // 2, gutter),
        heading_text,
        anchor="mt",
        fill="#18202b",
        font=ImageFont.load_default(size=min(21, width // 11)),
    )
    slots = []
    for i, (arm, variant) in enumerate(arms):
        x, y = gutter + (i % 2) * pitch[0], gutter + banner + (i // 2) * pitch[1]
        draw.text((x, y + 8), f"{i + 1:02}", fill="#18202b", font=font)
        y += heading
        pic = rows[arm].get("pictures", {}).get(variant)
        if pic:
            with Image.open(out / pic["file"]) as source:
                tile = source.convert("RGB")
                tile.thumbnail((w, h), Image.Resampling.LANCZOS)
                board.paste(tile, (x + (w - tile.width) // 2, y + (h - tile.height) // 2))
        else:
            draw.rectangle((x, y, x + w - 1, y + h - 1), fill="#f3f4f6")
            draw.text((x + w // 2, y + h // 2), "N/A", anchor="mm", font=font, fill="#56606b")
        slots.append({"slot": i + 1, "arm": arm, "variant": variant, "available": bool(pic)})
    file = out / "blind" / key / f"{name}.png"
    file.parent.mkdir(parents=True, exist_ok=True)
    board.save(file)
    return {
        "kind": kind,
        "complete": all(slot["available"] for slot in slots),
        "file": file.relative_to(out).as_posix(),
        "sha256": _digest(file.read_bytes()),
        "slots": slots,
    }


def review(cases, root: Path, out: Path):
    """Review saved runs once and return the private key. Share only the blind images."""
    cases = list(cases)
    if not cases:
        raise ValueError("缺少设计任务")
    root, out = Path(root), Path(out)
    cells = _preflight(cases, root, out)
    out.mkdir(mode=0o700, parents=True)
    _snapshot(cells, out)
    shuffle = SystemRandom().shuffle
    manifest = {
        "schema": "miyu.remote-review/1",
        "budget": _BUDGET,
        "expected": len(cases) * 4,
        "available": 0,
        "cases": [],
    }
    for case in cases:
        key = case["id"]
        size = case["width"], case["height"]
        rows = {arm: _render(*cells[key][arm], out, size) for arm in _ARMS}
        manifest["available"] += sum("pictures" in row for row in rows.values())
        independent = [(arm, "index" if arm in _TREATED else "authored") for arm in _ARMS]
        sheets = [_sheet(out, key, size, "independent", independent, rows, shuffle)]
        treated = list(_TREATED)
        shuffle(treated)
        for i, arm in enumerate(treated, 1):
            pair = [(arm, "authored"), (arm, "index")]
            sheets.append(_sheet(out, key, size, f"pair-{i}", pair, rows, shuffle))
        manifest["cases"].append(
            {
                "id": key,
                "width": size[0],
                "height": size[1],
                "brief": case["brief"],
                "source": case.get("source"),
                "arms": rows,
                "sheets": sheets,
            }
        )
    with (out / "manifest.json").open("x", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2, allow_nan=False)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线生成匿名比较图与私有证据，不调用模型")
    parser.add_argument("root", type=Path, help="包含题目子目录的收集根目录")
    parser.add_argument("out", type=Path, help="未占用的输出目录")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cases", type=Path, default=HERE / "cases.json", help="收集时的任务清单")
    group.add_argument("--commissions", action="store_true", help="使用 commissions.json")
    args = parser.parse_args(argv)
    path = HERE / "commissions.json" if args.commissions else args.cases
    try:
        result = review(json.loads(path.read_bytes()), args.root, args.out)
    except (KeyError, TypeError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        f"可查看 {result['available']}/{result['expected']}，仅分享 {args.out / 'blind'} 内的 PNG"
    )
    return int(result["available"] != result["expected"])


if __name__ == "__main__":
    raise SystemExit(main())
