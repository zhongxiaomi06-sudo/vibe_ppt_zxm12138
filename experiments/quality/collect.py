"""Seal the first independent Kimi Code samples before revealing either arm."""

import argparse
import importlib.util
import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = json.loads((HERE / "cases.json").read_text())
TOOL = """串行追加 UTF-8 HTML 到同一空 index.html，不要 Markdown 围栏，写完调用 finish。
交付格式为单个静态 HTML，内联 CSS，可用内联 SVG，不支持脚本、外部资源或动画。
唯一 main 为指定宽高的画布，左上角位于原点。请把独立信息单元作为 main 的直接子元素，标记 data-role，值为 title、subtitle、body、label、metric、visual、step、meta、source、brand、decor 或 background。关联单元可用相同 data-group。每个单元的位置、样式、内容由你定义。"""


def helper(name):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "latin-ui" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def submission(row):
    return (
        f"独立设计并完成一张 {row['width']}×{row['height']} 像素的成品。{row['brief']}请使用提供的工具交付，所有视觉决定由你完成。",
        TOOL,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("side", choices=("left", "right"))
    parser.add_argument("--commissions", action="store_true")
    parser.add_argument("--cases", type=Path)
    args = parser.parse_args()
    if args.commissions:
        TASKS = json.loads((HERE / "commissions.json").read_text())
    if args.cases:
        TASKS = json.loads(args.cases.read_text())
    live = helper("run")
    failed = False
    for i, row in enumerate(TASKS):
        if i:
            time.sleep(4)
        arm = "A" if (i % 2 == 0) == (args.side == "left") else "B"
        status = live.launch(arm, args.out / row["id"] / arm, static_task=submission(row))
        failed = failed or bool(status)
    raise SystemExit(int(failed))
