"""Read-only validation of the sealed run files. No session transcripts required."""

import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(folder):
    log = read(folder / "run.json")
    require(log.get("sealed") and log.get("exit") == 0, "incomplete generation")
    for rel, value in log["inputs"].items():
        require(sha256((folder / rel).read_bytes()).hexdigest() == value, f"changed {rel}")
    prompt = (folder / "prompt.txt").read_text().strip()
    require(sha256(prompt.encode()).hexdigest() == log["prompt_sha256"], "prompt")
    data = (folder / "site/index.html").read_bytes()
    require(data == (folder / "raw.html").read_bytes(), "raw source changed")
    digest = sha256(data).hexdigest()
    require(digest == log["html_sha256"], "source hash")
    calls = [json.loads(line) for line in (folder / "calls.jsonl").read_text().splitlines()]
    require(calls[0]["action"] == "ready" and calls[-1]["action"] == "finish", "tool order")
    offset = 0
    for row in calls[1:-1]:
        require(
            row["action"] == "append_html" and offset + row["size"] == row["end"],
            "unexpected write",
        )
        require(sha256(data[offset : row["end"]]).hexdigest() == row["sha256"], "write hash")
        offset = row["end"]
    require(offset == len(data) and calls[-1]["sha256"] == digest, "finalized size/hash")
    usage = log["usage"]
    rows = read(folder / "usage.json")
    require(usage["status"] == "observed" and len(rows) == usage["calls"], "usage not measured")
    require({x["model"] for x in rows} == {log["model"]}, "model changed")
    for field in ["inputOther", "inputCacheRead", "inputCacheCreation", "output"]:
        require(sum(r[field] for r in rows) == usage[field], field)
    duration = (
        datetime.fromisoformat(log["ended"]) - datetime.fromisoformat(log["started"])
    ).total_seconds()
    require(abs(duration - log["elapsed_s"]) < 1, "timer")

    def incoming(row):
        return row["inputOther"] + row["inputCacheRead"] + row["inputCacheCreation"]

    result = {
        "sha256": digest,
        "elapsed_s": log["elapsed_s"],
        "writes": len(calls) - 2,
        "first_request_input": incoming(rows[0]),
        "usage": usage,
        "all_tokens": incoming(usage) + usage["output"],
        "uncached_input_plus_output": usage["inputOther"] + usage["output"],
        "bytes": len(data),
    }
    if (folder / "proof/report.json").is_file():
        proof = read(folder / "proof/report.json")
        require(proof["sha256"] == digest, "proof hash")
        for name, screen in proof["targets"].items():
            require(
                sha256((folder / f"proof/{name}.png").read_bytes()).hexdigest()
                == screen["initial"],
                "image hash",
            )
        result["browser"] = proof["browser"]
    for sub in ("assets", "interactions/assets"):
        if not (folder / sub / "report.json").is_file():
            continue
        assets = read(folder / sub / "report.json")
        require(assets["source"]["index.html"] == digest, "assets hash")
        for scene in assets["scenes"]:
            glb = scene["glb"]
            require(
                glb["readable"]
                and sha256((folder / sub / glb["file"]).read_bytes()).hexdigest() == glb["sha256"],
                "GLB",
            )
            for image in scene["textures"]:
                require(
                    sha256((folder / sub / image["file"]).read_bytes()).hexdigest()
                    == image["sha256"],
                    "PNG",
                )
    return log, result


def compare(trial):
    base, a = check(trial / "A")
    test, b = check(trial / "B")
    same = {key: base[key] for key in ("version", "prompt_sha256", "model", "program")}
    require(all(test[k] == v for k, v in same.items()), "different task")
    for k in [
        "prompt.txt",
        "agent.md",
        "transport.py",
        "site/three.min.js",
        "site/THREE-LICENSE.txt",
    ]:
        require(base["inputs"][k] == test["inputs"][k], k)
    require(
        not (trial / "A/site/miyu.js").exists() and "site/miyu.js" in test["inputs"], "libraries"
    )
    require(a.get("browser") == b.get("browser"), "browser")
    diff = {
        k: round(100 * (b[k] / a[k] - 1), 2)
        for k in ("all_tokens", "uncached_input_plus_output", "elapsed_s", "bytes")
    }
    return {**same, "A": a, "B": b, "change_percent_B_vs_A": diff}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("trial", type=Path)
    print(json.dumps(compare(parser.parse_args().trial), indent=2))
