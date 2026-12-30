"""Create a second independent blind set for diagnostic attempts. Keep it separate."""

import json
import secrets
import shutil
import sys
from pathlib import Path

from blind import paths
from evaluate import load


def prepare(root):
    for case in load(root / "tasks.json"):
        name = case["id"]
        for k, raw in [("B", "A"), ("D", "C")]:
            target = root / "diagnosis" / (name + k)
            if target.exists():
                continue
            proofs = list((root / "supproof").glob(f"*/{name}/{k}/directions.json"))
            if not proofs:
                continue
            (proof,) = proofs
            files = paths(root, case)
            imgs = {code: f for code, f in files.items() if code[0] in (k, raw)}
            for n in "123":
                imgs["new" + n] = proof.parent / n / "index.png"
            order = list(imgs)
            assert len(order) == 8
            secrets.SystemRandom().shuffle(order)
            with (root / f"order-{name}{k}.json").open("x") as f:
                json.dump(order, f)
            target.mkdir(parents=True)
            for i, code in enumerate(order, 1):
                shutil.copyfile(imgs[code], target / f"{i:02d}.png")
            print(name + k)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
