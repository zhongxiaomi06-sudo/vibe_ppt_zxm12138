"""Collect unfiltered blinded judgments, raw timings and additional post-study checks."""

import csv
import json
import sys
from pathlib import Path
from statistics import mean

from blind import history, paths
from evaluate import digest, load, usage

from miyu.composition_gate import copy_flags, missing_copy, required_copy

NAMES = {"B": "Kimi Code", "D": "Codex xhigh"}
LABELS = {
    "outside": "越界",
    "contrast": "对比度",
    "overflow": "溢出",
    "missing": "缺失",
    "occlusion": "遮挡",
    "collision": "碰撞",
    "incomplete_copy": "疑似断句",
    "review_copy_tail": "句尾需复核",
    "label_outside_picture": "图内字越界",
    "overlapping_labels": "图内字重叠",
    "empty_picture": "空图",
}


def write(path, entries):
    with path.open("w", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(entries[0]))
        writer.writeheader()
        writer.writerows(entries)


def compile_scores(root):
    old = history(root.parent / "v8")
    summary = []
    all_rows = []
    for task in load(root / "tasks.json"):
        case = task["id"]
        keys = load(root / f"map-{case}.json")
        ratings = load(root / f"ratings-{case}.json")
        files = paths(root, task)
        assert sorted(keys) == sorted(files) and len(ratings) == 10
        rows = {}
        for num, (code, rating) in enumerate(zip(keys, ratings, strict=True), 1):
            path = files[code]
            assert digest(path) == digest(root / "blind" / case / f"{num:02d}.png")
            quality = load(path.parent / "report.json")
            picked = next(c for c in quality["candidates"] if c["name"] == quality["selected"])
            assert digest(path) == picked["sha256"]
            issues = [LABELS.get(k, k) for k, v in picked["hard"].items() if v]
            ok = quality["status"] == "verified"
            layout = ""
            flags = []
            warnings = 0
            if len(code) > 1 and code[1] != "0":
                proof = path.parents[1]
                shot = load(proof / "directions.json")["directions"][int(code[1]) - 1]
                layout = shot["layout"]
                ok = shot["passed"]
                issues += [LABELS.get(item[0], item[0]) for item in shot["preflight"]["problems"]]
                warnings = len(shot["preflight"]["warnings"])
                source = root / load(proof / "receipt.json")["input_dir"]
                plan = load(source / "plans.json")[int(code[1]) - 1]
                flags = [LABELS[item[0]] for item in copy_flags(plan)]
                flags += [
                    "缺 " + s
                    for s in missing_copy(
                        required_copy(task["brief"]), (path.parent / "index.html").read_text()
                    )
                ]
            item = {
                "task": case,
                "code": code,
                "blind_id": num,
                "score": sum(rating[:4]),
                "fit": rating[0],
                "originality": rating[1],
                "legibility": rating[2],
                "finish": rating[3],
                "comment": rating[4],
                "layout": layout,
                "selected": quality["selected"],
                "technical": ok,
                "issues": "、".join(dict.fromkeys(issues)),
                "fine_labels": warnings,
                "poststudy": "、".join(flags),
                "cleared": ok and not flags,
                "sha256": digest(path),
            }
            rows[code] = item
            all_rows.append(item)
        for model, control in [("B", "A"), ("D", "C")]:
            receipt = load(root / "checked" / case / model / "receipt.json")
            before = rows[model + "0"]
            arm = [rows[model + x] for x in "123"]
            vals = [r["score"] for r in arm]
            clear = [r["score"] for r in arm if r["cleared"]]
            directions = load(root / "checked" / case / model / "directions.json")
            eligible = {int(r["code"][1]) for r in arm if r["cleared"]}
            pairs = [
                c for c in directions["comparisons"] if c["passed"] and set(c["pair"]) <= eligible
            ]
            usable = 3 if len(pairs) == 3 else 2 if pairs else int(bool(eligible))
            summary.append(
                {
                    "task": case,
                    "name": old[case, model]["name"],
                    "arm": model,
                    "model": NAMES[model],
                    "old": before["score"],
                    "direct": rows[control]["score"],
                    "first": vals[0],
                    "second": vals[1],
                    "third": vals[2],
                    "mean": mean(vals),
                    "best": max(vals),
                    "best_clear": max(clear, default=None),
                    "technical": receipt["count"],
                    "cleared": usable,
                    "changed_pairs": sum(c["distinct"] for c in directions["comparisons"]),
                    "min_distance": min(c["distance"] for c in directions["comparisons"]),
                }
            )
    target = root / "delivery"
    target.mkdir(exist_ok=True)
    write(target / "all-60.csv", all_rows)
    write(target / "summary.csv", summary)
    with (root / "trials.csv").open(encoding="utf-8-sig") as f:
        trials = list(csv.DictReader(f))
    failures = []
    for p in sorted((root / "engine").glob("*/*/run.json")):
        if not load(p)["ok"]:
            failures.append(
                dict(
                    task=p.parts[-3], arm=p.parts[-2], seconds=load(p)["seconds"], **usage(p.parent)
                )
            )
    if failures:
        write(target / "aborted.csv", failures)

    def avg(items, ks):
        return {k: round(mean(float(r[k]) for r in items), 2) for k in ks}

    metrics = {}
    for k in "BD":
        part = [d for d in summary if d["arm"] == k]
        metrics[k] = dict(
            **avg(part, ["old", "direct", "mean", "first", "best"]),
            multiple=sum(r["technical"] >= 2 for r in part),
            strict_multiple=sum(r["cleared"] >= 2 for r in part),
            passed=sum(r["technical"] for r in part),
            cleared=sum(r["cleared"] for r in part),
            pairs=sum(r["changed_pairs"] for r in part),
        )
    for k in "ABCD":
        selected = [r for r in trials if r["arm"] == k]
        metrics["use_" + k] = avg(selected, ["input", "cached", "output", "seconds"])
    metrics["aborted"] = {
        k: sum(float(r[k]) for r in failures) for k in ["input", "cached", "output", "seconds"]
    }
    (target / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))
    for row in summary:
        print(
            row["task"],
            row["arm"],
            *(
                row[k]
                for k in ["old", "direct", "first", "second", "third", "technical", "cleared"]
            ),
        )
    return summary, all_rows, metrics


if __name__ == "__main__":
    compile_scores(Path(sys.argv[1]))
