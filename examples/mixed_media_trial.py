"""Synthetic stage rehearsal fixture with decorative and semantic vector paths.

Run python examples/mixed_media_trial.py out/new to write empty.pptx and plan.json.
The small, faint labels and repeated panels are intentional regression inputs.
"""

import sys
from pathlib import Path

from pptx.enum.chart import XL_CHART_TYPE

if __package__:
    from .composition_trial import block, save, scene, text
else:
    from composition_trial import block, save, scene, text

TOPIC = "校园剧社 · 换景排练"
PAPER = "FFFFFF"
ACCENT = "6B375F"
FAINT = "B5B5BC"
PANELS = ("FAE8D8", "E2EEF1", "F2E6F5", "E5EFD9")


def rule():
    return {
        "kind": "vector",
        "name": "页底分隔线",
        "box": [36, 530, 888, 2],
        "paths": [[[0, 0], [888, 0]]],
        "color": ACCENT,
        "stroke": 2,
    }


def arrow(x, y, down):
    paths = [[[0, 9], [46, 9]], [[36, 0], [46, 9], [36, 18]]]
    if down:
        paths = [[[b, a] for a, b in path] for path in paths]
    return {
        "kind": "vector",
        "name": "先后顺序",
        "box": [x, y, 18, 46] if down else [x, y, 46, 18],
        "paths": paths,
        "color": ACCENT,
        "stroke": 2,
    }


def rehearsal():
    pages = []
    for title, note, rows in [
        (
            "第一次合排，换景时谁在等谁？",
            "每位同学只记录自己被迫停下来的那一刻。",
            [
                ("舞台左侧", "桌子撤走后，布景组才发现下一幕还要用它。"),
                ("舞台右侧", "两张长椅外观一样，演员要翻过来找各自的编号。"),
                ("灯光台", "工作人员看不到后台的手势，一直等到有人喊话。"),
                ("音响台", "同一段音乐存了两个版本，开场前还在核对文件名。"),
            ],
        ),
        (
            "把下一幕需要的东西留在手边",
            "每组带一个明确的调整方案进入第二次合排。",
            [
                ("桌子留场", "桌面换一块布就能转场，省去先撤下再搬回的往返。"),
                ("长椅分区", "用不同颜色的贴纸标记左右两区的长椅和存放位置。"),
                ("统一报幕", "场务在台侧确认布景就位后，通过耳机发出灯光口令。"),
                ("音乐定版", "只在播放列表保留确认过的版本，按幕次核对播放顺序。"),
            ],
        ),
    ]:
        layers = [rule()]
        for i, (label, body) in enumerate(rows):
            x, y = 48 + (i % 2) * 444, 143 + (i // 2) * 166
            layers.extend(
                [
                    block(x, y, 420, 146, PANELS[i]),
                    text(label, x + 20, y + 19, 380, 36, 19, ACCENT, bold=True),
                    text(body, x + 20, y + 61, 380, 65, 13),
                ]
            )
        pages.append(scene(len(pages) + 1, title, note, layers, TOPIC, ACCENT, PAPER))

    # Multiple strokes form one arrow. Moving text without preserving these
    # connections could change which crew appears to cue the next action.
    for down, title, rows in [
        (
            False,
            "从落幕到开灯，口令如何传递？",
            [
                ("演员离场", "收尾台词说完后撤到侧台。", "场务接到退场确认。"),
                ("布景就位", "换好桌布，把长椅放在标记处。", "场务向灯光台发出就绪口令。"),
                ("灯光渐亮", "灯光师按下一幕的预设开灯。", "演员按灯光提示入场。"),
            ],
        ),
        (
            True,
            "音效出错时，如何重新接上这一幕？",
            [
                ("暂停播放", "演员停在当前动作，音响师暂停错播的片段。", "场务记下最后一句台词。"),
                (
                    "找回位置",
                    "音响师核对幕次和轨道，演员回到台词前的位置。",
                    "双方确认重来的起点。",
                ),
                (
                    "继续排练",
                    "场务重新发出指令，演出台词和音效依次接入。",
                    "记录员在排练表上注明中断原因。",
                ),
            ],
        ),
    ]:
        layers = []
        for i, (label, action, result) in enumerate(rows):
            if down:
                y = 126 + i * 132
                layers.extend(
                    [
                        block(93, y, 774, 76, PANELS[i]),
                        text(label, 113, y + 18, 145, 40, 14, FAINT, bold=True),
                        text(action, 276, y + 6, 558, 28, 11, FAINT),
                        text(result, 276, y + 38, 558, 26, 10, FAINT),
                    ]
                )
                if i < 2:
                    layers.append(arrow(471, y + 81, True))
            else:
                x = 48 + 310 * i
                layers.extend(
                    [
                        block(x, 156, 244, 286, PANELS[i]),
                        text(label, x + 18, 188, 208, 45, 15, FAINT, bold=True),
                        text(action, x + 18, 244, 208, 74, 11, FAINT),
                        text(result, x + 18, 337, 208, 68, 10, FAINT),
                    ]
                )
                if i < 2:
                    layers.append(arrow(x + 254, 290, False))
        note = "上一个动作完成后再执行下一个动作。"
        pages.append(scene(len(pages) + 1, title, note, layers, TOPIC, ACCENT, PAPER))

    pages.append(
        scene(
            5,
            "哪一幕还需要再排一次？",
            "用第二轮耗时减第一轮耗时。正值说明本次换景多用了一些时间。",
            [
                {"kind": "chart", "index": 1, "box": [48, 142, 558, 310]},
                block(626, 142, 286, 310, PANELS[0]),
                text("第二幕", 646, 173, 242, 38, 14, FAINT, bold=True),
                text("多用 {{v:5:1:1:2}} 秒", 646, 222, 242, 46, 13, FAINT),
                text(
                    "下次单独记录灯光口令和音乐起点，查明等待发生在哪一步。",
                    646,
                    286,
                    242,
                    69,
                    11,
                    FAINT,
                ),
                text("负数表示换景更快。", 646, 374, 242, 32, 10, FAINT),
            ],
            TOPIC,
            ACCENT,
            PAPER,
        )
    )
    return (
        pages,
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        "两轮换景时长之差（秒）",
        ["第一幕", "第二幕", "第三幕"],
        [-11, 6, -4],
    )


if __name__ == "__main__":
    save(Path(sys.argv[1]), rehearsal())
