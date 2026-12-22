"""Build self-contained type review sheets from the frozen reviewed.json ledger."""

import base64
import csv
import hashlib
import json
import sys
from html import escape
from pathlib import Path
from statistics import mean

from PIL import Image

TITLES = {
    "social": "高个女生的日常",
    "webinar": "银行业线上研讨会",
    "identity": "咖啡馆店标与封贴",
    "air": "航空航线提案",
    "market": "潮生手作市集",
    "publications": "东南亚双封面",
}
MODELS = {
    "Kimi": ("A", "B", "k3.1-pro", "k3.1-pro"),
    "Codex": ("C", "D", "gpt-6.3-astra xhigh", "gpt-6-astra xhigh"),
}
VERSIONS = ("直接生成", "0.9", "0.10")


def keys(model):
    direct, arm, *_ = MODELS[model]
    return [
        [direct],
        [f"old{arm}{n}" for n in range(1, 4)],
        [f"{arm}{n}" for n in range(1, 4)],
    ]


def read_data(root):
    tasks = json.loads((root / "tasks.json").read_bytes())
    if len(tasks) != len(TITLES) or {t["id"] for t in tasks} != TITLES.keys():
        raise ValueError("Expected the six frozen briefs")
    expected = {(t, c) for t in TITLES for m in MODELS for group in keys(m) for c in group}
    rows = {}
    for row in json.loads((root / "reviewed.json").read_bytes()):
        key = row["task"], row["code"]
        if key not in expected or key in rows:
            raise ValueError(f"Unexpected or duplicate trial: {key}")
        if not isinstance(row["ok"], bool) or not all(
            isinstance(row[f], str) for f in ("path", "comment", "font")
        ):
            raise ValueError(f"Malformed trial: {key}")
        for field, maximum in [("score", 100), ("type", 10)]:
            v = row[field]
            if v is not None and (type(v) is not int or not 0 <= v <= maximum):
                raise ValueError(f"Invalid {field}: {key}")
        if not row["path"] and (row["ok"] or row["score"] is not None or row["type"] is not None):
            raise ValueError(f"Missing image for a passed or rated trial: {key}")
        rows[key] = {
            k: row[k] for k in ("task", "code", "path", "ok", "score", "type", "font", "comment")
        }
    if expected != rows.keys():
        raise ValueError(f"Missing trial records: {sorted(expected - rows.keys())}")
    return tasks, rows


def write_csv(file, rows):
    def safe(v):
        if isinstance(v, str) and v.lstrip().startswith(("=", "-", "+", "@")):
            return "'" + v
        return v

    with file.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(rows[0])
        for row in rows:
            writer.writerow(safe(row[k]) for k in rows[0])


def stats(rows):
    result = {
        "total": len(rows),
        "images": sum(bool(r["path"]) for r in rows),
        "passed": sum(r["ok"] for r in rows),
    }
    for field in ("score", "type"):
        scores = [r[field] for r in rows if r[field] is not None]
        result[field + "_n"] = len(scores)
        result[field + "_mean"] = round(mean(scores), 2) if scores else None
    return result


def avg(rows, field="score"):
    s = stats(rows)
    value = s[field + "_mean"]
    formatted = "—" if value is None else f"{value:.1f}"
    n = s[field + "_n"]
    return formatted + (f" <small>({n}/{len(rows)})</small>" if n != len(rows) else "")


def mark(row, field):
    return "—" if row[field] is None else str(row[field])


def picture(root, task, row, label, model, csv_rows):
    image = '<div class="missing">未生成图像</div>'
    digest = ""
    desc = f"{TITLES[task['id']]} · {model} · {label}"
    if row["path"]:
        src = (root / row["path"]).resolve()
        run = root.parent if root.name == "gallery-test" else root
        archive = (run.parent / "v9").resolve()
        if not (src.is_relative_to(root) or src.is_relative_to(archive)):
            raise ValueError(f"Outside study folders: {src}")
        with Image.open(src) as img:
            if img.format != "PNG" or img.size != (task["width"], task["height"]):
                raise ValueError(f"Unexpected format or dimensions: {src}, {img.size}")
            img.verify()
        data = src.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        b64 = base64.b64encode(data).decode("ascii")
        image = f'<button class="image"><img alt="{escape(desc)}" src="data:image/png;base64,{b64}"></button>'
    csv_rows.append(
        {
            **row,
            "model": model.split(" ", 1)[0],
            "engine": model.split(" ", 1)[1],
            "version": label.split(" · ")[0],
            "sha256": digest,
        }
    )
    status = "通过" if row["ok"] else ("未通过" if row["path"] else "无图")
    css = "pass" if row["ok"] else "fail"
    return f"""<figure data-code="{row["code"]}">{image}
<div class="grade"><b>{label}</b><span class="{css}">{status}</span>
<strong>{mark(row, "score")}</strong><span>字体 {mark(row, "type")}/10</span></div>
<div class="font">{escape(row["font"] or "无字体记录")}</div>
<p class="comment">{escape(row["comment"] or "暂无评语")}</p></figure>"""


def header(number, text, test):
    brand = "模拟数据 · 仅供排版测试" if test else "秘语设计实验"
    return f"""<header><a href="#p1"><b>MIYU</b>　{brand}　 /　0.10</a>
<span>{text}</span><a href="#p1">总览　↗　{number:02d} / 13</a></header>"""


def sheet(root, task, model, groups, number, details, test):
    direct_code, arm, current, old = MODELS[model]
    title = TITLES[task["id"]]
    direct, before, after = groups
    direct_art = picture(root, task, direct[0], VERSIONS[0], f"{model} {current}", details)
    history = f"0.9　{old}　　　" if current != old else ""
    body = ""
    for version, drafts, engine in [("0.9", before, old), ("0.10", after, current)]:
        images = "".join(
            picture(root, task, draft, f"{version} · 0{i}", f"{model} {engine}", details)
            for i, draft in enumerate(drafts, 1)
        )
        arm_label = f"{arm}　/　" if version == "0.10" else "历史　/　"
        body += f"""<article><div class="bar"><b>{arm_label}秘语 {version}</b><span>{model}　{engine}</span>
<span>三稿均分　{avg(drafts)}　 /　字体　{avg(drafts, "type")}　 /　技术通过　{stats(drafts)["passed"]} / 3</span></div>
<div class="triptych">{images}</div></article>"""
    return f"""<section id="p{number}" data-task="{task["id"]}" data-model="{model}">
{header(number, f"{title}　　 {model}　 /　 {task['width']} × {task['height']}", test)}
<div class="compare"><aside>
<div class="brief"><div class="tag">BRIEF　/　{number // 2:02d}</div>
<h2>{title}</h2><p>{escape(task["brief"])}</p></div>
<div><div class="bar"><b>{direct_code}　/　直接生成</b><span>{current}</span></div>{direct_art}</div>
</aside><main>{body}</main></div>
<footer><span>盲评总分 100　 /　字体 10 分单列　 /　技术状态独立记录</span>
<span>{history}本次　{current}　　 <a href="#p{number + (1 if model == "Kimi" else -1)}">切换模型 ↗</a></span></footer>
</section>"""


def overview(tasks, groups, test):
    metrics = ""
    for model in MODELS:
        full = [[row for t in tasks for row in groups[t["id"], model][i]] for i in range(3)]
        old, new = full[1:]
        checked = stats(new)
        metrics += f"""<div><div class="bar"><b>{model}</b><span>三稿均分　 /　0.9 至 0.10</span></div>
<div class="value">{avg(old)}　→　<em>{avg(new)}</em></div>
<p>字体　{avg(old, "type")} → {avg(new, "type")}　　 技术通过　{stats(old)["passed"]}/{len(old)} → {checked["passed"]}/{len(new)}</p></div>"""
    rows = ""
    for i, ((key, model), (direct, old, new)) in enumerate(groups.items()):
        s = stats(new)
        old_passed = stats(old)["passed"]
        rows += f"""<tr class="{"stripe" if i // 2 % 2 else ""}">
<td><a href="#p{i + 2}">{TITLES[key]}　↗</a></td><td>{model}</td>
<td>{mark(direct[0], "score")}</td><td>{avg(old)}</td><td class="highlight">{avg(new)}</td>
<td>{"　".join(mark(r, "score") for r in new)}</td>
<td>{avg(old, "type")}　→　{avg(new, "type")}</td><td>{old_passed}/3　→　{s["passed"]}/3</td></tr>"""
    total = stats([r for g in groups.values() for items in g for r in items])
    return f"""<section id="p1">
{header(1, "字体、材质与信息层级　 /　 Kimi A–B　 ·　 Codex C–D", test)}
<div class="intro"><div><div class="tag">TYPE STUDY　 /　06 × 14</div>
<h1>六题排版对照</h1><p>计划 84 张，实际出图 {total["images"]} 张<br>总分 {total["score_n"]} 份，字体分 {total["type_n"]} 份</p></div>{metrics}</div>
<table><thead><tr><th>题目　 /　点击看图</th><th>模型</th><th>直接生成</th><th>0.9 均分</th><th>0.10 均分</th><th>0.10 三稿</th><th>字体　0.9 → 0.10</th><th>技术通过　0.9 → 0.10</th></tr></thead>
<tbody>{rows}</tbody></table>
<div class="notes">
<p><b>如何计分</b>每题计划 14 张，移除模型和版本标签后同批交给 AI 盲评。需求契合 35、创意 20、可读性 25、完成度 20。字体另评 10 分，不计入总分。</p>
<p><b>如何读均分</b>直出仅一稿，秘语三稿全部计入。新旧秘语均追加截词和占位图检查。直出只查页面。通过不代表商业可用。标注的字体依次为标题和副文案。</p>
<p><b>哪些差异无法分开</b>Kimi 均用 k3.1-pro。Codex 从 gpt-6-astra 换到 gpt-6.3-astra，均为 xhigh。版本与模型同时变动，无法单独确定改动效果。</p>
</div><footer><span>六道历史题，含公开需求改编。单轮 AI 评分不能代表客户验收。</span><span>每题分 Kimi 和 Codex 两页　 /　HTML 可放大查看原图</span></footer></section>"""


def report(root):
    tasks, rows = read_data(root)
    test = root.name == "gallery-test"
    groups, details, summaries, pages = {}, [], [], []
    nav = '<nav><a href="#p1">总览</a>'
    for t in tasks:
        k = t["id"]
        nav += f'<a href="#p{len(pages) + 2}">{TITLES[k]}</a>'
        for model in MODELS:
            batch = [[rows[k, c] for c in group] for group in keys(model)]
            groups[k, model] = batch
            for version, group in zip(VERSIONS, batch, strict=True):
                summaries.append(dict(task=k, model=model, version=version, **stats(group)))
            pages.append(sheet(root, t, model, batch, len(pages) + 2, details, test))
    nav += '<button id="toggle">隐藏评分</button></nav>'
    fingerprint = hashlib.sha256(
        (root / "tasks.json").read_bytes() + (root / "reviewed.json").read_bytes()
    ).hexdigest()
    doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="study-digest" content="{fingerprint}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>秘语 0.10 · 六题排版对照</title><style>{CSS}</style></head>
<body>{nav}{overview(tasks, groups, test)}{"".join(pages)}
<dialog aria-label="原图对照"><div id="stage"><img alt=""></div>
<div class="controls"><button id="previous">← 上一张</button><span id="position"></span>
<button id="next">下一张 →</button><button id="zoom">原尺寸</button><button id="close">关闭 Esc</button></div>
<div id="detail"></div></dialog><script>{JS}</script></body></html>"""
    folder = root / "delivery"
    folder.mkdir(exist_ok=True)
    write_csv(folder / "Miyu-type.csv", details)
    write_csv(folder / "Miyu-type-summary.csv", summaries)
    (folder / "Miyu-type.html").write_text(doc, encoding="utf-8")
    print(folder, stats(details))


CSS = """
@page{size:1800px 1280px;margin:0}
*{box-sizing:border-box}
:root{--ink:#192737;--paper:#faf9f5;--muted:#475968;--accent:#b83a1d}
body{margin:0;background:#ccd1d2;color:var(--ink);font:22px/1.42 "Helvetica Neue","PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
a{color:inherit;text-decoration:none}
button{color:inherit;font:inherit;background:none;border:0;padding:0;cursor:pointer}
nav,header,footer,.bar,.grade,.controls{display:flex;align-items:center;justify-content:space-between}
nav{position:sticky;top:0;z-index:2;background:var(--ink);color:white;padding:11px 16px;font-size:15px;justify-content:center;gap:2vw;white-space:nowrap;overflow:auto}
nav button,.controls button{background:#fed783;color:var(--ink);padding:5px 14px;border-radius:3px}
@media(max-width:1000px){nav{justify-content:start;gap:20px}}
section{position:relative;width:1800px;height:1280px;background:var(--paper);margin:22px auto;padding:35px 58px;break-after:page;scroll-margin-top:110px}
section:last-of-type{break-after:auto}
h1,h2,figure,p{margin:0}
header{height:55px;font-size:21px;letter-spacing:.4px;padding-bottom:14px;border-bottom:2px solid var(--ink)}
header b,.tag{font:700 21px/1.3 Menlo,monospace;color:var(--accent);letter-spacing:1.5px}
footer{position:absolute;bottom:31px;left:58px;right:58px;font-size:18px;border-top:1px solid #91989c;padding-top:16px;color:var(--muted)}
.intro,.notes{display:grid;grid-template-columns:1fr 1fr 1fr;gap:54px}
.intro{margin:34px 0}
.intro p{font-size:21px}.intro>div{min-width:0}.intro p:has(small){font-size:18px}
h1{font-size:58px;line-height:1.25;letter-spacing:-1.5px;margin:6px 0}
.value{font-size:51px;line-height:1.5;font-weight:600;white-space:nowrap;margin:12px 0}
em,.highlight,article:last-of-type .bar b{color:var(--accent);font-weight:700;font-style:normal}
small{font-size:16px;font-weight:400}
table{border-collapse:collapse;width:100%;text-align:right;font-size:23px}
td,th{padding:8px 16px;border-bottom:1px solid #d7dbd9}
th{background:var(--ink);color:white;font-weight:500;font-size:21px;padding:13px 16px}
td:first-child,th:first-child,td:nth-child(2),th:nth-child(2){text-align:left}
td a,footer a{text-decoration:underline;text-decoration-color:#a8b5bd;text-underline-offset:5px}
.stripe{background:#eef0ec}
.notes{margin-top:35px;font-size:21px;color:var(--muted);line-height:1.5}
.notes b{display:block;margin-bottom:7px;color:var(--ink);font-size:24px}
.compare{display:grid;grid-template-columns:402px 1fr;gap:40px;margin-top:23px}
aside,main{display:grid;grid-template-rows:524px 524px;gap:19px;min-width:0}
.brief{padding:16px 14px 0 0}
h2{font-size:40px;line-height:1.25;letter-spacing:-1px;margin:20px 0}
.brief p{font-size:22px;line-height:1.58}
.bar{height:48px;border-top:2px solid var(--ink);font-size:18px;white-space:nowrap}
.bar b{font-size:23px}
article:first-of-type .bar,.intro .bar{border-top:none}
article:last-of-type .bar{border-color:var(--accent)}
article{min-width:0}
.triptych{display:grid;grid-template-columns:repeat(3,1fr);gap:18px}
figure{min-width:0;overflow-wrap:anywhere}
.image,.missing{display:grid;place-items:center;background:#e6e9e8;width:100%;height:336px}
.image{cursor:zoom-in;grid-template:100% / 100%}
.image img{width:100%;height:100%;object-fit:contain;display:block;min-height:0;min-width:0}
.missing{color:#8c422e}
.grade{font-size:18px;gap:12px;line-height:1;padding:10px 0 6px}
.grade b{font-size:19px}
.grade strong{font-size:29px;margin-left:auto}
.pass{color:#166558}
.fail{color:#a9361b}
.font,.comment{font-size:17px;line-height:1.32}
.font{color:#495e72;margin-bottom:4px}
.comment{color:#243543}
.mask .grade>*:not(b),.mask .comment,.mask article .bar span:last-child,.mask #detail,
.mask tbody td:nth-child(n+3),.mask .value,.mask .value+p{visibility:hidden}
dialog{padding:13px;background:#162332;color:white;border:0;width:97vw;max-width:97vw;max-height:98vh;font:16px/1.4 "Helvetica Neue","PingFang SC",sans-serif}
dialog::backdrop{background:#0e151ce8}
#stage{height:77vh;overflow:auto}
#stage img{display:block;width:100%;height:100%;object-fit:contain;cursor:zoom-in}
#stage.full img{width:auto;height:auto;margin:auto;cursor:zoom-out}
.controls{gap:13px;margin:15px 0 8px;justify-content:center;flex-wrap:wrap}
#detail{text-align:center;font-size:15px;overflow-wrap:anywhere}
@media print{body{background:white}section{margin:0;zoom:1!important}nav,dialog{display:none!important}
*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""

JS = """
const pages=[...document.querySelectorAll('section')];
const byId=id=>document.getElementById(id);
const dialog=document.querySelector('dialog'), stage=byId('stage'), preview=stage.querySelector('img');
const pictures=[...document.querySelectorAll('.image img')];
let pos=0;
function fit(){
  const factor=Math.min(1,document.documentElement.clientWidth/1800);
  for (const page of pages) page.style.zoom=factor;
}
function trim(){
  for (const fig of document.querySelectorAll('figure')) {
    const font=fig.querySelector('.font'), comment=fig.querySelector('.comment');
    for (let size=17; size>=13 && fig.scrollHeight>475; size--){
      font.style.fontSize=comment.style.fontSize=size+'px';
    }
  }
}
function zoom(on){
  stage.classList.toggle('full',on);
  byId('zoom').textContent=on?'适合窗口':'原尺寸';
  stage.scrollTo(0,0);
}
function show(index){
  pos=(index+pictures.length)%pictures.length;
  const el=pictures[pos], fig=el.closest('figure');
  preview.src=el.src;
  preview.alt=el.alt;
  byId('position').textContent=el.alt+'　 '+(pos+1)+' / '+pictures.length;
  byId('detail').textContent=[...fig.querySelectorAll('.grade>*:not(b),.font,.comment')]
    .map(e=>e.textContent).join('　·　');
  zoom(false);
  if(!dialog.open)dialog.showModal();
}
pictures.forEach((el,i)=>el.parentElement.onclick=()=>show(i));
byId('zoom').onclick=preview.onclick=()=>zoom(!stage.classList.contains('full'));
byId('previous').onclick=()=>show(pos-1);
byId('next').onclick=()=>show(pos+1);
byId('close').onclick=()=>dialog.close();
dialog.onkeydown=e=>{
  if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
    e.preventDefault();show(pos+(e.key==='ArrowRight'?1:-1));
  }
};
byId('toggle').onclick=e=>{
  e.target.textContent=document.body.classList.toggle('mask')?'显示评分':'隐藏评分';
};
window.onresize=fit;
document.fonts.ready.then(()=>{trim();fit();});
"""

if __name__ == "__main__":
    report(Path(sys.argv[1]).resolve())
