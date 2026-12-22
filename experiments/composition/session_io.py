"""Write-only bridge for host sessions without a CLI model entitlement."""

import argparse
import datetime as dt
import json
import shutil
import sys
from pathlib import Path

from collect_arms import HERE, MODEL, cases, helper, submission, trial_scope

from miyu import composition_mcp


def main(folder, task, arm, cmd):
    row = next(r for r in cases() if r["id"] == task)
    root = folder.resolve() / ("host-control" if arm == "C" else "host-engine") / task / arm
    live = helper("run")
    prompt, doc = submission(row)
    engine = arm == "D"
    wh = [row["width"], row["height"]]
    if cmd == "init":
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        (root / "site").mkdir()
        (root / "prompt.txt").write_text(prompt)
        (root / "tool.txt").write_text(composition_mcp.__doc__ if engine else doc)
        if engine:
            live.save(root / "size.json", wh)
            live.save(root / "scope.json", trial_scope(prompt))
        shutil.copyfile(
            composition_mcp.__file__ if engine else HERE.parent / "latin-ui/transport.py",
            root / "transport.py",
        )
        live.save(
            root / "run.json",
            {
                "model": MODEL,
                "effort": "xhigh",
                "arm": arm,
                "program": "Codex host / isolated agent",
                "attribution": "Requested model and effort from the host task launch. No CLI usage telemetry.",
                "started": dt.datetime.now(dt.UTC).isoformat(),
                "prompt_sha256": live.digest(root / "prompt.txt"),
                "inputs": {p.name: live.digest(p) for p in root.iterdir() if p.is_file()},
            },
        )
        return
    run = json.loads((root / "run.json").read_text())
    if cmd == "brief":
        print(prompt)
        if engine:
            for method in ["plan", "draw", "finish"]:
                print(method, getattr(composition_mcp.Session, method).__doc__)
            print(json.dumps(composition_mcp.Concept.model_json_schema(), ensure_ascii=False))
        else:
            print(doc)
        return
    if run.get("sealed"):
        raise SystemExit("LOCKED")
    if engine:
        scope_file = root / "scope.json"
        scope = json.loads(scope_file.read_bytes()) if scope_file.exists() else None
        io = composition_mcp.Session(root, tuple(wh), brief=prompt, scope=scope)
        if not (root / "calls.jsonl").exists():
            io.log("ready", size=wh)
    else:
        sys.argv = [sys.argv[0], str(root)]
        io = helper("transport")
        if not (root / "calls.jsonl").exists():
            io.stamp("ready")
    if cmd == "plan" and engine:
        print(json.dumps(io.plan(json.load(sys.stdin)), ensure_ascii=False))
    elif cmd in ("1", "2", "3") and engine:
        print(io.draw(int(cmd), sys.stdin.read()))
    elif cmd == "append_html" and not engine:
        print(io.append_html(sys.stdin.read()))
    elif cmd == "finish":
        print(io.finish())
        if not (root / "site/index.html").is_file():
            raise SystemExit("no delivery")
        end = dt.datetime.now(dt.UTC)
        run.update(
            ended=end.isoformat(),
            exit=0,
            ok=True,
            sealed=True,
            seconds=round((end - dt.datetime.fromisoformat(run["started"])).total_seconds(), 2),
            html_sha256=live.digest(root / "raw.html"),
        )
        live.save(root / "run.json", run)
    else:
        raise SystemExit("unknown operation")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("task")
    p.add_argument("arm", choices=["C", "D"])
    p.add_argument("cmd")
    main(**vars(p.parse_args()))
