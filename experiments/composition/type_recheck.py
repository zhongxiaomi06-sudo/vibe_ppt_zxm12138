"""Replay additional content gates on all frozen series without reauthoring or reselecting."""

import csv
import sys
from pathlib import Path

from evaluate import digest, load
from type_gallery import write_csv
from type_review import fixed_json

from miyu.composition_gate import copy_flags
from miyu.directions import artwork_audits, sealed_sources


def run(root):
    old = root.parent / "v9"
    with (old / "delivery/all-60.csv").open(encoding="utf-8-sig") as f:
        previous = {(r["task"], r["code"]): r for r in csv.DictReader(f)}
    rows = {}
    for task in load(root / "tasks.json"):
        name = task["id"]
        rows[name] = {}
        for base, prefix in ((old, "old"), (root, "")):
            for arm in "BD":
                d = base / "checked" / name / arm
                receipt = load(d / "receipt.json")
                src = base / receipt["input_dir"]
                plans, pages = sealed_sources(src)
                checks = load(d / "directions.json")["directions"]
                audits = artwork_audits(pages, [task["width"], task["height"]])
                for i, (p, check, audit) in enumerate(zip(plans, checks, audits, strict=True), 1):
                    key = arm + str(i)
                    initial = (
                        previous[name, key]["cleared"] == "True" if prefix else check["passed"]
                    )
                    flags = copy_flags(p) + audit["problems"]
                    rows[name][prefix + key] = {
                        "task": name,
                        "code": prefix + key,
                        "original": initial,
                        "cleared": initial and not flags,
                        "flags": flags,
                        "sha256": digest(d / str(i) / "index.png"),
                    }
                print(name, prefix + arm, flush=True)
    fixed_json(root / "postchecks.json", rows)
    write_csv(root / "postchecks.csv", [r for t in rows.values() for r in t.values()])


if __name__ == "__main__":
    run(Path(sys.argv[1]))
