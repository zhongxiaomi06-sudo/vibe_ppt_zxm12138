"""Replay frozen observations and separately re-solve plans. No model generation."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from miyu.creative_review import PAIRS, inspect_set
from miyu.precompose import Concept, _solve


def read(path):
    return json.loads(path.read_bytes())


def require(condition, what):
    if not condition:
        raise ValueError(f"archive mismatch: {what}")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    with path.open("x") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)


def replay(root, out):
    archive = root / "insights"
    ideas = {key: (task, texts) for key, task, texts in read(archive / "plans.json")}
    group_index = read(archive / "groups.json")["groups"]
    posts = {
        (row["task"], row["code"]): row
        for row in csv.DictReader(
            (root / "postchecks.csv").read_text(encoding="utf-8-sig").splitlines()
        )
    }
    observed = defaultdict(dict)
    for pair in csv.DictReader((archive / "pairwise.csv").read_text().splitlines()):
        index = tuple(sorted([int(pair["left"][-1]), int(pair["right"][-1])]))
        observed[int(pair["group"])][index] = pair
    results = []
    for group in group_index:
        task, arm = group["task"], group["arm"]
        assets = sorted(group["assets"], key=lambda a: a["key"])
        pictures = [(archive / a["file"]).resolve() for a in assets]
        directory = pictures[0].parents[1]
        receipt = read(directory / "receipt.json")
        folder = directory.parents[2] / receipt["input_dir"]
        source = folder / "plans.json"
        plans = read(source)
        brief = (folder / "prompt.txt").read_text()
        require(sha(folder / "prompt.txt") == receipt["prompt_hash"], "prompt")
        log = [json.loads(line) for line in (folder / "calls.jsonl").read_text().splitlines()]
        require([e["sha256"] for e in log if e["action"] == "plan"] == [sha(source)], "plan")
        mapped = {a["key"]: p["idea"] for a, p in zip(assets, plans, strict=True)}
        require(
            ideas[group["plan_name"]] == (task, [mapped[k] for k in group["plan_order"]]), "ideas"
        )
        report = read(directory / "directions.json")
        pairs = report["comparisons"]
        rows = report["directions"]
        require([tuple(p["pair"]) for p in pairs] == list(PAIRS), "pair order")
        for i, (a, png, row) in enumerate(zip(assets, pictures, rows, strict=True), 1):
            post = posts[task, a["key"]]
            require(
                a["key"] == f"{arm}{i}" and row["slot"] == i and png == directory / row["file"],
                "slot",
            )
            require(sha(png) == a["sha256"] == post["sha256"], "PNG")
            ok = row["passed"] and post["cleared"] == "True"
            require(ok == a["technical_ok"], "technical")
            row["passed"] = ok
        prior = [observed[group["u"]][p] for p in PAIRS]
        for p in prior:
            for side in ["left", "right"]:
                asset = assets[int(p[side][-1]) - 1]
                require(
                    asset["key"] == p[side] and asset["sha256"] == p[f"{side}_sha256"], "pair data"
                )
        pending = inspect_set(plans, rows, pairs, pictures, brief=brief)
        require(not pending["verified_three"], "should require reviews")
        votes = []
        for name, stage in [("plan", "plan"), ("image", "render")]:
            for judge in ("1", "2"):
                votes.append(
                    {
                        "stage": stage,
                        "reviewer": f"archive-{name}-{judge}",
                        "key": pending["keys"][stage],
                        "decisions": [p[f"{name}_judge_{judge}"] for p in prior],
                        "observations": [
                            f"pairwise.csv #{p['group']}/{p['left']}/{p['right']}/{name}_judge_{judge}"
                            for p in prior
                        ],
                    }
                )
        report = inspect_set(plans, rows, pairs, pictures, brief=brief, reviews=votes)
        for name, stage in [("plan", "plan"), ("image", "render")]:
            require(report[stage] == [p[f"{name}_consensus"] for p in prior], "judgments")
        write_json(out / f"{task}-{arm}-reviews.json", votes)
        results.append({"task": task, "arm": arm, **report})
    require(len(results) == 24, "24 groups")
    write_json(out / "replay.json", results)
    print("groups", Counter((r["arm"], r["state"]) for r in results))
    for stage in ("plan", "render"):
        print(
            stage,
            Counter(
                (s["risk"], v)
                for r in results
                for s, v in zip(r["signals"][stage], r[stage], strict=True)
            ),
        )
    print("plan D to render R", sum(len(r["became_repeat"]) for r in results))


def measure(root, out):
    index = root.parent / "research-constraint-audit/candidate-audit.csv"
    rows = []
    for row in csv.DictReader(index.read_text().splitlines()):
        if row["slot"] != "1":
            continue
        path = Path(row["source"])
        require(sha(path) == row["source_sha256"], "input")
        old = read(path)
        concepts = [
            {**{k: p[k] for k in Concept.model_fields}, "ink": p["requested_ink"]} for p in old
        ]
        options = {
            "size": old[0]["size"],
            "terms": old[0]["required"],
            "cohesive": old[0]["type"].get("policy") == "cohesive",
        }
        require(_solve(concepts, revision=3, **options) == old, "old solver")
        updated = _solve(concepts, revision=4, **options)
        for i, (before, after) in enumerate(zip(old, updated, strict=True), 1):
            x, y, w, h = before["boxes"]["art"]
            align = before["css"]["title"].rsplit("text-align:", 1)[1].split(";")[0]
            edge = x == 0 or y == 0 or x + w == before["size"][0] or y + h == before["size"][1]
            rows.append(
                {
                    "group": row["set"],
                    "task": row["brief"],
                    "model": row["model"],
                    "slot": i,
                    "before_bad": before["align"] not in ("auto", align) or before["bleed"] != edge,
                    "before_display": before["type"]["display"],
                    "before_body": before["type"]["body"],
                    "display": after["type"]["display"],
                    "body": after["type"]["body"],
                    "has_lead": bool(before["lead"]),
                    "face": before["face"],
                    "before_splits": before["word_splits"],
                    "after_splits": after["word_splits"],
                    "changed_direction": before["direction"] != after["direction"],
                    **after["intent"],
                }
            )
    require(len(rows) == 48, "48 proposals")
    write_json(out / "measured.json", rows)
    for name in ("main", "confirm"):
        part = [p for p in rows if p["group"] == name]
        print(
            name,
            len(part),
            "previous alignment / bleed conflict",
            sum(p["before_bad"] for p in part),
        )
        print("fallback", Counter(f for p in part for f in p["fallback"]))
        for k in ["before_body", "body", "before_splits", "after_splits", "changed_direction"]:
            print(k, Counter(p[k] for p in part))
        print("mono", [(p["before_display"], p["display"]) for p in part if p["face"] == "mono"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=["measure", "replay"], required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, mode=0o700)
    (measure if args.mode == "measure" else replay)(args.source, args.output)
