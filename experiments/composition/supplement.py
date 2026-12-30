"""Diagnostic reruns only. Never replace the original experiments or first attempts."""

import sys
from datetime import datetime
from pathlib import Path

from evaluate import digest, load, usage, verify
from scores import write

from miyu.directions import assess_directions


def review(root):
    rows = []
    for run in sorted(
        p
        for folder in ["supplement", "connection-recovery"]
        for p in (root / folder).glob("*/*/run.json")
    ):
        name, arm = run.parts[-3:-1]
        attempt = run.parts[-4]
        meta = load(run)
        if "ok" not in meta:
            print("running", run)
            continue
        task = next(x for x in load(root / "tasks.json") if x["id"] == name)
        assert (
            digest(run.parent / "prompt.txt")
            == load(root / "checked" / name / arm / "receipt.json")["prompt_hash"]
        )
        elapsed = (
            datetime.fromisoformat(meta["ended"]) - datetime.fromisoformat(meta["started"])
        ).total_seconds()
        row = dict(
            attempt=attempt,
            task=name,
            arm=arm,
            ok=meta["ok"],
            sealed=meta["sealed"],
            seconds=meta["seconds"],
            calendar_elapsed=round(elapsed, 2),
            **usage(run.parent),
            count=0,
        )
        if meta["ok"]:
            verify(task, arm, run.parent)
            out = root / "supproof" / attempt / name / arm
            if not out.exists():
                assess_directions(run.parent, out, brief=task["brief"])
            result = load(out / "directions.json")
            row["count"] = result["usable_count"]
            print(
                name,
                arm,
                [
                    (v["layout"], v["passed"], v["preflight"]["problems"])
                    for v in result["directions"]
                ],
            )
        rows.append(row)
        print(row)
    if rows:
        write(root / "delivery/supplement.csv", rows)


if __name__ == "__main__":
    review(Path(sys.argv[1]))
