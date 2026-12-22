"""Create anonymous proof sets. Preserve all trials, even those rejected by technical checks."""

import csv
import hashlib
import json
import secrets
import shutil
import sys
from pathlib import Path


def history(root):
    with (root / "delivery/all-24.csv").open(encoding="utf-8-sig") as f:
        return {(r["task"], r["arm"]): r for r in csv.DictReader(f)}


def previous(root, name, arm):
    stage = "inside" if name in ("social", "identity", "webinar") else "outside"
    region = root / "extra/evidence" if name == "publications" else root / "verified" / stage
    return region / "private" / name / arm / "proof"


def paths(root, task):
    name = task["id"]
    past = history(root.parent / "v8")
    files = {}
    current = root / "checked" / name
    for arm in "ABCD":
        if not (current / arm / "receipt.json").exists():
            return {}
        ref = past[name, arm]
        receipt = json.loads((current / arm / "receipt.json").read_bytes())
        assert receipt["prompt_hash"] == ref["prompt_hash"]
        if arm in "BD":
            old = previous(root.parent / "v8", name, arm) / "index.png"
            assert hashlib.sha256(old.read_bytes()).hexdigest() == ref["png_hash"]
            files[arm + "0"] = old
            for i in "123":
                files[arm + i] = current / arm / i / "index.png"
        else:
            files[arm] = current / arm / "index.png"
    return files


def prepare(root):
    for task in json.loads((root / "tasks.json").read_bytes()):
        name = task["id"]
        out = root / "blind" / name
        if out.exists():
            continue
        files = paths(root, task)
        if len(files) != 10:
            continue
        order = list(files)
        secrets.SystemRandom().shuffle(order)
        with (root / f"map-{name}.json").open("x") as f:
            json.dump(order, f)
        out.mkdir(parents=True)
        for index, key in enumerate(order, 1):
            shutil.copyfile(files[key], out / f"{index:02d}.png")
        print(name)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
