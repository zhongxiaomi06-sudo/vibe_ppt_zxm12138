"""Generate two offline, deliberately repetitive scene/1 inputs for layout regression.

Run ".venv/bin/python examples/composition_trial.py out/v5/trials". The resulting
directories contain only an empty source with one native chart and the page plan.
All data are synthetic. No model, network, private source or engine settings are used.
"""

import json
import re
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt

INK = "24263B"
PAPER = "FFFFFF"
CLAY = "94401B"
INDIGO = "3B49AD"


def text(content, x, y, w, h, size, color=INK, role="body", bold=False, align="left"):
    return {
        "kind": "text",
        "text": content,
        "box": [x, y, w, h],
        "size": size,
        "color": color,
        "role": role,
        "bold": bold,
        "align": align,
    }


def block(x, y, w, h, color):
    return {"kind": "rect", "box": [x, y, w, h], "color": color}


def scene(number, title, note, layers, topic, accent, paper):
    # All interior pages intentionally share heading geometry. Some pages also
    # repeat the same body while others use genuinely different structures.
    return {
        "page": number,
        "purpose": title,
        "background": paper,
        "notes": f"模拟案例。{note}",
        "layers": [
            text(topic, 48, 24, 630, 22, 13, accent, "caption", True),
            text(title, 48, 59, 864, 62, 36, INK, "headline", True),
            *layers,
            text("离线演示样例 · 全部记录为模拟数据", 48, 494, 708, 21, 12, INK, "source"),
            text(str(number), 850, 494, 62, 21, 12, INK, "caption", align="right"),
        ],
    }


def cover(topic, headline, question, color):
    return {
        "page": 1,
        "purpose": question,
        "background": color,
        "notes": "本次报告用一组模拟数据讨论决策。" + question,
        "layers": [
            text(topic, 54, 67, 820, 35, 18, PAPER, "caption"),
            text(headline, 50, 172, 852, 100, 58, PAPER, "headline", True),
            text(question, 54, 296, 820, 58, 23, PAPER),
            text("教学演示 · 模拟数据", 54, 470, 500, 30, 14, PAPER, "source"),
        ],
    }


def museum():
    topic = "博物馆 · 首次到访者观察"
    pages = [cover(topic, "一张票，四个岔路口", "走进一座陌生的展馆，观众在哪里开始犹豫？", CLAY)]
    # Three walls of equally weighted cards. The content evolves from
    # observations to interventions to measurements, but the raw layout does not.
    walls = [
        (
            "在入口和转角，观众最容易停下来问路",
            "请跟着一位初次到访者从进门走到纪念品店。",
            [
                ("门外", "临展海报盖住了入口箭头。排队区和取票区又都挂着同色的旗子。"),
                ("大厅", "取票机背对入口，第一次来的观众要绕到柜台旁，才能看到操作界面。"),
                ("楼梯口", "向左走会到临展，向右走才是常设展。站在分叉处只能看到楼层编号。"),
                ("出口", "参观结束后，观众要原路折返找寄存柜，容易撞上刚进馆的人。"),
            ],
        ),
        (
            "把提示移到决定方向之前",
            "每个改动都对应一个可以在现场观察的动作。",
            [
                ("看见入口", "将海报移到入口侧墙，排队线和取票线分别标明目的地，不单靠颜色区分。"),
                ("找到取票机", "调整机器朝向，让第一次进馆的观众从门口就能确认在哪里取票。"),
                ("选对楼梯", "在楼梯前放一张平面图，补上两个展厅的名称和各自所在的楼层。"),
                ("顺路取包", "在最后一个展厅前预告寄存区的位置，减少出口逆行和折返。"),
            ],
        ),
        (
            "试行一天后，哪些行为值得复看？",
            "各区域各观察一小时。相同动作只记一次，避免把一次咨询拆成多次。",
            [
                ("驻足", "只记录面向指示牌、停留超过十秒并开始寻找其他方向的观众。"),
                ("问路", "按出发点记录每次询问，同行的几个人如果一起问路，只计一次。"),
                ("折返", "观察进入错误通道后原路返回的行为，剔除主动回看展品的情况。"),
                ("错过服务点", "从大厅出口回到取票机的观众单独计数，避免与展厅折返混在一起。"),
            ],
        ),
    ]
    for number, (title, note, rows) in enumerate(walls, 2):
        layers = []
        for i, (head, body) in enumerate(rows):
            x, y = 48 + i % 2 * 443, 143 + i // 2 * 168
            layers.extend(
                [
                    block(x, y, 421, 148, PAPER),
                    block(x, y, 6, 148, CLAY),
                    text(head, x + 20, y + 12, 380, 38, 22, CLAY, "body", True),
                    text(body, x + 20, y + 56, 380, 77, 15),
                ]
            )
        pages.append(scene(number, title, note, layers, topic, CLAY, "F5EEE7"))

    steps = []
    for i, (head, body) in enumerate(
        [
            ("入口取样", "给第一次到访的观众一张任务单，记录进馆时刻。"),
            ("沿途观察", "在四个点记录问路与折返，观察员不主动指路。"),
            ("出口访谈", "请观众回忆最难走的一段路，并在平面图上标记。"),
        ]
    ):
        x = 48 + 310 * i
        steps.extend(
            [
                block(x, 164, 244, 256, PAPER),
                text(head, x + 16, 186, 212, 54, 25, CLAY, "body", True),
                text(body, x + 16, 262, 212, 115, 17),
            ]
        )
        if i < 2:
            steps.append(text("→", x + 250, 250, 54, 70, 36, CLAY, align="center"))
    pages.append(
        scene(
            5,
            "从任务单到出口访谈，怎样跟完一次参观？",
            "三步连成同一次访问。访谈要在任务结束后进行，避免改变观众的行动。",
            steps,
            topic,
            CLAY,
            "F5EEE7",
        )
    )
    pages.append(
        scene(
            6,
            "大厅问路减少，出口却增加了",
            "记录的是相同观察时长下两次问路次数的差。负数表示问路减少，正数表示增加。客流量还需单独核对。",
            [
                {
                    "kind": "chart",
                    "box": [42, 151, 537, 301],
                    "index": 1,
                    "colors": [INK, CLAY, "98603A"],
                },
                text("{{v:6:1:1:4}} 次", 608, 176, 296, 102, 66, CLAY, "figure", True),
                text("出口比试行前多出的问路次数", 608, 284, 296, 60, 18, INK, "body", True),
                text(
                    "下一轮请站在出口观察，确认观众是否看得见寄存柜的方向。", 608, 357, 290, 90, 16
                ),
            ],
            topic,
            CLAY,
            "F5EEE7",
        )
    )
    return (
        pages,
        XL_CHART_TYPE.BAR_CLUSTERED,
        "试行后比试行前问路次数的变化",
        ["门外", "大厅", "楼梯口", "出口"],
        [-3, -8, 0, 5],
    )


def builds():
    topic = "开源项目 · 持续集成周报"
    pages = [
        cover(
            topic, "一次构建要等多久？", "从提交代码到拿到测试结果，先看哪段时间可以省下来？", INK
        )
    ]
    for num, (title, figure, unit, cards) in enumerate(
        [
            (
                "周一的慢构建，先看排队",
                "{{v:7:1:1:1}}",
                "分钟 · 周一耗时",
                [
                    ("排队", "共享执行器满载，等待分配用了八分钟。"),
                    ("安装", "下载依赖并核对版本，共用了六分钟。"),
                    ("执行", "编译和回归测试一共用了四分钟。"),
                ],
            ),
            (
                "周三的提速来自更短的队列",
                "{{v:7:1:1:3}}",
                "分钟 · 周三耗时",
                [
                    ("错峰执行", "把定时检查移到午后，提交任务只排了三分钟。"),
                    ("缓存失效", "锁文件变化触发了重新安装，这一段仍需六分钟。"),
                    ("测试范围", "沿用相同的回归任务，编译和测试合计四分钟。"),
                ],
            ),
            (
                "周五的缓存让安装少等三分钟",
                "{{v:7:1:1:5}}",
                "分钟 · 周五耗时",
                [
                    ("队列保持稳定", "提交后等待分配的时间与周三相同，仍是三分钟。"),
                    ("依赖命中", "锁文件没有变化，恢复缓存并校验依赖耗时三分钟。"),
                    ("回归任务", "编译和测试总计四分钟，没有删减用例。"),
                ],
            ),
        ],
        2,
    ):
        layers = [
            block(46, 147, 298, 309, INDIGO),
            text(figure, 66, 210, 255, 104, 80, PAPER, "figure", True),
            text(unit, 66, 330, 253, 52, 19, PAPER),
        ]
        for i, (head, body) in enumerate(cards):
            y = 147 + 109 * i
            layers.extend(
                [
                    block(368, y, 544, 91, PAPER),
                    text(head, 390, y + 8, 493, 29, 19, INDIGO, "body", True),
                    text(body, 390, y + 39, 493, 44, 15),
                ]
            )
        pages.append(
            scene(
                num,
                title,
                "这是当日的一次基准运行。" + "".join(c[1] for c in cards),
                layers,
                topic,
                INDIGO,
                "EBEFF8",
            )
        )
    comparison = []
    for i, (head, body, limit) in enumerate(
        [
            (
                "每次重装",
                "每次都下载并核对依赖，便于独立复现失败任务。",
                "网络波动会拉长等待时间。",
            ),
            (
                "优先复用",
                "先对照锁文件，匹配时恢复依赖，失败时回到完整安装。",
                "需要维护缓存过期和清理规则。",
            ),
        ]
    ):
        x = 48 + 442 * i
        comparison.extend(
            [
                block(x, 155, 422, 291, PAPER),
                text(head, x + 26, 174, 369, 55, 26, INDIGO, "body", True),
                text(body, x + 26, 244, 369, 95, 19),
                text(limit, x + 26, 362, 369, 60, 16, INK, "caption"),
            ]
        )
    pages.append(
        scene(
            5,
            "安装方式的差别在于何时复用依赖",
            "保持测试内容相同，仅比较两种安装方式。",
            comparison,
            topic,
            INDIGO,
            "EBEFF8",
        )
    )
    steps = []
    for i, item in enumerate(
        ["读取锁文件版本和运行环境", "匹配已保存的缓存记录", "恢复后检查完整性，失败则重装"]
    ):
        y = 132 + i * 123
        steps.extend(
            [
                block(130, y, 700, 78, PAPER),
                text(item, 155, y + 10, 650, 58, 21, INK, align="center"),
            ]
        )
        if i < 2:
            steps.append(text("↓", 455, y + 78, 50, 45, 27, INDIGO, align="center"))
    pages.append(
        scene(
            6,
            "只在校验通过后复用缓存",
            "每一步都有明确的输入，下一步依赖上一步的结果。",
            steps,
            topic,
            INDIGO,
            "EBEFF8",
        )
    )
    pages.append(
        scene(
            7,
            "周五用时最短，仍需分清排队与安装",
            "每个工作日选取一次基准运行。五个点不能代表每次提交的等待时间，后续还要收集更多记录。",
            [
                {"kind": "chart", "box": [44, 139, 580, 323], "index": 1},
                text(
                    "{{v:7:1:1:1}} → {{v:7:1:1:5}}", 651, 164, 258, 98, 43, INDIGO, "figure", True
                ),
                text("分钟", 653, 269, 245, 34, 19),
                text(
                    "每个工作日选取一次基准运行。下周将分别记录排队、依赖安装与执行耗时。",
                    653,
                    322,
                    244,
                    129,
                    16,
                ),
            ],
            topic,
            INDIGO,
            "EBEFF8",
        )
    )
    return (
        pages,
        XL_CHART_TYPE.LINE,
        "单次基准运行耗时（分钟）",
        ["周一", "周二", "周三", "周四", "周五"],
        [18, 16, 13, 14, 10],
    )


def canonical_package(data):
    """Remove clock-dependent metadata in both the deck and embedded workbook."""
    out = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(out, "w") as dst:
        for name in sorted(src.namelist()):
            payload = src.read(name)
            if name.endswith(".xlsx"):
                payload = canonical_package(payload)
            elif name == "docProps/core.xml":
                payload = re.sub(
                    rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2000-01-01T00:00:00Z", payload
                )
            dst.writestr(ZipInfo(name), payload, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def save(folder, case):
    pages, kind, series, labels, values = case
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(960), Pt(540)
    for _ in pages:
        page = prs.slides.add_slide(prs.slide_layouts[6])
        page.notes_slide.notes_text_frame.text = ""
    data = CategoryChartData()
    data.categories = labels
    data.add_series(series, values)
    prs.slides[-1].shapes.add_chart(kind, 0, 0, Pt(960), Pt(540), data)
    buffer = BytesIO()
    prs.save(buffer)
    source = canonical_package(buffer.getvalue())
    plan = {"version": "scene/1", "source_sha256": sha256(source).hexdigest(), "scenes": pages}
    folder.mkdir(parents=True, exist_ok=True)
    for name, payload in [
        ("empty.pptx", source),
        ("plan.json", json.dumps(plan, indent=2, ensure_ascii=False).encode()),
    ]:
        target = folder / name
        if target.exists() and target.read_bytes() == payload:
            continue
        with target.open("xb") as f:
            f.write(payload)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    save(root / "museum", museum())
    save(root / "builds", builds())
