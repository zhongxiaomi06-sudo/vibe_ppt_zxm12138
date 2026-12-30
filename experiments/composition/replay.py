"""Apply only later gates to the old sealed outputs. Do not reauthor or replace initial trials."""

import csv
import sys
from pathlib import Path

from evaluate import digest, load, verify

from miyu.directions import assess_directions


def run(root):
    errors = []
    rows = list(csv.DictReader((root / "delivery/all-60.csv").open(encoding="utf-8-sig")))
    tasks = load(root / "tasks.json")
    for task in tasks:
        name = task["id"]
        for arm in "BD":
            initial = root / "checked" / name / arm
            inp = root / load(initial / "receipt.json")["input_dir"]
            verify(task, arm, inp, codex="gpt-6-astra")
            out = root / "rechecked" / name / arm
            if not out.exists():
                assess_directions(inp, out, brief=task["brief"])
            result = load(out / "directions.json")
            for shot in result["directions"]:
                key = arm + str(shot["slot"])
                row = next(r for r in rows if r["code"] == key and r["task"] == name)
                if digest(out / shot["file"]) != row["sha256"]:
                    before = initial / shot["file"]
                    after = out / shot["file"]
                    from PIL import Image, ImageChops

                    with Image.open(before) as a, Image.open(after) as b:
                        diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
                        changed = sum(1 for rgb in diff.getdata() if any(rgb))
                    errors.append(
                        (
                            name,
                            key,
                            "PNG mismatch",
                            changed,
                            "html identical",
                            digest(before.with_suffix(".html"))
                            == digest(after.with_suffix(".html")),
                        )
                    )
                if shot["passed"] != (row["cleared"] == "True"):
                    errors.append((name, key, "gate changed"))
            print(name, arm, result["usable_count"], flush=True)
    if errors:
        for entry in errors:
            print(entry)
        sys.exit("Replay differs from original, keep the originals.")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
