"""Additional, separately scored regression sets. Never change the original matrix."""

import argparse
import base64
from html import escape
from pathlib import Path
from statistics import mean

from evaluate import digest, load, usage, verify
from type_gallery import TITLES, write_csv
from type_review import collect, fixed_json, freeze

from miyu.directions import assess_directions, sealed_sources

TRIALS = [("social", "B"), ("webinar", "B"), ("webinar", "D"), ("publications", "B")]


def prepare(root, task, arm):
    name = task["id"]
    base = root / "confirmation"
    src = (base / "host-engine" if arm == "D" else base) / name / arm
    first = root / "checked" / name / arm
    if not (src / "run.json").exists() or not load(src / "run.json").get("ok"):
        return None
    run = verify(task, arm, src)
    receipt = load(first / "receipt.json")
    if receipt["prompt_hash"] != run["prompt_sha256"] or receipt["model"] != run["model"]:
        raise ValueError("Unpaired supplement")
    proof = base / "checked" / name / arm
    if not proof.exists():
        assess_directions(src, proof, brief=task["brief"])
    else:
        sealed_sources(src)
    report = load(proof / "directions.json")
    fixed_json(
        proof / "receipt.json",
        {
            "model": run["model"],
            "seconds": run["seconds"],
            "prompt_hash": run["prompt_sha256"],
            **usage(src),
            "usable": report["usable_count"],
        },
    )
    files = {}
    post = load(root / "postchecks.json")[name]
    for i in "123":
        key = arm + i
        original = first / i / "index.png"
        if digest(original) != post[key]["sha256"]:
            raise ValueError("Changed reference")
        files["first" + i] = (original, post[key]["cleared"], "初测")
        current = proof / i / "index.png"
        record = load(proof / i / "report.json")
        if digest(src / f"direction-{i}.html") != record["source_sha256"]:
            raise ValueError("Changed source")
        selected = next(c for c in record["candidates"] if c["name"] == record["selected"])
        if digest(current) != selected["sha256"]:
            raise ValueError("Changed render")
        files["second" + i] = (current, report["directions"][int(i) - 1]["passed"], "补测")
    job = name + arm
    order = freeze(base, dict(task, id=job), files)
    print(job, "ready", flush=True)
    return order, files


def gallery(root, records):
    parts = [
        """<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width">
    <title>秘语 · 失败案例复测</title><style>
    body{margin:4vw;background:#faf9f5;color:#192737;font:17px/1.6 system-ui}
    h1{font-size:2.4em;margin-bottom:0} header,p{max-width:62em}
    h2{border-top:2px solid;padding-top:1em;margin-top:2em}
    section{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1.3em}
    article img{width:100%;display:block;margin-bottom:.7em}
    h3{color:#a33419}small{color:#4d5964}b{font-weight:640}
    @media(max-width:770px){section{display:block} article{margin-bottom:2em}}
    </style><header><b>MIYU　 /　回归实验　·　0.10.1</b><h1>四组失败与复测</h1>
    <p>每组重新打乱六张原图独立盲评。保留相同模型、需求与工具接口，重新生成的文案、插图可能不同。此处每次只比同一组内的两排，分数不能替换主表。满分 100，字体另计 10 分。点击图片查看原始尺寸。</p></header>"""
    ]
    for task, arm in TRIALS:
        key = task + arm
        group = [r for r in records if r["task"] == key]
        label = "Kimi" if arm == "B" else "Codex"
        sub = {
            "social": "脚注写满后截词",
            "webinar": "品牌风格与装饰字冲突",
            "publications": "空画框重复标题",
        }[task]
        parts.append(f"<h2>{TITLES[task]}　/　{label}</h2><p>{sub}</p>")
        for k, phase in [("first", "初测"), ("second", "补测")]:
            batch = sorted([r for r in group if r["code"].startswith(k)], key=lambda r: r["code"])
            score = mean(x["score"] for x in batch)
            typ = mean(x["type"] for x in batch)
            parts.append(
                f"<h3>{phase}　{score:.1f}　 /　字体 {typ:.1f}　 /　技术通过 {sum(x['ok'] for x in batch)} 张</h3><section>"
            )
            for row in batch:
                data = base64.b64encode((root / row["path"]).read_bytes()).decode()
                status = "通过" if row["ok"] else "未通过"
                parts.append(
                    f'<article><img alt="{phase}图" src="data:image/png;base64,{data}" onclick="this.requestFullscreen()" style="cursor:zoom-in;object-fit:contain"><b>{row["score"]}　/　字体 {row["type"]}　/　{status}</b><br><small>{escape(row["comment"])}</small></article>'
                )
            parts.append("</section>")
    return "".join(parts) + "</html>"


def main(root, join):
    tasks = {t["id"]: t for t in load(root / "tasks.json")}
    base = root / "confirmation"
    rows = []
    for name, arm in TRIALS:
        ready = prepare(root, tasks[name], arm)
        if join and ready:
            rows.extend(collect(base, name + arm, *ready))
    if join:
        if len(rows) != 24:
            raise ValueError("Incomplete followup")
        fixed_json(base / "reviewed.json", rows)
        write_csv(root / "delivery/Miyu-followup.csv", rows)
        (root / "delivery/Miyu-followup.html").write_text(gallery(base, rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--join", action="store_true")
    args = p.parse_args()
    main(args.root, args.join)
