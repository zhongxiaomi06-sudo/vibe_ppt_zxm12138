"""Freeze anonymous sets and join independent ratings back to all original proofs."""

import argparse
import csv
import json
import os
import secrets
import shutil
from pathlib import Path

from evaluate import digest, load
from type_gallery import write_csv

from miyu.composition_gate import copy_flags
from miyu.type_material import inventory


def rendered_faces(fonts):
    names = {"MiyuSubset" + s["sha256"][:8]: s["family"] for s in inventory().values()}
    names.update(
        {
            "Space Grotesk Light": "Space Grotesk",
            "DM Sans 9pt Medium": "DM Sans",
            "Barlow Condensed ExtraBold": "Barlow Condensed",
            "Lora Medium": "Lora",
            "Fraunces ExtraBold": "Fraunces",
        }
    )

    def face(role):
        families = [
            names.get(x["familyName"], x["familyName"]) for x in fonts[role] if x["glyphCount"]
        ]
        return " + ".join(dict.fromkeys(families))

    return " / ".join(x for x in [face("title"), face("subtitle")] if x)


LIMITS = {"fit": 35, "originality": 20, "legibility": 25, "finish": 20, "type": 10}


def fixed_json(path, value):
    if path.exists():
        if load(path) != value:
            raise ValueError(f"frozen data changed: {path}")
    else:
        with path.open("x") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)


def proofs(root, name):
    past = root.parent / "v9"
    with (past / "delivery/all-60.csv").open(encoding="utf-8-sig") as f:
        ledger = {r["code"]: r for r in csv.DictReader(f) if r["task"] == name}
    result = {}
    prompts = set()
    for history, base, arms in [(False, root, "ACBD"), (True, past, "BD")]:
        for arm in arms:
            folder = base / "checked" / name / arm
            if not (folder / "receipt.json").exists():
                return {}
            receipt = load(folder / "receipt.json")
            prompts.add(receipt["prompt_hash"])
            data = base / receipt["input_dir"]
            if digest(data / "prompt.txt") != receipt["prompt_hash"]:
                raise ValueError("Prompt changed")
            if arm in "AC":
                result[arm] = (folder / "index.png", receipt["status"] == "verified", "模型自选")
                continue
            plans = load(data / "plans.json")
            checks = load(folder / "directions.json")["directions"]
            for i, (plan, check) in enumerate(zip(plans, checks, strict=True), 1):
                code = arm + str(i)
                path = folder / str(i) / "index.png"
                if history:
                    if digest(path) != ledger[code]["sha256"]:
                        raise ValueError("Archive mismatch")
                    ok = ledger[code]["cleared"] == "True"
                    code = "old" + code
                else:
                    ok = check["passed"]
                label = ""
                # Reapply all text-tail checks to both vintages. Do not edit originals.
                result[code] = path, ok and not copy_flags(plan), label
    if len(prompts) != 1 or len(result) != 14:
        raise ValueError("Unpaired experiment")
    return result


def freeze(root, task, files):
    name = task["id"]
    folder = root / "blind" / name
    key = root / f"map-{name}.json"
    if not key.exists():
        order = list(files)
        secrets.SystemRandom().shuffle(order)
        fixed_json(key, [{"code": c, "sha256": digest(files[c][0])} for c in order])
    order = load(key)
    if sorted(r["code"] for r in order) != sorted(files):
        raise ValueError("Incomplete or duplicate identity")
    folder.mkdir(parents=True, exist_ok=True)
    brief = folder / "brief.txt"
    if not brief.exists():
        brief.write_text(task["brief"])
    if brief.read_text() != task["brief"]:
        raise ValueError("Brief mismatch")
    for i, row in enumerate(order, 1):
        path = files[row["code"]][0]
        target = folder / f"{i:02}.png"
        if not target.exists():
            shutil.copyfile(path, target)
        if digest(path) != row["sha256"] or digest(target) != row["sha256"]:
            raise ValueError("Proof changed")
    return order


def collect(root, name, order, files):
    ratings = load(root / f"ratings-{name}.json")
    actual = None
    postchecks = None
    rows = []
    for i, (row, values) in enumerate(zip(order, ratings, strict=True), 1):
        path, ok, label = files[row["code"]]
        if not label:
            if actual is None:
                actual = load(root / "platform-fonts.json")[name]
                postchecks = load(root / "postchecks.json")[name]
            label = rendered_faces(actual[row["code"]])
            gate = postchecks[row["code"]]
            if gate["sha256"] != row["sha256"]:
                raise ValueError("Mismatched proof in additional gate")
            ok = ok and gate["cleared"]
        scores = dict(zip(LIMITS, values[:-1], strict=True))
        for key, v in scores.items():
            if type(v) is not int or not 0 <= v <= LIMITS[key]:
                raise ValueError(f"Bad score: {name} #{i}")
        if not isinstance(values[-1], str) or not values[-1].strip():
            raise ValueError("Missing rationale")
        rows.append(
            dict(
                task=name,
                blind_id=i,
                **row,
                path=os.path.relpath(path, root),
                ok=ok,
                font=label,
                **scores,
                score=sum(values[:4]),
                comment=values[-1],
            )
        )
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--join", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    tasks = load(root / "tasks.json")
    if tasks != load(root.parent / "v9/tasks.json"):
        raise ValueError("Different briefs")
    rows = []
    for task in tasks:
        name = task["id"]
        files = proofs(root, name)
        if not files:
            print(name, "waiting")
            continue
        order = freeze(root, task, files)
        print(name, "ready")
        if args.join:
            rows.extend(collect(root, name, order, files))
    if args.join:
        if len(rows) != 84:
            raise ValueError("Incomplete batch")
        fixed_json(root / "reviewed.json", rows)
        write_csv(root / "ratings.csv", rows)


if __name__ == "__main__":
    main()
