"""Differentiate visual change, technical clearance and model selection.
Hold content fixed in the preflight comparison. Never re-author artwork.
"""

import collections
import json
import re
import sys
from pathlib import Path

from evaluate import load, usage
from type_gallery import write_csv

from miyu.precompose import Concept, _solve


def preflight(root, name, arm):
    proof = root / "checked" / name / arm
    src = root / load(proof / "receipt.json")["input_dir"]
    plans = load(src / "plans.json")
    checks = load(proof / "directions.json")
    postchecks = load(root / "postchecks.json")[name]
    concepts = [
        {k: p["requested_ink"] if k == "ink" else p[k] for k in Concept.model_fields} for p in plans
    ]
    # Revision 2 is the immediate predecessor of the font-aware solver.
    # Keep failures visible if there is no feasible solution for a fixed brief.
    try:
        baseline = _solve(concepts, size=plans[0]["size"], terms=plans[0]["required"], revision=2)
        error = ""
    except ValueError as exc:
        baseline = [None] * len(plans)
        error = str(exc)
    records = []
    for i, (p, old, d) in enumerate(zip(plans, baseline, checks["directions"], strict=True), 1):
        f = p["type"]
        a = d["preflight"]
        gate = postchecks[arm + str(i)]
        records.append(
            {
                "task": name,
                "arm": arm,
                "slot": i,
                "requested": p["face"],
                "rev2_error": error,
                "rev2_face": re.search("font-family:([^,;]+)", old["css"]["title"])[1].strip("'")
                if old
                else "",
                "rev2_direction": old["direction"] if old else "",
                "rev2_lines": old["lines"]["title"] if old else None,
                "rev2_size": old["font"]["title"] if old else None,
                "rev2_splits": old["word_splits"] if old else None,
                "direction": p["direction"],
                "lines": p["lines"]["title"],
                "size": p["font"]["title"],
                "splits": p["word_splits"],
                "pair": f["pair"],
                "display": f["display"],
                "latin": f["latin"],
                "body": f["body"],
                "detail": f["detail"],
                "highlight": f["accent_face"],
                "material": f["material"],
                "unsupported": len(f["missing"]),
                "faces": " ".join(a["loadedFaces"]),
                "used_display": f["display"] in a["loadedFaces"],
                "original_pass": d["passed"],
                "pass_single": gate["cleared"],
                "selection": d["selected"],
                "alerts": json.dumps(
                    a["problems"] + [v for v in gate["flags"] if v not in a["problems"]]
                ),
                "warnings": json.dumps(a["warnings"]),
            }
        )
    checks_now = [
        x["passed"] and all(records[s - 1]["pass_single"] for s in x["pair"])
        for x in checks["comparisons"]
    ]
    usable = (
        3
        if all(checks_now)
        else 2
        if any(checks_now)
        else int(any(r["pass_single"] for r in records))
    )
    return records, {
        "task": name,
        "arm": arm,
        "distinct": sum(x["distinct"] for x in checks["comparisons"]),
        "initial_usable": checks["usable_count"],
        "usable": usable,
        "technical": usable >= 2,
        "unique_displays": len({r["display"] for r in records}),
        "unique_previous": len({r["rev2_face"] for r in records if r["rev2_face"]}),
    }


def attempts(root):
    rows = []
    for segment in ["control", "engine", "recovery", "host-control", "host-engine"]:
        for path in sorted((root / segment).glob("*/*/run.json")):
            folder = path.parent
            run = load(path)
            reasons = collections.Counter()
            log = folder / "rejections.jsonl"
            if log.exists():
                reasons.update(json.loads(line)["reason"] for line in log.read_text().splitlines())
            rows.append(
                {
                    "task": folder.parent.name,
                    "arm": run["arm"],
                    "channel": segment,
                    "program": run["program"],
                    "model": run["model"],
                    "status": run["ok"],
                    "sealed": run["sealed"],
                    "seconds": run["seconds"],
                    "input": usage(folder).get("input"),
                    "cached": usage(folder).get("cached"),
                    "output": usage(folder).get("output"),
                    "draws": len(list(folder.glob("art-*.svg"))),
                    "rejections": sum(reasons.values()),
                    "reasons": json.dumps(reasons, sort_keys=True),
                }
            )
    return rows


def main(root):
    records = []
    quality = []
    for t in load(root / "tasks.json"):
        for arm in "BD":
            cells, group = preflight(root, t["id"], arm)
            records.extend(cells)
            quality.append(group)
    write_csv(root / "type-preflight.csv", records)
    write_csv(root / "type-groups.csv", quality)
    write_csv(root / "attempts.csv", attempts(root))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
