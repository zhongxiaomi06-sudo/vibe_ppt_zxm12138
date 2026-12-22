"""Isolated paired experiment. Does not rerun an existing arm or inspect other outputs."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "quality"))
from codex_collect import MODEL, run
from collect import helper, submission

from miyu import composition_mcp


def cases():
    return [
        row
        for name in ("commissions", "holdout", "unseen")
        for row in json.loads((HERE.parent / "quality" / f"{name}.json").read_text())
    ]


def trial_scope(prompt):
    """Three independent options in both engine arms. Never supply a design or new copy."""
    from miyu.composition_gate import required_copy

    labels = required_copy(prompt)
    rules = [{"id": "explicit", "scope": "each", "terms": labels}] if labels else []
    return {"ideas": 3, "rules": rules}


def execute(folder, arm, row):
    dest = folder / row["id"] / arm
    if dest.exists():
        raise FileExistsError(dest)
    if arm in ("A", "B"):
        size = (row["width"], row["height"]) if arm == "B" else None
        message, tool = submission(row)
        return not helper("run").launch(
            arm,
            dest,
            static_task=(message, composition_mcp.__doc__ if size else tool),
            prepress_size=size,
            prepress_scope=trial_scope(message) if size else None,
        )
    return run(
        row,
        arm,
        dest,
        model=MODEL,
        effort="xhigh",
        prepress=(arm == "D"),
        prepress_scope=trial_scope(submission(row)[0]) if arm == "D" else None,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("arm", choices=list("ABCD"))
    p.add_argument("indices", nargs="+", type=int, choices=range(6))
    args = p.parse_args()
    rows = cases()
    ok = True
    for index in args.indices:
        if not execute(args.out, args.arm, rows[index]):
            ok = False
    sys.exit(int(not ok))
