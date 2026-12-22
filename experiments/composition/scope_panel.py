"""Prepare shuffled, read-only evidence for two separate stages and same-panel visual ratings.

Run 'prepare' as proofs arrive. Keep the map and all other reviews private.
Rerunning verifies the frozen material. Never alter a proof to fit a review.
"""

import argparse
import secrets
import shutil
from itertools import combinations
from pathlib import Path

from collect_arms import cases, submission
from intent_replay import read, require, sha, write_json

from miyu.creative_review import PAIRS, plan_key, review_plan, review_proof
from miyu.delivery_selection import select_delivery


def source(root, task, arm):
    folder = root / "checked" / task["id"] / arm
    receipt = read(folder / "receipt.json")
    author = root / receipt["input_dir"]
    require(receipt["task"] == task["id"] and receipt["arm"] == arm, "arm")
    require((author / "prompt.txt").read_text() == submission(task)[0], "prompt")
    require(sha(author / "prompt.txt") == receipt["prompt_hash"], "prompt hash")
    return folder, author


def sheet(root, task, key):
    age, code = key.split("-")
    base = root if age == "new" else root.parent / "v10"
    folder, _ = source(base, task, code[0])
    path = folder / code[1:] / "index.png"
    report = read(path.parent / "report.json")
    candidate = next(c for c in report["candidates"] if c["name"] == report["selected"])
    require(candidate["sha256"] == sha(path), key)
    return path


def frozen(folder, file, data):
    src = folder / file
    if not src.exists():
        write_json(src, data)
    require(read(src) == data, file)


def link(src, dest):
    if not dest.exists():
        shutil.copyfile(src, dest)
    require(sha(src) == sha(dest), dest)


def order(path, keys):
    if not path.exists():
        keys = list(keys)
        secrets.SystemRandom().shuffle(keys)
        write_json(path, keys)
    stored = read(path)
    require(sorted(stored) == sorted(keys), "order")
    return stored


def prepare(root, task):
    name = task["id"]
    private = root / "index" / name
    private.mkdir(parents=True, exist_ok=True)
    folder = root / "checked" / name
    done = {a for a in "ABCD" if (folder / a / "receipt.json").exists()}
    if set("BD") <= done:
        for stage in ("plan", "render"):
            for i in (1, 2):
                label = f"{stage}{i}"
                panel = root / "blind" / label / name
                panel.mkdir(parents=True, exist_ok=True)
                frozen(panel, "brief.json", task["brief"])
                for team, arm in enumerate(order(private / f"{label}.json", "BD"), 1):
                    p, author = source(root, task, arm)
                    plans = read(author / "plans.json")
                    proof = read(p / "directions.json")
                    key = proof["creative_review"]["keys"]["plan"]
                    require(plan_key(plans, submission(task)[0]) == key, "plan material")
                    frozen(private, arm + ".json", proof["proof_key"])
                    slots = order(private / f"{label}-{team}.json", [1, 2, 3])
                    if stage == "plan":
                        frozen(panel, f"{team}.json", [plans[s - 1]["idea"] for s in slots])
                    else:
                        for j, slot in enumerate(slots, 1):
                            link(
                                sheet(root, task, "new-" + arm + str(slot)),
                                panel / f"{team}-{j}.png",
                            )
    if len(done) == 4:
        keys = [
            age + "-" + code
            for age in ("old", "new")
            for code in ("A", "B1", "B2", "B3", "C", "D1", "D2", "D3")
        ]
        panel = root / "blind" / "visual" / name
        panel.mkdir(parents=True, exist_ok=True)
        frozen(panel, "brief.json", task["brief"])
        for n, key in enumerate(order(private / "visual.json", keys), 1):
            link(sheet(root, task, key), panel / f"{n:02d}.png")


def rows(root, name, arm):
    private = root / "index" / name
    proof = read(root / "checked" / name / arm / "directions.json")
    reviews, contents = [], [[], [], []]
    for stage in ("plan", "render"):
        for i in (1, 2):
            label = f"{stage}{i}"
            team = read(private / f"{label}.json").index(arm) + 1
            slots = read(private / f"{label}-{team}.json")
            row = read(root / "ballots" / f"{label}-{name}.json")
            require(len(row) == 2, label)
            item = row[team - 1]
            require(len(item["votes"]) == len(item["why"]) == 3, "votes")
            pairs = [tuple(sorted(p)) for p in combinations(slots, 2)]
            reviews.append(
                {
                    "stage": stage,
                    "reviewer": label,
                    "key": proof["creative_review"]["keys"][stage],
                    "decisions": [item["votes"][pairs.index(p)] for p in PAIRS],
                    "observations": [item["why"][pairs.index(p)] for p in PAIRS],
                }
            )
            if stage == "render":
                require(len(item["content"]) == len(item["notes"]) == 3, "content")
                for j, slot in enumerate(slots):
                    vote = item["content"][j]
                    require(vote in ("P", "M", "U") and item["notes"][j].strip(), label)
                    contents[slot - 1].append([vote, item["notes"][j]])
    return reviews, contents


def result(root, task, arm):
    name = task["id"]
    folder, author = source(root, task, arm)
    proof = read(folder / "directions.json")
    reviews, contents = rows(root, name, arm)
    pin = read(root / "index" / name / (arm + ".json"))
    report = review_proof(folder, pin, reviews)
    technical = [r["passed"] for r in proof["directions"]]
    distinct = [r["distinct"] for r in proof["comparisons"]]
    choices = {}
    for stricter in (False, True):
        scope = dict(proof["scope_index"])
        evidence = [dict(row["content_hits"]) for row in proof["directions"]]
        if stricter:
            scope["rules"] = [
                *scope["rules"],
                {"id": "external_P", "scope": "each", "terms": ["1", "2"]},
            ]
            for row, votes in zip(evidence, contents, strict=True):
                row["external_P"] = [j for j, (v, _) in enumerate(votes) if v == "P"]
        decisions = [
            select_delivery(dict(scope, ideas=n), evidence, technical, distinct, report)
            for n in (1, 2, 3)
        ]
        choices["two_P" if stricter else "baseline"] = {
            str(n): v for n, v in enumerate(decisions, 1)
        }
    require(choices["baseline"]["3"] == report["delivery"], "sealed decision")
    return {
        "task": name,
        "arm": arm,
        "technical": technical,
        "distinct": distinct,
        "reviews": reviews,
        "plan_replay": review_plan(
            read(author / "plans.json"), [r for r in reviews if r["stage"] == "plan"]
        ),
        "contents": contents,
        "review": report,
        "choices": choices,
    }


def ratings(root, task):
    name = task["id"]
    keys = read(root / "index" / name / "visual.json")
    ballots = read(root / "ballots" / f"visual-{name}.json")
    require(len(ballots) == len(keys) == 16, "visual ratings")
    data = {}
    for key, item in zip(keys, ballots, strict=True):
        require(len(item) == 5 and isinstance(item[4], str) and item[4].strip(), key)
        for score, limit in zip(item[:4], (35, 20, 25, 20), strict=True):
            require(type(score) is int and 0 <= score <= limit, key)
        data[key] = {
            "marks": item[:4],
            "score": sum(item[:4]),
            "note": item[4],
            "sha256": sha(sheet(root, task, key)),
        }
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("action", choices=["prepare", "collect"])
    args = parser.parse_args()
    for t in cases():
        prepare(args.root, t)
    if args.action == "collect":
        folder = args.root / "results"
        folder.mkdir(exist_ok=True)
        frozen(folder, "groups.json", [result(args.root, t, a) for t in cases() for a in "BD"])
        frozen(folder, "ratings.json", {t["id"]: ratings(args.root, t) for t in cases()})
