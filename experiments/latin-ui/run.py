"""A single independent Kimi Code generation. Explicitly invoked, no autofill or retries."""

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from miyu.design_runtime import BASE, THREE_HELP, export_runtime, runtime_help

HERE = Path(__file__).resolve().parent
HOME = Path.home() / ".kimi-code"
MODEL = "kimi-code/k3.1-pro"


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def usage(work, prompt, out):
    projects = json.loads((HOME / "projects.json").read_text())["projects"]
    ids = [k for k, v in projects.items() if v.get("root") == str(work.resolve())]
    if len(ids) != 1:
        return {"status": "missing project"}
    files = list((HOME / "sessions" / ids[0]).rglob("wire.jsonl"))
    if len(files) != 1:
        return {"status": "missing session"}
    events = [json.loads(line) for line in files[0].read_text().splitlines() if line]
    tasks = [x for x in events if x.get("type") == "turn.prompt"]
    if (
        len(tasks) != 1
        or "".join(p.get("text", "") for p in tasks[0]["input"]).strip() != prompt.strip()
    ):
        return {"status": "unexpected prompt"}
    names = ("inputOther", "output", "inputCacheRead", "inputCacheCreation")
    rows = [
        {"time": x["time"], "model": x["model"], **{k: x["usage"].get(k, 0) for k in names}}
        for x in events
        if x.get("type") == "usage.record"
    ]
    save(out / "usage.json", rows)
    return {
        "status": "observed" if rows else "no usage",
        "calls": len(rows),
        "models": sorted({x["model"] for x in rows}),
        **{k: sum(x[k] for x in rows) for k in names},
    }


def launch(mode, out, *, static_task=None, prepress_size=None, prepress_scope=None):
    cfg = tomllib.loads((HOME / "config.toml").read_text())
    provider = cfg["providers"]["managed:kimi-code"]
    if cfg["default_model"] != MODEL or provider["type"] != "kimi" or not provider.get("oauth"):
        raise RuntimeError("Existing managed Kimi Code sign-in required")
    out = out.resolve()
    out.mkdir(parents=True, mode=0o700)
    site = out / "site"
    if static_task is not None:
        site.mkdir()
    elif mode == "B":
        export_runtime(site)
        help_text = runtime_help()
    else:
        site.mkdir()
        for name in ["three.min.js", "THREE-LICENSE.txt"]:
            shutil.copyfile(BASE / "vendor/three" / name, site / name)
        help_text = THREE_HELP
    if static_task is None:
        (out / "tool.txt").write_text(
            "向同一个空 index.html 原样追加 HTML 字符串，按顺序串行调用，可分段，勿加 Markdown 围栏。最后用 finish 封存。当前全部设计运行库如下。"
            + help_text
        )
        shutil.copyfile(HERE / "prompt.txt", out / "prompt.txt")
    else:
        (out / "prompt.txt").write_text(static_task[0])
        (out / "tool.txt").write_text(static_task[1])
    if prepress_size:
        from miyu import composition_mcp

        save(out / "size.json", prepress_size)
        if prepress_scope is not None:
            save(out / "scope.json", prepress_scope)
        shutil.copyfile(HERE.parent / "composition/agent.md", out / "agent.md")
        shutil.copyfile(composition_mcp.__file__, out / "transport.py")
    else:
        for name in ["agent.md", "transport.py"]:
            shutil.copyfile(HERE / name, out / name)
    prompt = (out / "prompt.txt").read_text().strip()
    cli = shutil.which("kimi")
    info = {
        "arm": mode,
        "program": "Kimi Code",
        "model": MODEL,
        "version": subprocess.check_output([cli, "--version"], text=True).strip(),
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "inputs": {str(p.relative_to(out)): digest(p) for p in out.rglob("*") if p.is_file()},
    }
    with tempfile.TemporaryDirectory(prefix="ui-") as tmp:
        tmp = Path(tmp)
        work = tmp / "work"
        for path in (work / ".kimi-code", tmp / "empty", tmp / "home"):
            path.mkdir(parents=True)
        agent = tmp / "author.md"
        shutil.copyfile(out / "agent.md", agent)
        names = (
            json.loads((HOME / "mcp.json").read_text())["mcpServers"]
            if (HOME / "mcp.json").is_file()
            else {}
        )
        servers = {
            name: {"command": "/usr/bin/false", "args": [], "enabled": False} for name in names
        }
        servers["work"] = {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(out / "transport.py"), str(out)],
            "deferred": False,
        }
        if prepress_size:
            import os

            # Only the rendering binary is shared with the isolated author,
            # not the user's normal HOME or browser profile.
            cache = Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache")
            browser = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(cache / "ms-playwright"))
            if not Path(browser).is_dir():
                raise RuntimeError("Playwright browser cache missing")
            servers["work"]["env"] = {"PLAYWRIGHT_BROWSERS_PATH": browser}
        save(work / ".kimi-code/mcp.json", {"mcpServers": servers})
        cmd = [
            cli,
            "--agent-file",
            str(agent),
            "--skills-dir",
            str(tmp / "empty"),
            "-m",
            MODEL,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
        ]
        env = {
            "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(tmp / "home"),
            "LANG": "en_US.UTF-8",
            "TERM": "dumb",
            "KIMI_CODE_HOME": str(HOME),
            "KIMI_CODE_TRUST_WORKSPACE": "1",
            "KIMI_CODE_BUILTIN_PRODUCT_SKILLS": "false",
            "DISABLE_TELEMETRY": "1",
            "KIMI_CODE_NO_AUTO_UPDATE": "1",
        }
        info["started"] = dt.datetime.now(dt.UTC).isoformat()
        save(out / "run.json", info)
        start = time.monotonic()
        try:
            p = subprocess.run(
                cmd, cwd=work, env=env, capture_output=True, text=True, timeout=2100, check=False
            )
            code = p.returncode
        except subprocess.TimeoutExpired:
            code = 124
        info.update(
            exit=code,
            elapsed_s=round(time.monotonic() - start, 2),
            ended=dt.datetime.now(dt.UTC).isoformat(),
            sealed=(site / "index.html").exists(),
        )
        if info["sealed"]:
            info["html_sha256"] = digest(site / "index.html")
            assert info["html_sha256"] == digest(out / "raw.html")
        if static_task is not None:
            info.update(ok=bool(info["sealed"] and code == 0), seconds=info["elapsed_s"])
        save(out / "run.json", info)
        try:
            info["usage"] = usage(work, prompt, out)
        except (OSError, KeyError, ValueError):
            info["usage"] = {"status": "unavailable"}
        save(out / "run.json", info)
        print(json.dumps(info, indent=2))
        if not info["sealed"] and code != 124:
            import re

            print(
                "CLI status",
                re.findall(
                    r"(?i)timeout|rate limit|quota|unauthorized|forbidden|connection|unknown option|ssl|error|api key|model not found|login|failed|\b[45]\d\d\b",
                    p.stderr + p.stdout,
                )[-15:],
            )
        return int(not info["sealed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("A", "B"))
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    sys.exit(launch(args.mode, args.out))
