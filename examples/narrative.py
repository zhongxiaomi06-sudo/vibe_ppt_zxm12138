"""uv run --frozen python examples/narrative.py out/logic-demo"""

import json
import sys
from hashlib import sha256
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt

from miyu import recompose


def main(directory: Path):
    directory.mkdir(parents=True, exist_ok=False)
    source = directory / "source.pptx"
    doc = Presentation()
    doc.slide_width, doc.slide_height = Pt(960), Pt(540)
    page = doc.slides.add_slide(doc.slide_layouts[6])
    page.shapes.add_textbox(
        Pt(30), Pt(40), Pt(800), Pt(100)
    ).text = "排队变长可能有两种原因，来客增加或服务变慢。"
    doc.save(source)
    scene = {
        "page": 1,
        "purpose": "从现象出发，确定要观察的指标",
        "background": "F7F6F0",
        "layers": [
            {
                "kind": "text",
                "text": "同一家店，今天为什么要多等这么久？",
                "box": [42, 30, 875, 85],
                "size": 40,
                "role": "headline",
                "bold": True,
            },
            {
                "kind": "relation",
                "box": [45, 128, 870, 355],
                "origin": "等待时间变长",
                "context": "先排查两个方向",
                "palette": ["20655F", "B93C23"],
                "host_editable": True,
                "links": [
                    {"when": "来客增加", "why": "更多人同时进店", "result": "看每小时客流"},
                    {"when": "出餐变慢", "why": "每单占用时间增加", "result": "看每单耗时"},
                ],
            },
        ],
    }
    plan = {
        "version": "scene/1",
        "source_sha256": sha256(source.read_bytes()).hexdigest(),
        "scenes": [scene],
    }
    (directory / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    result = recompose(source, directory / "revised.pptx", plan)
    print(result["changed"])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
