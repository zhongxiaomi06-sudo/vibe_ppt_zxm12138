"""Frozen synthetic surfaces. No model, human edits, selection, retries or external resources."""

import argparse
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import combinations
from pathlib import Path

from lxml.html import fromstring
from PIL import Image, ImageDraw

from miyu.quality_input import render_design
from miyu.quality_surface import optimize_surface

BUDGET = 8
SIZES = ((1280, 720), (900, 1200), (960, 960), (720, 1280), (1440, 600), (960, 720))


def _briefs():
    """Content, semantic roles and groups only. Numerical examples are synthetic."""
    yield (
        "reading-zh",
        [
            ("title", "在校园里记录一次雨后的声音变化"),
            (
                "body",
                "选择两条长度相近的路线，分别穿过梧桐树下的长廊和靠近操场的空地。请在同一时段出发，记录耳边持续出现的声音和偶尔经过的声音。返回教室后把两条记录并排放好，标出两处相同的声源，再写下一处只有其中一条路才能听见的细节。不要急着判断哪一条路更安静，先核对风向、行人数量和录音设备的位置。",
            ),
            ("source", "写作练习 · 虚构场景"),
        ],
    )
    yield (
        "reading-en",
        [
            ("title", "What gets lost between field notes and the final map?"),
            (
                "body",
                "Compare a notebook entry with the same location on the printed map. List the details that survived, the names that were shortened and the observations that disappeared. Before deciding whether the map is reliable, ask who was expected to use it and what questions it was supposed to answer. Keep a copy of the original description and mark every difference you can explain from the two documents alone.",
            ),
            ("meta", "Class exercise / 15 minutes"),
        ],
    )
    yield (
        "steps-zh",
        [
            ("title", "借用一台录音机"),
            ("step", "登记设备编号"),
            ("step", "确认电量"),
            ("step", "试听一段录音"),
            ("step", "导出文件"),
            ("step", "归还并签字"),
        ],
    )
    yield (
        "steps-en",
        [
            ("title", "Prepare a paper proof"),
            ("step", "Choose the final page size"),
            ("step", "Check the type at actual size"),
            ("step", "Print one sheet"),
            ("step", "Mark corrections"),
        ],
    )
    yield (
        "metrics-zh",
        [
            ("title", "小组阅读记录"),
            ("metric", "24 本", "books"),
            ("label", "借出图书", "books"),
            ("metric", "17 人", "members"),
            ("label", "到场人数", "members"),
            ("metric", "3 场", "events"),
            ("label", "共读活动", "events"),
            ("source", "合成示例"),
        ],
    )
    yield (
        "metrics-en",
        [
            ("title", "Studio capacity"),
            ("metric", "78%", "seats"),
            ("label", "Desks in use", "seats"),
            ("metric", "4.5 h", "time"),
            ("label", "Median stay", "time"),
            ("source", "Simulated figures"),
        ],
    )
    yield (
        "groups-zh",
        [
            ("title", "两种观看方式"),
            ("label", "定点观察", "a"),
            ("body", "同一位置，记录光影变化。", "a"),
            ("label", "移动观察", "b"),
            ("body", "沿河步行，比较两岸的色彩。", "b"),
        ],
    )
    yield (
        "groups-en",
        [
            ("title", "Workshop rooms"),
            ("label", "Room A", "a"),
            ("body", "Paper and ink", "a"),
            ("label", "Room B", "b"),
            ("body", "Binding and thread", "b"),
            ("label", "Room C", "c"),
            ("body", "Open studio", "c"),
        ],
    )
    yield (
        "bilingual",
        [
            ("title", "Letters from the Sea\n海边来信"),
            ("subtitle", "A bilingual reading"),
            ("meta", "周五 19:00 · 主阅览室"),
            ("body", "请带一封愿意分享的信。"),
        ],
    )
    yield (
        "punctuation",
        [
            ("title", "A & B < C?"),
            ("subtitle", "字符串与表达式"),
            ("body", '输入 "ready" 与 <section>。\n保留空格  &  换行。'),
            ("source", "示范数据"),
        ],
    )
    yield (
        "ledger",
        [
            ("title", "工作室耗材清点"),
            ("metric", "1,204.50 元", "m"),
            ("label", "本月支出", "m"),
            ("body", "不含预订中的耗材。"),
            ("source", "示例账本，金额为虚构数据"),
        ],
    )
    yield (
        "release",
        [
            ("title", "Release checklist"),
            ("subtitle", "v0.8.0 / dry run"),
            ("step", "Freeze public interfaces"),
            ("step", "Rebuild the examples"),
            ("step", "Compare the generated files"),
            ("step", "Record known limitations"),
            ("source", "Practice project"),
        ],
    )
    yield (
        "quote",
        [
            ("title", "慢一点，才看得见一棵树的四季。"),
            ("meta", "自然观察课"),
            ("label", "课堂练笔"),
        ],
    )
    yield (
        "pairs",
        [
            ("title", "Responses by channel"),
            ("metric", "1,205", "m"),
            ("label", "Email", "m"),
            ("metric", "885", "n"),
            ("label", "Chat", "n"),
            ("metric", "94", "o"),
            ("label", "Phone", "o"),
            ("source", "Training sample"),
        ],
    )
    yield (
        "agenda",
        [
            ("title", "编辑部开放日"),
            ("meta", "09:30", "a"),
            ("body", "看一张报纸怎样完成校对", "a"),
            ("meta", "11:00", "b"),
            ("body", "在排字桌前拼出自己的标题", "b"),
            ("meta", "14:00", "c"),
            ("body", "讲述一个本地故事", "c"),
        ],
    )
    yield (
        "glossary",
        [
            ("title", "Printing terms"),
            ("label", "Bleed", "a"),
            ("body", "Image past the trim edge", "a"),
            ("label", "Gutter", "b"),
            ("body", "Space between facing pages", "b"),
        ],
    )
    yield (
        "class",
        [
            ("title", "用一页纸解释一张照片"),
            ("subtitle", "先描述，再解释"),
            ("body", "写出画面里确实出现的物体。\n单独记录你根据画面做出的推测。"),
            ("meta", "个人练习 · 五分钟"),
        ],
    )
    yield (
        "summary",
        [
            ("title", "A shorter queue"),
            ("metric", "12 min", "a"),
            ("label", "Median wait this week", "a"),
            ("body", "The previous week was 16 minutes. The cause is unknown."),
            ("source", "Illustrative figures"),
        ],
    )
    yield (
        "product",
        [
            ("title", "离线词典"),
            ("body", "收藏陌生的词，按遇见它们的时间回看。"),
            ("step", "输入词语"),
            ("step", "摘录例句"),
            ("step", "加入复习清单"),
        ],
    )
    yield (
        "long-key",
        [
            ("title", "Build artifacts"),
            ("body", "ExampleBundle_20261219_release_candidate_preview_uncompressed.json"),
            ("source", "Synthetic file name"),
        ],
    )
    yield (
        "library",
        [
            ("title", "今天读什么"),
            ("subtitle", "交换一本旧书"),
            ("body", "在书里夹一张小纸条，留给下一位读者。"),
            ("meta", "图书角 · 周四下午"),
        ],
    )
    yield (
        "field",
        [
            ("title", "Before the first interview"),
            ("step", "Check the recording device"),
            ("step", "Ask for permission"),
            ("step", "Confirm how names will be shown"),
            ("step", "Agree on a stopping time"),
        ],
    )
    yield (
        "stages",
        [
            ("title", "从草图到印刷"),
            ("step", "第一轮", "a"),
            ("body", "只检查信息是否齐全", "a"),
            ("step", "第二轮", "b"),
            ("body", "调整文字大小和留白", "b"),
            ("step", "第三轮", "c"),
            ("body", "核对纸张上的颜色", "c"),
        ],
    )
    yield (
        "units",
        [
            ("title", "A tiny archive"),
            ("metric", "640 MB", "a"),
            ("label", "Original scans", "a"),
            ("metric", "48 MB", "b"),
            ("label", "Reading copies", "b"),
            ("source", "Synthetic example / 01"),
        ],
    )


def cases():
    base = {}
    for i, (name, items) in enumerate(_briefs()):
        width, height = SIZES[i % len(SIZES)]
        nodes = []
        for j, (role, text, *group) in enumerate(items):
            node = {"id": f"u{j}", "role": role, "text": text}
            if group:
                node["group"] = group[0]
            nodes.append(node)
        base[name] = {"width": width, "height": height, "nodes": nodes}
        yield name, "base", base[name]
    for name, width, height in (
        ("reading-en", 1280, 720),
        ("steps-zh", 720, 1280),
        ("metrics-zh", 900, 1200),
    ):
        design = {**base[name], "width": width, "height": height}
        yield name + "-transfer", "transfer", design
        yield name + "-locked", "locked", design


# Only the host may lock a region. The user-facing JSON contains no coordinates or locks.
STAMP = '<div id="stamp" data-role="meta" data-lock="" style="position:absolute;left:28px;top:28px;width:96px;height:32px;font-size:20px">DEMO</div>'


def _markup(design, locked):
    raw = render_design(design)
    return raw.replace("</main>", STAMP + "</main>") if locked else raw


def _markup_state(source):
    (main,) = fromstring(source).xpath("//main")
    content = [
        (n.get("id"), n.get("data-role"), n.get("data-group"), n.text_content()) for n in main
    ]
    locks = [(n.get("id"), n.get("style")) for n in main if "data-lock" in n.attrib]
    return content, locks, any("data-auto" in n.attrib for n in main)


def _save(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


def assess(job):
    root, name, kind, design = job
    folder = root / name
    folder.mkdir()
    _save(folder / "input.json", design)
    source = _markup(design, kind == "locked")
    start = time.perf_counter()
    row = {
        "id": name,
        "kind": kind,
        "size": [design["width"], design["height"]],
        "deliverable": False,
        "structures": 0,
        "text_ok": False,
        "lock_ok": None,
    }
    try:
        optimize_surface(
            source if kind == "locked" else design,
            folder / "proof",
            size=tuple(row["size"]),
            budget=BUDGET,
        )
        proof = folder / "proof"
        report = json.loads((proof / "report.json").read_bytes())
        if report["source_sha256"] != sha256(source.encode()).hexdigest():
            raise ValueError("source mismatch")
        candidates = {c["name"]: c for c in report["candidates"]}
        expected, locks, _ = _markup_state(source)
        variants = []
        for choice in report["alternatives"]:
            item = candidates[choice["name"]]
            actual, lock_out, automatic = _markup_state((proof / choice["html"]).read_text())
            png = sha256((proof / choice["preview"]).read_bytes()).hexdigest()
            variants.append(
                {
                    "name": choice["name"],
                    "text_ok": expected == actual,
                    "lock_ok": locks == lock_out,
                    "resolved": not automatic,
                    "structure": item["structure"],
                    "hard": {k: v for k, v in item["hard"].items() if v},
                    "png_ok": png == item["sha256"],
                }
            )
        selected = variants[0]
        if selected["name"] != report["selected"]:
            raise ValueError("selection mismatch")
        valid = [
            v
            for v in variants
            if v["text_ok"] and v["lock_ok"] and v["png_ok"] and v["resolved"] and not v["hard"]
        ]
        row.update(
            status=report["status"],
            reason=report["reason"],
            text_ok=selected["text_ok"],
            lock_ok=selected["lock_ok"] if locks else None,
            deliverable=report["status"] == "verified" and selected in valid,
            structures=len({v["structure"] for v in valid}),
            variants=variants,
            trials=len(candidates),
            preview=f"{name}/proof/index.png",
        )
        if not row["deliverable"]:
            row["failed_trials"] = [
                {"name": c["name"], "hard": {k: v for k, v in c["hard"].items() if v}}
                for c in report["candidates"][1:]
            ]
    except Exception as exc:  # noqa: BLE001 - retain each failed trial in the denominator
        row.update(status="error", reason=type(exc).__name__, detail=str(exc)[:240])
    row["seconds"] = round(time.perf_counter() - start, 3)
    _save(folder / "result.json", row)
    print(name, row["status"], row["structures"], flush=True)
    return row


def metrics(rows):
    total = len(rows)
    locks = [r for r in rows if r["kind"] == "locked"]

    def rate(key):
        n = sum(r[key] for r in rows)
        return {"count": n, "total": total, "percent": round(100 * n / total, 2)}

    return {
        "delivery": rate("deliverable"),
        "text_and_order": rate("text_ok"),
        "structures": dict(sorted(Counter(r["structures"] for r in rows).items())),
        "multiple": sum(r["structures"] >= 2 for r in rows),
        "locks_preserved": sum(r["lock_ok"] is True for r in locks),
        "locks": len(locks),
        "failures": dict(Counter(r["reason"] for r in rows if not r["deliverable"])),
    }


def _inspect_markup(html, nodes):
    """Independently compare the exported DOM to the original JSON, including CSS whitespace."""
    (main,) = fromstring(html).xpath("//main")
    content = [
        (e.get("id"), e.get("data-role"), e.get("data-group"), e.text_content())
        for e in main
        if e.get("id") != "stamp"
    ]
    expected = [(n["id"], n["role"], n.get("group"), n["text"]) for n in nodes]
    collapsed = []
    for e in main:
        text = e.text_content()
        if "\n" not in text and "  " not in text:
            continue
        # All fixtures use inline styles without external stylesheets. This is not an
        # approximation of the CSS cascade on arbitrary model-generated HTML.
        match = re.search(r"white-space:\s*([-a-z]+)", e.get("style", ""))
        mode = match.group(1) if match else "normal"
        if mode not in {"pre", "pre-wrap", "break-spaces"} and not (
            mode == "pre-line" and "  " not in text
        ):
            collapsed.append(e.get("id"))
    return content == expected, collapsed


def audit(root):
    """Add independent checks to frozen results without producing or editing candidates."""
    jobs = json.loads((root / "suite.json").read_bytes())
    rows = {r["id"]: r for r in json.loads((root / "results.json").read_bytes())}
    details = {}
    warnings = Counter()
    for name, _, design in jobs:
        row = rows[name]
        if "preview" not in row:
            details[name] = {"status": row["status"], "ok": False, "text": False, "variants": []}
            continue
        folder = root / name / "proof"
        report = json.loads((folder / "report.json").read_bytes())
        by_name = {c["name"]: c for c in report["candidates"]}
        flags = sorted({i["kind"] for i in by_name[report["selected"]]["issues"]})
        warnings.update(flags)
        variants = []
        for v in report["alternatives"]:
            same, collapsed = _inspect_markup((folder / v["html"]).read_text(), design["nodes"])
            variants.append({"file": v["html"], "text": same, "collapsed": collapsed})
        selected = variants[0]
        axes = [by_name[v["name"]]["structure"] for v in report["alternatives"]]
        distances = [
            sum(x != y for x, y in zip(a, b, strict=True)) / max(1, len(a))
            for a, b in combinations(axes, 2)
        ]
        details[name] = {
            "ok": row["deliverable"] and selected["text"] and not selected["collapsed"],
            "text": selected["text"],
            "flags": flags,
            "min_axis_difference": min(distances, default=0),
            "variants": variants,
        }
    checks = list(details.values())
    variants = [v for d in checks for v in d["variants"]]
    result = {
        "cases": len(checks),
        "strict_delivery": sum(d["ok"] for d in checks),
        "failed": [k for k, d in details.items() if not d["ok"]],
        "source_text_and_order": sum(d["text"] for d in checks),
        "variants": len(variants),
        "variants_text_and_order": sum(v["text"] for v in variants),
        "collapsed_variants": sum(bool(v["collapsed"]) for v in variants),
        "selected_issue_pages": sum(bool(d.get("flags")) for d in checks),
        "selected_issue_counts": dict(warnings),
        "details": details,
    }
    with (root / "audit.json").open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
    return result


def overview(root, rows):
    sheet = Image.new("RGB", (1200, 240 * ((len(rows) + 3) // 4)), "#dddfe4")
    draw = ImageDraw.Draw(sheet)
    for i, r in enumerate(rows):
        x, y = i % 4 * 300, i // 4 * 240
        color = "#133f35" if r["deliverable"] else "#9a1921"
        draw.text(
            (x + 8, y + 6),
            f"{r['id']} / {r['status']} / {r['structures']}",
            fill=color,
            font_size=13,
        )
        if r.get("preview"):
            with Image.open(root / r["preview"]) as im:
                im.thumbnail((284, 197), Image.Resampling.LANCZOS)
                sheet.paste(im, (x + (300 - im.width) // 2, y + 28 + (197 - im.height) // 2))
    sheet.save(root / "overview.png")


def main(root, workers):
    if workers not in (1, 2):
        raise ValueError("并发上限为 2")
    root.mkdir(parents=True, mode=0o700)
    jobs = list(cases())
    _save(root / "suite.json", jobs)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(assess, [(root, *job) for job in jobs]))
    summary = {
        "schema": "miyu.synthetic-batch/1",
        "budget": BUDGET,
        "workers": workers,
        "all": metrics(rows),
        "unpositioned": metrics([r for r in rows if r["kind"] != "locked"]),
        **{k: metrics([r for r in rows if r["kind"] == k]) for k in ("base", "transfer", "locked")},
        "failed": [r["id"] for r in rows if not r["deliverable"]],
    }
    _save(root / "summary.json", summary)
    _save(root / "results.json", rows)
    checks = audit(root)
    overview(root, rows)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Strict delivery failures:", checks["failed"])
    return int(bool(checks["failed"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="Unused local output directory")
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    raise SystemExit(main(args.out, args.workers))
