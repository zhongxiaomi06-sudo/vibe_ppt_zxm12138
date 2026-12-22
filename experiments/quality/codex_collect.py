"""Collect independent first drafts via ChatGPT login and the same write-only tools."""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from collect import HERE, helper, submission

MODEL = "gpt-6.3-astra"


def run(row, arm, out, model=MODEL, effort="high", *, prepress=False, prepress_scope=None):
    live = helper("run")
    out = out.resolve()
    cli = shutil.which("codex")
    if not cli:
        raise RuntimeError("Codex CLI missing")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    auth = subprocess.run([cli, "login", "status"], env=env, capture_output=True, check=False)
    if auth.returncode or b"using ChatGPT" not in auth.stdout + auth.stderr:
        raise RuntimeError("An existing ChatGPT login is required")
    prompt, instructions = submission(row)
    (out / "site").mkdir(parents=True, mode=0o700)
    (out / "prompt.txt").write_text(prompt)
    allowed = "append_html 和 finish"
    if prepress:
        from miyu import composition_mcp

        allowed = "plan、draw 和 finish"
        live.save(out / "size.json", [row["width"], row["height"]])
        if prepress_scope is not None:
            live.save(out / "scope.json", prepress_scope)
        instructions = composition_mcp.__doc__
        shutil.copyfile(composition_mcp.__file__, out / "transport.py")
    else:
        shutil.copyfile(HERE.parent / "latin-ui/transport.py", out / "transport.py")
    (out / "tool.txt").write_text(instructions)
    args = [str(out / "transport.py"), str(out)]
    cmd = [
        cli,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--json",
        "-m",
        model,
        "-c",
        f'model_reasoning_effort="{effort}"',
        "-c",
        'web_search="disabled"',
        "-c",
        f'developer_instructions="独立完成用户委托，只使用授权的 {allowed} 工具。"',
        "-c",
        f"mcp_servers.work.command={json.dumps(sys.executable)}",
        "-c",
        f"mcp_servers.work.args={json.dumps(args, ensure_ascii=False)}",
        "-c",
        "mcp_servers.work.required=true",
        "-c",
        'mcp_servers.work.default_tools_approval_mode="approve"',
    ]
    for key in ("apps", "hooks", "memories", "multi_agent", "shell_tool", "shell_snapshot"):
        cmd += ["--disable", key]
    cmd += ["--enable", "skip_host_skill_discovery", "-"]
    info = {
        "arm": arm,
        "program": "Codex CLI",
        "model": model,
        "effort": effort,
        "version": subprocess.check_output([cli, "--version"], text=True, env=env).strip(),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "inputs": {p.name: live.digest(p) for p in out.iterdir() if p.is_file()},
        "started": dt.datetime.now(dt.UTC).isoformat(),
    }
    live.save(out / "run.json", info)
    with tempfile.TemporaryDirectory(prefix="single-author-") as work:
        start = time.monotonic()
        try:
            p = subprocess.run(
                cmd,
                cwd=work,
                env=env,
                input=prompt,
                text=True,
                capture_output=True,
                timeout=1600,
                check=False,
            )
            code = p.returncode
            events = []
            for line in p.stdout.splitlines():
                if line.startswith("{"):
                    events.append(json.loads(line))
            tokens = [
                e["usage"] for e in events if e.get("type") == "turn.completed" and e.get("usage")
            ]
            if tokens:
                live.save(out / "usage.json", tokens)
            info["event_types"] = sorted({e.get("type", "") for e in events})
            info["items"] = [
                (e["item"].get("type"), e["item"].get("tool"))
                for e in events
                if e.get("type") == "item.completed"
            ]
            if code or not (out / "site/index.html").exists():
                info["errors"] = re.findall(
                    r"(?i)timeout|forbidden|invalid value|unknown|authentication|model.+?not supported|quota|usage limit|mcp|config|denied|error|login|failed|[45]\d\d\b",
                    p.stderr + " ".join(str(x)[:300] for x in events if x["type"] == "error"),
                )[-12:]
                if not events:
                    print(p.stderr[:340].replace(str(Path.home()), "~"))
        except subprocess.TimeoutExpired:
            code = 124
        info.update(
            exit=code,
            seconds=round(time.monotonic() - start, 2),
            ended=dt.datetime.now(dt.UTC).isoformat(),
            sealed=(out / "site/index.html").exists(),
        )
        info["ok"] = code == 0 and info["sealed"]
        if info["sealed"]:
            info["html_sha256"] = live.digest(out / "raw.html")
            assert info["html_sha256"] == live.digest(out / "site/index.html")
        live.save(out / "run.json", info)
        print(json.dumps(info, ensure_ascii=False))
        return info["ok"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("side", choices=("left", "right"))
    parser.add_argument("--effort", choices=("high", "xhigh"), default="high")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--cases", type=Path, default=HERE / "commissions.json")
    args = parser.parse_args()
    for i, case in enumerate(json.loads(args.cases.read_text())):
        letter = "C" if (i % 2 == 0) == (args.side == "left") else "D"
        if not run(
            case, letter, args.out / case["id"] / letter, model=args.model, effort=args.effort
        ):
            raise SystemExit(1)
