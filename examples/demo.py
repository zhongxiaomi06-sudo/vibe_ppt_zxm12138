"""Regenerate audited local samples. No network, no live inference."""

import argparse
from pathlib import Path

from data.build import build as statistics
from saturn.build import build as saturn

from miyu import Deck, Project, edit, export_pptx, preview


def project_talk(path):
    recorded = Path(__file__).parent / "project" / "recorded"
    before = Deck.model_validate_json((recorded / "draft.json").read_bytes())
    revised = Deck.model_validate_json((recorded / "revised.json").read_bytes())
    if edit(before, "s2", title=revised.slides[1].title) != revised:
        raise ValueError("录制的改稿范围不符")
    p = Project.create(path, before)
    p.commit(revised)
    # Clearly separate the model's two revisions and the host's final copy edit.
    polished = edit(
        revised,
        "s1",
        kicker="MIYU     /     ENGINEERING",
        body="换了题目，幻灯片却纹丝不动。\n我们从这里开始重做秘语 PPT。",
    )
    polished = edit(
        polished,
        "s2",
        kicker="THE PROTOTYPE",
        body="进度条由定时器驱动，标题则直接写在页面代码里。",
    )
    polished = edit(
        polished,
        "s3",
        kicker="THE WORKFLOW",
        title="从原始资料到可编辑的幻灯片",
        body="模型决定讲述顺序，排版程序负责生成文件。",
        items=[
            {"label": "读取材料", "text": "为每段资料分配来源标识。"},
            {"label": "组织内容", "text": "本地模型组织各页提纲。"},
            {"label": "导出文件", "text": "生成文字框和可编辑图表。"},
        ],
    )
    polished = edit(
        polished,
        "s4",
        kicker="LIVE DEMO",
        title="改完一页，其他页还在吗？",
        body="把第二页标题换成一个问题。\n关闭项目，重新打开，逐页核对其余内容。",
    )
    p.commit(polished)
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("out/demo"))
    parser.add_argument("--pdf", action="store_true")
    args = parser.parse_args()
    args.directory.mkdir(exist_ok=False, parents=True)
    for name, creator in [("saturn", saturn), ("data", statistics), ("project", None)]:
        base = args.directory / name
        path = base.with_suffix(".miyu")
        project = Project.create(path, creator()) if creator else project_talk(path)
        print(export_pptx(project.deck, base.with_suffix(".pptx")), flush=True)
        if args.pdf:
            print(preview(base.with_suffix(".pptx")), flush=True)


if __name__ == "__main__":
    main()
