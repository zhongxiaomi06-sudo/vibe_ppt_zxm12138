"""Build the supplement without overwriting any main sample."""

import base64
import sys
from pathlib import Path
from statistics import mean

from evaluate import load
from gallery import CSS, end, start
from scores import write


def build(root):
    out = root / "delivery"
    pages = []
    data = []
    for case, model, title in [
        ("socialB", "Kimi Code", "高个女性社媒图"),
        ("marketD", "Codex xhigh", "海岸手作市集"),
        ("marketB", "Kimi Code", "海岸手作市集"),
    ]:
        ratings = root / f"check-ratings-{case}.json"
        if not ratings.exists():
            continue
        order = load(root / f"order-{case}.json")
        by_key = {}
        for n, (key, row) in enumerate(zip(order, load(ratings), strict=True), 1):
            stat = {
                "task": case,
                "key": key,
                "n": n,
                "score": sum(row[:4]),
                "fit": row[0],
                "composition": row[1],
                "reading": row[2],
                "finish": row[3],
                "comment": row[4],
            }
            data.append(stat)
            by_key[key] = stat
        base = case[-1] + "0"
        control = "A" if case[-1] == "B" else "C"

        def entry(keys, cells=by_key, sample=case):
            result = ""
            nums = []
            for key in keys:
                r = cells[key]
                nums.append(r["score"])
                png = root / "diagnosis" / sample / ("{:02d}.png".format(r["n"]))
                uri = base64.b64encode(png.read_bytes()).decode()
                result += f"""<figure><div class="art"><img src="data:image/png;base64,{uri}" alt="{key}"></div><div class="lbl"><span>{r["comment"]}</span>{r["score"]}</div></figure>"""
            return result, mean(nums)

        old, a = entry([case[-1] + x for x in "123"])
        new, b = entry(["new" + x for x in "123"])
        print(case, round(a, 1), round(b, 1), by_key[base]["score"], by_key[control]["score"])
        p = start(len(pages) + 1, model + "　/　" + title)
        p += f'<div class="row"><h2>构图修订前后　{a:.1f} → {b:.1f} 分</h2><div>本轮重评　 /　0.8 旧版 {by_key[base]["score"]} 分　 ·　直接生成 {by_key[control]["score"]} 分</div></div>'
        p += '<h3>第一次　/　先分图文主次与方位</h3><div class="grid">' + old + "</div>"
        p += (
            '<h3>补测　/　增加跨栏、图文分置、字距与断句检查</h3><div class="grid">'
            + new
            + "</div>"
        )
        p += end(
            "每题 8 张匿名重评，另换 AI 评委。分数只在本页内比较。",
            "连接恢复后首份完整稿" if case == "marketB" else "同一提示重新独立生成",
        )
        pages.append(p)
    p = start(4, "Codex xhigh　/　双出版物")
    p += '<div class="intro"><h1>双封面补测未交稿</h1><p>下方三张是初测原图。第一张有两册，后两张各缺一册。补测没有封存任何完整稿。</p></div><div class="grid">'
    for i in (1, 2, 3):
        raw = (root / "checked" / "publications" / "D" / str(i) / "index.png").read_bytes()
        uri = base64.b64encode(raw).decode()
        caption = ["两册俱全", "缺少社区声音", "缺少区域观点"][i - 1]
        p += f'<figure><div class="art"><img src="data:image/png;base64,{uri}" alt="初测"></div><div class="lbl">初测 0{i}　{caption}</div></figure>'
    p += '</div><div class="headlines"><p><strong>锁定之前查缺项</strong>把需求中明示的系列名、两个分册名、概念标注绑定到每个方向。增加文字冲突检查，未通过的插图不会被锁定。</p><p><strong>失败保留</strong>补测完成了规划，四次绘图调用均未锁定。记录只含错误类型，无法确认每次失败的具体原因。没有替它补图，也不计作通过。</p><p><strong>四组补测，三组交稿</strong>市集两组和社媒一组各完成三张。Kimi 市集另有一次连接失败。补测针对已知问题，不能替代六题主实验或证明对新客户的效果。</p></div>'
    pages.append(p + end("补测没有加入主表均分。独立采样可能产生差异。", "MIYU DESIGN　/　0.9"))
    css = (
        CSS
        + """section{margin:0} .grid .art{height:381px}.grid{margin-top:12px;margin-bottom:17px}.lbl{margin-top:5px}.lbl span{font-size:18px;color:#183231}"""
    )
    doc = (
        '<!DOCTYPE html><meta charset="utf-8"><title>秘语 · 构图修订补测</title><style>'
        + css
        + "</style>"
        + "".join(pages)
    )
    (root / "diagnostic.html").write_text(doc)
    write(out / "diagnostic-rating.csv", data)


if __name__ == "__main__":
    build(Path(sys.argv[1]))
