"""Offline audit with full-size, unchanged proofs and both unsuccessful and successful costs."""

import argparse
import csv
from html import escape
from pathlib import Path
from statistics import mean

from evaluate import usage
from scope_panel import cases, frozen, link, read, require, sha, sheet

ARMS = {"A": "Kimi 直出", "B": "Kimi ＋ 秘语", "C": "Codex 直出", "D": "Codex ＋ 秘语"}
NAMES = {
    "social": "高个女性社媒",
    "webinar": "银行研讨会",
    "identity": "咖啡馆标识与封贴",
    "air": "区域航线提案",
    "market": "海岸手作市集",
    "publications": "双册出版物",
}
AGES = {"old": "上一轮", "new": "本轮"}


def save_csv(dest, rows):
    with dest.open("x", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def costs(root):
    """Count every attempt once, including non-deliveries. Unknown usage is not zero."""
    rows = []
    for path in sorted(root.glob("*/*/*/run.json")):
        run = read(path)
        arm = run["arm"]
        name = path.parent.parent.name
        if arm not in ARMS or name not in NAMES:
            continue
        require("exit" in run and "seconds" in run, path)
        accepted = read(root / "checked" / name / arm / "receipt.json")
        require(
            run["prompt_sha256"] == accepted["prompt_hash"] == sha(path.parent / "prompt.txt"), name
        )
        used = usage(path.parent)
        require(run["ok"] == (str(path.parent.relative_to(root)) == accepted["input_dir"]), name)
        rows.append(
            {
                "task": name,
                "arm": arm,
                "model": run["model"],
                "dir": str(path.parent.relative_to(root)),
                "sealed": run["sealed"],
                "ok": run["ok"],
                "seconds": run["seconds"],
                "input": used.get("input"),
                "cached": used.get("cached"),
                "output": used.get("output"),
                "transport": run["inputs"]["transport.py"],
                "prompt": run["prompt_sha256"],
            }
        )
    require(sum(r["ok"] for r in rows) == 24, "trials")
    return rows


def totals(rows):
    captured = all(r["input"] is not None and r["output"] is not None for r in rows)
    return {
        "calls": len(rows),
        "seconds": round(sum(r["seconds"] for r in rows), 2),
        "tokens": sum(r["input"] + r["output"] for r in rows) if captured else None,
        "cached": sum(r["cached"] for r in rows) if captured else None,
    }


def card_data(root, task, key, score, groups):
    age, code = key.split("-")
    name = task["id"]
    arm = code[0]
    path = sheet(root, task, key)
    require(sha(path) == score["sha256"], key)
    info = read(path.parent / "report.json")
    ok = info["status"] == "verified"
    picked = next(x for x in info["candidates"] if x["name"] == info["selected"])
    names = {
        "contrast": "对比度",
        "collision": "相撞",
        "overflow": "溢出",
        "occlusion": "遮挡",
        "outside": "越界",
        "missing": "缺字",
    }
    flags = "、".join(names.get(k, k) for k, v in picked["hard"].items() if v)
    content = ""
    if arm in "BD":
        group = groups[age, name, arm]
        slot = int(code[1]) - 1
        ok = group["technical"][slot]
        votes = (
            group["content_votes"][slot]
            if age == "old"
            else [v[0] for v in group["contents"][slot]]
        )
        content = "".join(votes)
    return {
        "age": age,
        "task": name,
        "arm": arm,
        "code": code,
        "technical": ok,
        "alerts": flags,
        "content": content,
        "selected": info["selected"],
        "score": score["score"],
        "fit": score["marks"][0],
        "originality": score["marks"][1],
        "legibility": score["marks"][2],
        "finish": score["marks"][3],
        "note": score["note"],
        "png": f"{name}-{key}.png",
        "sha256": score["sha256"],
    }


def aggregate(rows, groups, attempts):
    metrics = []
    for age in AGES:
        for arm in ARMS:
            arm_rows = [r for r in rows if r["age"] == age and r["arm"] == arm]
            require(len(arm_rows) == (18 if arm in "BD" else 6), arm)
            item = {
                "age": age,
                "arm": arm,
                "n": len(arm_rows),
                "technical": sum(r["technical"] for r in arm_rows),
                **{
                    k: round(mean(r[k] for r in arm_rows), 2)
                    for k in ("score", "fit", "originality", "legibility", "finish")
                },
            }
            if arm in "BD":
                item["both"] = sum(r["content"] == "PP" and r["technical"] for r in arm_rows)
                for mode in ("baseline", "two_P"):
                    item[mode] = [
                        sum(
                            groups[age, t, arm]["choices"][mode][str(n)]["delivery_pass"]
                            for t in NAMES
                        )
                        for n in (1, 2, 3)
                    ]
                delta = []
                for t in NAMES:
                    direct = next(
                        r
                        for r in rows
                        if r["age"] == age and r["task"] == t and r["arm"] == chr(ord(arm) - 1)
                    )
                    delta.append(
                        round(
                            mean(r["score"] for r in arm_rows if r["task"] == t) - direct["score"],
                            2,
                        )
                    )
                item["vs_direct"] = delta
            if age == "new":
                selected = [r for r in attempts if r["arm"] == arm]
                item["all"] = totals(selected)
                item["success"] = totals([r for r in selected if r["ok"]])
            metrics.append(item)
    return metrics


STYLE = """
:root{color:#182728;background:#f3f2ee;font:16px/1.55 system-ui,"PingFang SC",sans-serif}
*{box-sizing:border-box}body{margin:0}header{padding:4.5vw 5vw 2.6vw;background:#102f31;color:#f8f6ee}
h1,h2,h3,p{margin:0 0 .7em}h1{font-size:clamp(30px,4.5vw,74px);line-height:1.1;letter-spacing:-.04em}
header small{display:block;color:#b3e7d1;letter-spacing:.14em;margin-bottom:2em}
section{padding:3vw 5vw;border-bottom:1px solid #aab6ae}h2{font-size:clamp(24px,2.7vw,46px);letter-spacing:-.04em}
h3{margin:1.5em 0 .55em;font-weight:600}p{max-width:72em}a{color:inherit}
nav{padding:12px 5vw;background:white;display:flex;gap:1.2em;flex-wrap:wrap}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;margin:12px 0 22px}
td,th{border-bottom:1px solid #abb7af;padding:.5em;text-align:right}td:first-child,th:first-child{text-align:left}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1.35vw}
figure{margin:0;min-width:0}img{width:100%;display:block;box-shadow:0 2px 6px #16262310}
figcaption{font-size:.86rem;margin-top:.55em;line-height:1.5}strong{font-weight:650}
.row{display:flex;justify-content:space-between;align-items:baseline;padding:.5em 0;font-variant-numeric:tabular-nums}
.info{font-size:.92em;color:#415952}em{font-style:normal;color:#aa422e}b{color:#00634c}
small{font-weight:600}details{margin:.8em 0}summary{cursor:pointer}a:hover{text-decoration-thickness:2px}
@media screen and (max-width:850px){.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:1.3em}.table{overflow:auto}table{white-space:nowrap}}
@media print{@page{size:A3 landscape;margin:10mm 12mm 12mm;@bottom-right{content:counter(page)"  /  "counter(pages);font:9pt system-ui;color:#34554b}}
*{-webkit-print-color-adjust:exact}main{padding:0}body{line-height:1.38}
header h1{font-size:36pt;letter-spacing:-.02em}section h2{font-size:20pt;letter-spacing:0;margin:0 0 2mm}
section article p{margin:0 0 1.5mm;max-width:100%;font-size:9.7pt}
section article h3{margin:2mm 0 1mm;font-size:11pt}
section .grid{grid-template-columns:repeat(4,minmax(0,1fr));gap:5mm}section figure img{height:87mm;object-fit:contain;background:#fafafa}
section .row{padding:1.4mm 0}
section figure figcaption{font-size:9pt;line-height:1.38;margin-top:1.6mm}
section article{break-before:page}section[id]>p{font-size:8.5pt;margin:2.6mm 0 0}
section:not([id]) p{max-width:100%;font-size:11pt}
section:not([id]) th,section:not([id]) td{font-size:11pt}
section:not([id]){padding:4mm 0}
body{background:white;font-size:10pt}body header{padding:9mm;background:#102f31;color:white}body header small{color:#b3e7d1;margin-bottom:4mm}nav,details{display:none}section{padding:.3em 0;border:0}article{break-before:page}h3{margin:.5em 0}.grid{gap:5mm}img{height:92mm;object-fit:contain;box-shadow:none}figcaption{font-size:9pt}}
"""


def group_text(g):
    selected = []
    for n in ("1", "2", "3"):
        result = g["choices"]["two_P"][n]
        selection = "、".join(map(str, result["selected"]))
        selected.append(n + " 稿 " + (selection + " 号" if selection else "未通过"))
    return "　".join(selected)


def tile(row):
    name = "直出" if len(row["code"]) == 1 else "秘语 " + row["code"][1]
    flag = "<b>技术通过</b>" if row["technical"] else "<em>需复核</em>"
    status = "　内容 " + row["content"] if row["content"] else ""
    if not row["technical"] and row["alerts"]:
        flag += " · " + escape(row["alerts"])
    png = "png/" + row["png"]
    if row["selected"] != "authored":
        status += f'　<a href="png/input-{row["png"]}">自动修正前</a>'
    return f"""<figure><div class="row"><strong>{name}</strong><span>{row["score"]} 分</span></div>
    <a href="{png}"><img alt="{row["png"]}" src="{png}"></a><figcaption>{flag}{status}<br>{escape(row["note"])}</figcaption></figure>"""


def write_gallery(dest, rows, groups, metrics):
    out = [
        '<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>秘语 · 六题原稿对照</title><style>" + STYLE + "</style><body>",
        '<header id="top"><small>MIYU DESIGN　 /　 0.10 → 0.12 RC1</small><h1>六题原稿对照</h1><p>同一题目，两种模型。每轮直出一张，使用秘语时先构思再绘制三个方向。保留全部封存结果。网页版可点图查看原尺寸和自动修正前的版本。</p></header>',
        "<nav>" + "".join(f'<a href="#{k}">{label}</a>' for k, label in NAMES.items()) + "</nav>",
        '<section><h2>看整组，也看每一张</h2><div class="table"><table><tr><th>方案</th><th>0.10 轮均分</th><th>0.12 轮均分</th><th>本轮技术通过</th><th>交一稿</th><th>交两稿</th><th>交三稿</th></tr>',
    ]
    for old, new in zip(metrics[:4], metrics[4:], strict=True):
        vals = [f"{x}/6" for x in new.get("two_P", [])] or ["—"] * 3
        out.append(
            f"<tr><td>{ARMS[new['arm']]}</td><td>{old['score']:.1f}</td><td>{new['score']:.1f}</td><td>{new['technical']}/{new['n']}</td>"
            + "".join(f"<td>{v}</td>" for v in vals)
            + "</tr>"
        )
    out.extend(
        [
            "</table></div><p>每题将新旧 16 张混排，交给同一个不知分组的模型会话评分。满分 100，需求契合 35、创意 20、可读性 25、完成度 20。每稿等权，均分包含失败图。各题只跑一次有效交付，分差受随机性和评阅偏好影响。</p>",
            "<p>交付列要求每张同时通过技术检查和两份内容评阅。多稿还要逐对满足构图差异、完成两阶段双评且成图一致判异。P 为清楚满足，M 为缺失或有误，U 为无法确定。直出只看通用检查与单张评分。对比度警告可能误报，技术通过也不保证美观。原题要求单张，三方向是额外压力测试。旧版集合使用归档技术复核和原有评阅。评分均为内部模型意见，客户尚未验收。</p>",
            '<h3>本轮生成记录</h3><div class="table"><table><tr><th>方案</th><th>成功组数 / 尝试</th><th>成功组均时</th><th>含失败累计用时</th><th>含失败总 Token</th></tr>',
        ]
    )
    for m in metrics[4:]:
        a, s = m["all"], m["success"]
        token = f"{a['tokens']:,}" if a["tokens"] is not None else "未提供"
        out.append(
            f"<tr><td>{ARMS[m['arm']]}</td><td>{s['calls']} / {a['calls']}</td><td>{s['seconds'] / 6:.0f} 秒</td><td>{a['seconds']:.0f} 秒</td><td>{token}</td></tr>"
        )
    out.append(
        '</table></div><p>使用 Kimi Code K3.1 Pro 和 Codex 宿主 GPT-6.3 Astra xhigh。按每次任务从启动到返回的秒数累计，并行时超过实际经过的时间。Token 包含输入、缓存读取与输出，不含独立复核和工程开发。Codex 宿主未返回 Token。Kimi 加秘语的 11 次尝试含 4 次工具导入失败，另 1 次未调用设计工具。<a href="attempts.csv">查看逐项记录</a>　<a href="images.csv">下载逐张评分</a></p></section>'
    )
    for t in cases():
        key = t["id"]
        out.append(f'<section id="{key}">')
        for arm in "BD":
            direct = chr(ord(arm) - 1)
            label = "Kimi Code" if arm == "B" else "Codex"
            out.append(f"<article><h2>{NAMES[key]}　/　{label}</h2><p>{escape(t['brief'])}</p>")
            for age, desc in AGES.items():
                g = groups[age, key, arm]
                out.append(
                    f'<h3>{desc}　<span class="info">按两份模型内容评阅选稿　{group_text(g)}</span></h3><div class="grid">'
                )
                for code in [direct, arm + "1", arm + "2", arm + "3"]:
                    out.append(
                        tile(
                            next(
                                r
                                for r in rows
                                if r["task"] == key and r["age"] == age and r["code"] == code
                            )
                        )
                    )
                out.append("</div>")
            current = groups["new", key, arm]
            out.append("<details><summary>本轮两份内容评阅与成图判定</summary>")
            for n, comments in enumerate(current["contents"], 1):
                out.append(
                    f"<p>{n} 号　" + " ／ ".join(escape(v + " " + s) for v, s in comments) + "</p>"
                )
            for phase in ("plan", "render"):
                pair = current["review"][phase]
                title = "构思" if phase == "plan" else "成图"
                out.append(
                    f"<p>{title}　"
                    + "　".join(
                        p + " " + v for p, v in zip(("1·2", "1·3", "2·3"), pair, strict=True)
                    )
                    + "</p>"
                )
            out.append(
                "<p>D 表示不同，R 表示重复，U 为不确定，? 表示两份评阅意见不同。</p></details></article>"
            )
        out.append(
            f'<p class="info"><a href="{escape(t["source"])}">需求来源</a>　{escape(t.get("scope", "公开委托改编，内部测试。"))}　<a href="#top">回到汇总</a></p></section>'
        )
    with (dest / "index.html").open("x") as f:
        f.write("\n".join(out) + "</body></html>")


def build(root, dest):
    tasks = cases()
    attempts = costs(root)
    groups = {}
    for age, src in (("old", "replay/replay.json"), ("new", "results/groups.json")):
        for g in read(root / src):
            groups[age, g["task"], g["arm"]] = g
    scores = read(root / "results/ratings.json")
    require(len(groups) == 24 and list(NAMES) == [t["id"] for t in tasks], "group count")
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "png").mkdir()
    rows = []
    for task in tasks:
        name = task["id"]
        for key, score in scores[name].items():
            row = card_data(root, task, key, score, groups)
            path = sheet(root, task, key)
            link(path, dest / "png" / row["png"])
            if row["selected"] != "authored":
                authored = path.with_name("authored.png")
                raw = read(path.with_name("report.json"))["candidates"][0]
                require(raw["name"] == "authored" and sha(authored) == raw["sha256"], key)
                link(authored, dest / "png" / ("input-" + row["png"]))
            rows.append(row)
    metrics = aggregate(rows, groups, attempts)
    frozen(dest, "metrics.json", metrics)
    save_csv(dest / "attempts.csv", attempts)
    save_csv(dest / "images.csv", rows)
    write_gallery(dest, rows, groups, metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.root, args.dest)
