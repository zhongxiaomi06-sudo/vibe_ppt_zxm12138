"""Offline contact sheets. Pixel assets are read only, and every score stays beside its original."""

import base64
import csv
import sys
from html import escape
from pathlib import Path

from blind import paths
from evaluate import load

CSS = """
@page{size:1800px 1300px;margin:0}
*{box-sizing:border-box}html,body{margin:0}body{background:#c4c3bd;color:#172d2b;font:23px/1.45 "Helvetica Neue","PingFang SC",sans-serif}
section{background:#f8f7f2;width:1800px;height:1300px;padding:44px 68px;break-after:page;position:relative;margin:24px auto}
section:last-of-type{break-after:auto}a{color:inherit;text-decoration:none}header,footer,.row,.lbl{display:flex;align-items:center;justify-content:space-between}
header{height:54px;font-weight:650;border-bottom:2px solid #162e2b;padding-bottom:22px;letter-spacing:1px}
header i{background:#d84c29;display:inline-block;width:23px;height:23px;border-radius:50%;margin-right:13px;vertical-align:-2px}
footer{position:absolute;bottom:34px;left:68px;right:68px;border-top:1px solid #aaa69a;padding-top:16px;font-size:19px;color:#455a56}
h1,h2,h3,p,figure{margin:0}h1{font-size:68px;line-height:1.15;letter-spacing:-2px}
h2{font-size:49px;margin:17px 0 13px;line-height:1.32}h3{font-size:27px;letter-spacing:0.5px}
em{font-style:normal;color:#c23e1e}small{font-size:19px;color:#576763}
.old{display:grid;grid-template-columns:1fr 1fr 1fr;gap:28px;margin-top:21px}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:28px}
.grid>* ,.old>*{min-width:0}
figure{overflow:hidden}
.art{background:#e9e8e1;display:flex;align-items:center;justify-content:center;height:330px}
.art img{display:block;object-fit:contain;width:100%;height:100%;cursor:zoom-in}
.lbl{font-weight:650;font-size:22px;margin:12px 0 3px;line-height:1.2}
.lbl span{font-weight:500;font-size:18px;color:#125e50}
.lbl span.fail{color:#b23b21}
.quote{font-size:18px;color:#495e58;line-height:1.42;min-height:31px}
.copy{padding:2px 9px 0 0}.copy h2{margin-top:9px;font-size:43px}
.copy p{font-size:21px;line-height:1.53;margin:16px 0}
.copy .score{border-top:1px solid #acae9f;padding-top:16px;margin-top:22px}
.copy .score b{font-size:35px;letter-spacing:-.5px;line-height:1.15}
.rule{display:flex;justify-content:space-between;align-items:center;border-top:2px solid #1c3431;padding:17px 0;margin-top:23px}
.grid .art{height:505px}
.wide .grid .art{height:385px}.wide .old .art{height:343px}.wide .rule{margin-top:40px;padding:26px 0}
.wide .quote{font-size:19px}
.info{display:flex;align-items:baseline;gap:15px;font-size:21px}
.intro{display:grid;grid-template-columns:1.32fr 1fr;gap:61px;align-items:center;margin:50px 0 44px}
.intro p{font-size:25px;line-height:1.55}
.mk{font:600 18px/1.4 Menlo,monospace;letter-spacing:2px;color:#b23b21}
table{width:100%;border-collapse:collapse;text-align:right;font-size:24px;font-variant-numeric:tabular-nums}
td,th{padding:8px 16px;border-bottom:1px solid #d8dbce}
td:first-child,th:first-child{text-align:left}td:first-child a{text-decoration:underline;text-underline-offset:5px;text-decoration-color:#b3b7aa}
th{background:#193331;color:white;font-weight:500;font-size:20px;padding:12px 16px}
.odd{background:#eeeee6}.headlines{display:flex;gap:42px;align-items:stretch;margin-top:28px}.headlines p{flex:1;font-size:21px}
.headlines strong{display:block;font-size:30px;margin-bottom:9px}
.info strong{font-size:21px}
nav{position:sticky;top:0;z-index:4;padding:14px 4%;background:#132521;color:#efece3;font-size:16px;display:flex;justify-content:center;gap:24px;align-items:center}
nav button{background:#f9dc94;border:0;padding:6px 15px;font:inherit;cursor:pointer}
.mask .quote,.mask .lbl span,.mask .score,.mask .rule small{visibility:hidden}
dialog{max-width:99vw;max-height:99vh;padding:14px;background:#14211f;color:white;border:0;cursor:zoom-out;text-align:center}
dialog img{max-width:94vw;max-height:86vh;display:block;margin:0 auto}dialog::backdrop{background:#121918dc}
dialog div{font-size:16px;padding-top:8px}
@media print{body{background:white}section{margin:0}nav,dialog{display:none!important}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""
JS = """
const pages=[...document.querySelectorAll('section')];
function fit(){pages.forEach(s=>s.style.zoom=Math.min(1,innerWidth/1800))}
onresize=fit;fit();onbeforeprint=()=>pages.forEach(s=>s.style.zoom=1);onafterprint=fit;
const imgs=[...document.querySelectorAll('figure img')], dlg=document.querySelector('dialog');
let pos=0;
function show(i){pos=(i+imgs.length)%imgs.length;const el=imgs[pos];dlg.querySelector('img').src=el.src;
dlg.querySelector('div').textContent=el.alt+'  ·  '+(pos+1)+' / '+imgs.length+'     ← → 翻图    Esc 关闭';if(!dlg.open)dlg.showModal()}
imgs.forEach((x,i)=>{x.onclick=()=>show(i);x.onkeydown=e=>{if(e.key==='Enter')show(i)}})
dlg.onclick=()=>dlg.close();onkeydown=e=>{if(dlg.open&&['ArrowRight','ArrowLeft'].includes(e.key))show(pos+(e.key==='ArrowLeft'?-1:1))};
document.querySelector('button').onclick=e=>{e.target.textContent=document.body.classList.toggle('mask')?'显示评语':'隐藏评语'};
"""


def csvdata(f):
    with f.open(encoding="utf-8-sig") as inp:
        return list(csv.DictReader(inp))


def start(i, heading, wide=False):
    return f'<section id="p{i}" class="{"wide" if wide else ""}"><header><div><i></i>MIYU　/　秘语设计实验</div><span>{heading}</span><a href="#p1">报告首页　{str(i).zfill(2)}</a></header>'


def end(a, b):
    return f"<footer><span>{a}</span><span>{b}</span></footer></section>"


def picture(path, row, label, model):
    uri = base64.b64encode(path.read_bytes()).decode()
    flags = "、".join(v for v in (row["issues"], row["poststudy"]) if v)
    if not flags and row["cleared"] != "True":
        flags = "待复核"
    grade = row["score"]
    state = flags or "通过"
    if len(state) > 15:
        state = state[:14] + "…"
    return f"""<figure><div class="art"><img tabindex="0" src="data:image/png;base64,{uri}" alt="{escape(model + " · " + label)}"></div><div class="lbl">{label}<span class="{"fail" if flags else ""}">{escape(state)}　{grade} 分</span></div><div class="quote">{escape(row["comment"])}</div></figure>"""


def report(root):
    d = root / "delivery"
    m = load(d / "metrics.json")
    tasks = load(root / "tasks.json")
    trial = csvdata(root / "trials.csv")
    details = csvdata(d / "all-60.csv")
    summary = csvdata(d / "summary.csv")
    nav = (
        '<nav><a href="#p1">总览</a>'
        + "".join(
            f'<a href="#p{i + 2}">{r["name"]}</a>' for i, r in enumerate(summary) if i % 2 == 0
        )
        + '<a href="#p14">用量</a><button>隐藏评语</button></nav>'
    )
    first = start(1, "01　/　同一需求，三种构图")
    first += """<div class="intro"><h1>构图有了差别，<br>好看的选择够多吗？</h1><p>六份原需求，两个模型。每题并排看旧版、直接生成和秘语先构图的三张成稿。失败稿也参与评分。</p></div>"""
    first += "<table><tr><th>选题　/　点击查看</th><th>模型</th><th>0.8 旧版</th><th>本次直接生成</th><th>新版 ①</th><th>②</th><th>③</th><th>三稿均分</th><th>复核后可选</th></tr>"
    for i, r in enumerate(summary):
        entry = [
            r["model"],
            r["old"],
            r["direct"],
            r["first"],
            r["second"],
            r["third"],
            f"<b>{float(r['mean']):.1f}</b>",
            r["cleared"] + " / 3",
        ]
        first += (
            f'<tr class="{"odd" if i // 2 % 2 else ""}"><td><a href="#p{i + 2}">{r["name"]}</a></td>'
            + "".join(f"<td>{v}</td>" for v in entry)
            + "</tr>"
        )
    first += '</table><div class="headlines">'
    for k, model in [("B", "Kimi"), ("D", "Codex")]:
        a = m[k]
        first += f"<p><strong>{model}　{a['old']:.1f} → <em>{a['mean']:.1f}</em></strong>新版三稿全计分。即使每题事后只选最高分，平均也只有 {a['best']:.1f}。旧版和新图由同一题的评委重新盲评。</p>"
    first += "<p><strong>可选两张以上　8 / 12 组</strong>首轮技术检查有 10 组达标。追加断句及必需标题检查后仅余 8 组。可选表示通过这些检查，审美和客户验收另计。</p></div>"
    first += end(
        "六题均已使用过，每题各一轮。每题一位独立 AI 评委，非客户评分。",
        "HTML 版支持点图放大　/　评审与耗时见第 14 页",
    )
    sheets = []
    for i, r in enumerate(summary):
        key = r["task"]
        model = r["model"]
        k = r["arm"]
        t = next(z for z in tasks if z["id"] == key)
        files = paths(root, t)
        rows = {x["code"]: x for x in details if x["task"] == key}
        control = "A" if k == "B" else "C"

        def pic(code, text, images=files, results=rows, title=r["name"] + " · " + model):
            return picture(images[code], results[code], text, title)

        generation = next(z for z in trial if z["arm"] == k and z["task"] == key)
        s = start(
            i + 2,
            model + "　 /　" + str(t["width"]) + " × " + str(t["height"]),
            t["width"] / t["height"] > 1.35,
        )
        s += (
            '<div class="old"><div class="copy"><div class="mk">BRIEF　/　0'
            + str(i // 2 + 1)
            + "</div><h2>"
            + r["name"]
            + "</h2><p>"
            + escape(t["brief"])
            + "</p>"
        )
        s += f'<div class="score"><div class="row"><b>{r["old"]} → {float(r["mean"]):.1f}</b><small>旧版 → 新版均分</small></div></div></div>'
        s += pic(k + "0", "0.8　旧版秘语") + pic(control, "对照　直接生成") + "</div>"
        s += f'<div class="rule"><h3>0.9　先构图，再绘制</h3><small>生成 {round(float(generation["seconds"]))} 秒　 /　原检查通过 {r["technical"]} 张　 /　新增复核后 {r["cleared"]} 张</small></div><div class="grid">'
        s += "".join(pic(k + str(j), f"方向 0{j}") for j in range(1, 4)) + "</div>"
        s += end(
            "各图为实际渲染，等比展示。图下标出 AI 盲评分与技术检查结果。",
            f'<a href="{escape(t["source"])}">公开需求来源 ↗</a>　 /　{model}　 /　{i + 1:02d} of 12',
        )
        sheets.append(s)
    last = start(14, "方法　/　用量与边界")
    last += """<div class="intro"><h1>三张与一张，<br>分别花了多少？</h1><p>按一次完整请求计算，输入含缓存。总生成时间涵盖模型和工具交互，不含之后的盲评与交付复核。不同模型的 Token 口径和缓存策略不同。</p></div>"""
    last += "<table><tr><th>每组六次均值</th><th>每次张数</th><th>输入 Token</th><th>其中缓存</th><th>输出 Token</th><th>耗时 / 秒</th><th>折合每图 / 秒</th></tr>"
    for arm, label, n in [
        ("A", "Kimi　直接生成", 1),
        ("B", "Kimi　先构图", 3),
        ("C", "Codex　直接生成", 1),
        ("D", "Codex　先构图", 3),
    ]:
        mt = m["use_" + arm]
        vals = [
            label,
            n,
            *[f"{mt[k]:,.0f}" for k in ["input", "cached", "output"]],
            f"{mt['seconds']:.1f}",
            f"{mt['seconds'] / n:.1f}",
        ]
        last += "<tr>" + "".join(f"<td>{v}</td>" for v in vals) + "</tr>"
    last += """</table><div class="headlines"><p><strong>比较范围</strong>使用 Kimi Code k3.1-pro 与 Codex gpt-6-astra xhigh。每题用户提示与旧版的 SHA-256 一致，各臂独立运行。直接生成用 HTML，秘语先接收三组内容意图，实测文字后交给模型三个画框。工具与输出数量均有变化。</p><p><strong>评审方法</strong>每题 10 张图随机编号，单独交给一位看不到模型和版本标签的 AI 评委。按需求契合 35、创意 20、可读性 25、完成度 20 打分。每格仅一次，评委同属一个模型家族，不能据此推断稳定偏好。</p><p><strong>补充核查</strong>初测检查缺失、越界、溢出、碰撞、遮挡、对比度及图内字。另用更严的规则回查断句和指定文字。缺双封面与断句会被拦下。独立补测另存，未计入主表。</p></div>"""
    a = m["aborted"]
    last += f'<div class="rule"><p>四次 Kimi 在构图前因浏览器路径失败，另耗输入 {a["input"]:,.0f}、输出 {a["output"]:,.0f}，共 {a["seconds"]:.1f} 秒。<br>修正浏览器位置后原提示再跑。失败尝试及补测都单列，已封存的设计没有重抽。</p></div>'
    last += end(
        "真实公开需求和内部改编题混合，均用于测试。无客户验收或付款含义。", "MIYU DESIGN　 /　0.9"
    )
    doc = (
        '<!DOCTYPE html><html lang="zh"><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>秘语 · 六题前后对照</title><style>'
        + CSS
        + "</style><body>"
        + nav
        + first
        + "".join(sheets)
        + last
        + '<dialog><img alt="大图"><div></div></dialog><script>'
        + JS
        + "</script></body></html>"
    )
    (d / "Miyu-compare.html").write_text(doc)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
