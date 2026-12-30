"""Audit previously collected samples. Only failed, never-sealed infrastructure runs may be retried."""

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

from collect_arms import MODEL, cases, submission, trial_scope

from miyu import assess_directions, optimize_surface
from miyu.directions import sealed_sources


def load(path):
    return json.loads(path.read_bytes())


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def verify(task, arm, path, *, codex=MODEL):
    run = load(path / "run.json")
    assert run["arm"] == arm and run["ok"] and run["exit"] == 0 and run["sealed"]
    assert run["model"] == ("kimi-code/k3.1-pro" if arm in "AB" else codex)
    if arm in "CD":
        assert run["effort"] == "xhigh"
    prompt, tool = submission(task)
    assert (path / "prompt.txt").read_text() == prompt
    assert digest(path / "prompt.txt") == run["prompt_sha256"]
    for name, hash_ in run["inputs"].items():
        assert digest(path / name) == hash_
    assert digest(path / "site/index.html") == digest(path / "raw.html") == run["html_sha256"]
    if arm in "AC":
        assert (path / "tool.txt").read_text() == tool
    else:
        assert [task["width"], task["height"]] == load(path / "size.json")
        events = [json.loads(s) for s in (path / "calls.jsonl").read_text().splitlines()]
        assert events[1]["action"] == "plan"
        assert (
            events[0]["at"] <= events[1]["at"] < events[2]["at"]
            and events[-1]["action"] == "finish"
        )
    return run


def usage(path):
    if not (path / "usage.json").exists():
        return {}
    rows = load(path / "usage.json")
    if not rows:
        return {}
    return {
        "input": sum(
            x.get(
                "input_tokens",
                x.get("inputOther", 0)
                + x.get("inputCacheRead", 0)
                + x.get("inputCacheCreation", 0),
            )
            for x in rows
        ),
        "cached": sum(x.get("cached_input_tokens", x.get("inputCacheRead", 0)) for x in rows),
        "output": sum(x.get("output_tokens", x.get("output", 0)) for x in rows),
    }


def audit(root, task, arm):
    name = task["id"]
    initial = root / ("control" if arm in "AC" else "engine") / name / arm
    host = root / ("host-control" if arm == "C" else "host-engine") / name / arm
    if arm in "CD" and host.exists():
        if initial.exists():
            denied = load(initial / "run.json")
            if (
                denied.get("sealed") is not False
                or (initial / "raw.html").exists()
                or (initial / "plans.json").exists()
            ):
                raise ValueError("cannot overwrite first submission")
        initial = host
    retry = root / "browser" / name / arm
    source = initial
    if retry.exists():
        fail = load(initial / "run.json")
        if (
            fail.get("sealed", True)
            or (initial / "plans.json").exists()
            or fail.get("ok") is not False
        ):
            raise ValueError("original trial may not be replaced")
        source = retry
    recovery = root / "recovery" / name / arm
    if recovery.exists():
        fail = load(initial / "run.json")
        if (
            arm not in "AB"
            or source != initial
            or fail.get("ok") is not False
            or fail.get("sealed") is not False
            or (initial / "site/index.html").exists()
            or digest(initial / "prompt.txt") != digest(recovery / "prompt.txt")
        ):
            raise ValueError("cannot replace submitted trial")
        source = recovery
    if not (source / "run.json").exists() or not load(source / "run.json").get("ok"):
        return
    run = verify(task, arm, source)
    proof = root / "checked" / name / arm
    data = {
        "task": name,
        "arm": arm,
        "input_dir": str(source.relative_to(root)),
        "model": run["model"],
        "prompt_hash": run["prompt_sha256"],
        "seconds": run["seconds"],
        **usage(source),
    }
    start = time.perf_counter()
    if arm in "AC":
        if not proof.exists():
            optimize_surface(
                (source / "raw.html").read_text(),
                proof,
                size=[task["width"], task["height"]],
                observe=True,
            )
        report = load(proof / "report.json")
        assert report["source_sha256"] == run["html_sha256"]
        assert digest(proof / "index.png") == report["candidates"][0]["sha256"]
        data.update(status=report["status"], count=int(report["status"] == "verified"))
    else:
        from miyu.delivery import bind_scope

        authored_brief = (source / "prompt.txt").read_text()
        bound = "scope.json" in run["inputs"]
        if bound:
            spec = load(source / "scope.json")
            assert spec == trial_scope(authored_brief)
            assert all(
                plan.get("delivery") == bind_scope(spec, authored_brief)
                for plan in load(source / "plans.json")
            )
        if not proof.exists():
            assess_directions(source, proof, brief=authored_brief if bound else task["brief"])
        else:
            sealed_sources(source)
        report = load(proof / "directions.json")
        if bound:
            from miyu.creative_review import seal_proof

            assert report["proof_key"] == seal_proof(report)
            assert report["scope_index"]["ideas"] == 3
            assert not report["delivery"]["delivery_pass"]  # evaluations precede independent voting
        for slot in (1, 2, 3):
            d = proof / str(slot)
            q = load(d / "report.json")
            assert digest(source / f"direction-{slot}.html") == q["source_sha256"]
            candidate = next(c for c in q["candidates"] if c["name"] == q["selected"])
            assert digest(d / "index.png") == candidate["sha256"]
        data.update(
            status="multiple" if report["technical_pass"] else "needs_review",
            count=report["usable_count"],
        )
    if not (proof / "receipt.json").exists():
        (proof / "receipt.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    assert load(proof / "receipt.json") == data
    print(name, arm, data["count"], round(time.perf_counter() - start, 2), flush=True)
    return data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--ready", action="store_true")
    args = p.parse_args()
    done = []
    for case in cases():
        for arm in "ACBD":
            if args.ready and (args.root / "checked" / case["id"] / arm / "receipt.json").exists():
                continue
            data = audit(args.root, case, arm)
            if data:
                done.append(data)
    if not args.ready:
        if len(done) != 24:
            sys.exit("incomplete")
        if len({t["prompt_hash"] for t in done}) != 6:
            sys.exit("prompt mismatch")
        with (args.root / "trials.csv").open("x", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=sorted({k for d in done for k in d}))
            writer.writeheader()
            writer.writerows(done)


if __name__ == "__main__":
    main()
