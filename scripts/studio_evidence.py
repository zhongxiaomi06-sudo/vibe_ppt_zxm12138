"""Replay local inference records, measure real office-rendered pages and exercise edits."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from time import monotonic

from audit import audit

from miyu import Deck, Project, export_pptx, preview
from miyu.composition import explain
from miyu.critique import compare, critique

CASES = ("science", "business", "code", "week")


def save(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


def examine(deck, folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    pptx = export_pptx(deck, folder / (name + ".pptx"))
    elapsed = monotonic() - start
    pdf = preview(pptx)
    report = critique(pdf, pptx)
    native = audit(pptx, pdf)
    report.update(native=native, seconds_export=round(elapsed, 3), plans=explain(deck))
    report["hashes"] = {f.name: sha256(f.read_bytes()).hexdigest() for f in (pptx, pdf)}
    save(folder / (name + ".review.json"), report)
    print(
        name,
        len(report["pages"]),
        [r["candidates"][0]["name"] for r in report["plans"]],
        report["errors"] + native["errors"],
        report["warnings"] + native["warnings"],
        flush=True,
    )
    if not (report["ok"] and native["ok"]):
        raise RuntimeError(f"检查失败 {name}")
    return report


def repeat(root, delivery, name, n):
    def one(i):
        folder = root / ("content" if i == 1 else "content" + str(i))
        deck = Deck.model_validate_json((folder / (name + ".json")).read_bytes())
        time = json.loads((folder / (name + ".time.json")).read_text())
        return deck, time

    deck, time = one(1)
    first = examine(deck, delivery, name)
    project = delivery / (name + ".miyu")
    Project.create(project, deck)
    if Project.open(project).deck != deck:
        raise RuntimeError("重开失败")
    traces = []
    for i in range(2, n + 1):
        another, elapsed = one(i)
        report = examine(another, delivery / "validation" / f"repeat{i}", name)
        traces.append(
            {
                "time": elapsed,
                "same_deck": another == deck,
                "same_pages": another.slides == deck.slides,
                "compare": compare(first, report, changed_pages=[]),
            }
        )
    item = {
        "first": time,
        "repeat": traces,
        "pages": len(first["pages"]),
        "native": {
            k: sum(r[k] for r in first["native"]["pages"])
            for k in ("text_boxes", "verified_text_boxes", "charts", "chart_points", "pictures")
        },
    }
    return item, first


def revisions(delivery, first, *, pin=False):
    path = delivery / ("locked" if pin else "validation") / "edited.miyu"
    original = Project.open(delivery / "week.miyu").deck
    if pin:
        from miyu import revise

        original = revise(original, "s3", "固定构图")
    Project.create(path, original)
    output = []
    from miyu.studio import refine

    for i, command in enumerate(
        (
            "用标题点出单独核对词语的局限",
            "正文改用重新分段后的结果",
            "换一个标题，突出下一次要检查的重点",
        ),
        1,
    ):
        project = Project.open(path)
        deck = project.deck
        trace = {}
        new = refine(deck, deck.slides[2], command, deck.direction.model, trace=trace)
        if new.slides[2] == deck.slides[2] or new.direction != original.direction:
            raise RuntimeError("未产生有效的定向修改")
        project.commit(new)
        current = Project.open(path).deck
        report = examine(current, path.parent, "edit" + str(i))
        if pin and report["plans"][2]["chosen"] != first["plans"][2]["chosen"]:
            raise RuntimeError("锁定页面换了构图")
        diff = compare(first, report, changed_pages=[3])
        if not diff["ok"]:
            raise RuntimeError("未选页面发生漂移")
        output.append(
            {
                "command": command,
                "selection": trace,
                "page": current.slides[2].model_dump(),
                "compare": diff,
            }
        )
    project = Project.open(path)
    third = project.deck
    project.undo()
    if Project.open(path).redo() != third:
        raise RuntimeError("撤回恢复失败")
    return output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--lab", type=Path, default=Path("out/v2lab"))
    cli.add_argument("--repeat", type=int, default=3)
    cli.add_argument("--edits", action="store_true", help="调用同一模型进行三次定向选句")
    args = cli.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=False)
    reviews = {}
    runs = {}
    for name in CASES:
        runs[name], reviews[name] = repeat(args.lab, root, name, args.repeat)
    covers = {
        a + "-" + b: compare(reviews[a], reviews[b])["pages"][0]["similarity"]
        for a, b in combinations(CASES, 2)
    }
    summary = {"cases": runs, "covers": covers}
    save(root / "results.json", summary)
    if args.edits:
        summary["revisions"] = revisions(root, reviews["week"])
        summary["pinned"] = revisions(root, reviews["week"], pin=True)
        save(root / "results.json", summary)


if __name__ == "__main__":
    main()
