"""Command-line boundary for processes that don't embed Python."""

import argparse
import json
import sys
from pathlib import Path
from typing import get_args

from .agent import revise
from .compose import compose
from .jobs import prepare, resume
from .models import Deck, Theme
from .preview import preview
from .project import Project, edit, move, remove, retheme
from .render import export_pptx, preflight
from .sources import read_sources


def _surface_options(parser, *, query=False):
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--observe", action="store_true", help="仅复核静态平面原稿，保留问题")
    mode.add_argument("--optimize", action="store_true", help="复核、排版并择优，保留原稿和报告")
    parser.add_argument(
        "--size", type=int, nargs=2, metavar=("宽", "高"), help="指定静态平面画幅，单位像素"
    )
    if not query:
        parser.add_argument(
            "--budget", type=int, help="每个平面最多渲染 1–16 次，默认 8，观察模式仅一次"
        )


def _parser():
    def composition_options(command):
        command.add_argument(
            "--hold-for-review", action="store_true", help="等待宿主复核构思后开放绘制"
        )
        command.add_argument(
            "--scope", type=Path, help="交付范围 JSON，声明独立创意数与内容保留规则"
        )
        command.add_argument("--layout-revision", type=int, choices=(3, 4), default=4)
        command.add_argument(
            "--material", choices=("flat", "cotton", "fibre", "screen"), default="flat"
        )

    parser = argparse.ArgumentParser(prog="miyu", description="秘语设计引擎 · 平面、空间与原生文稿")
    subs = parser.add_subparsers(dest="action", required=True)
    from .proof import register

    register(subs)
    default_root = Path.home() / "Documents" / "Miyu"
    p = subs.add_parser("composer-mcp", help="为一个独立设计任务提供先构图再制图的 MCP 服务")
    composition_options(p)
    p.add_argument("--brief", type=Path)
    p.add_argument("--require", action="append", default=[])
    p.add_argument("--size", type=int, nargs=2, required=True)
    p.add_argument("--root", type=Path, required=True)
    p = subs.add_parser("directions", help="规划、插图、封存和验证同一需求的三个方向")
    cmd = p.add_subparsers(dest="stage", required=True)
    start = cmd.add_parser("plan")
    composition_options(start)
    start.add_argument("--brief", type=Path)
    start.add_argument("--require", action="append", default=[])
    start.add_argument("source", type=Path)
    start.add_argument("--size", type=int, nargs=2, required=True)
    start.add_argument("-o", "--output", type=Path, required=True)
    adapt = cmd.add_parser("adapt", help="复用已封存的一稿，按尺寸分别验证")
    adapt.add_argument("folder", type=Path)
    adapt.add_argument("--slot", type=int, choices=(1, 2, 3), required=True)
    adapt.add_argument("--size", type=int, nargs=2, action="append", required=True)
    adapt.add_argument("--brief", type=Path)
    adapt.add_argument("-o", "--output", type=Path, required=True)
    review = cmd.add_parser("review", help="只核验已看到的原图与原报告，保留原稿")
    review.add_argument("folder", type=Path)
    review.add_argument("--key", required=True, help="首次 proof 时取得的 proof_key")
    review.add_argument("--reviews", type=Path, required=True)
    review.add_argument("--lock", type=int, action="append", default=[], choices=(1, 2, 3))
    gate = cmd.add_parser("review-plan", help="在绘制前核对约定和两份独立构思评阅")
    gate.add_argument("folder", type=Path)
    gate.add_argument("--key", required=True)
    gate.add_argument("--reviews", type=Path, required=True)
    gate.add_argument("--lock", type=int, action="append", default=[], choices=(1, 2, 3))
    for k in ("draw", "finish", "proof"):
        sub = cmd.add_parser(k)
        sub.add_argument("folder", type=Path)
        if k == "draw":
            sub.add_argument("slot", type=int, choices=(1, 2, 3))
            sub.add_argument("svg", type=Path)
        if k == "proof":
            sub.add_argument("--reviews", type=Path, help="两个阶段的逐对评阅 JSON")
            sub.add_argument("--lock", type=int, action="append", default=[], choices=(1, 2, 3))
            sub.add_argument("--brief", type=Path)
            sub.add_argument("-o", "--output", type=Path, required=True)
    p = subs.add_parser("contract", help="按目标查询短接口")
    p.add_argument("target", choices=("surface", "space", "slides"))
    _surface_options(p, query=True)
    p = subs.add_parser("runtime", help="导出离线运行库")
    p.add_argument("target", choices=("surface", "space"))
    p.add_argument("-o", "--output", type=Path, required=True)
    p = subs.add_parser(
        "make",
        help="打包 HTML、复核静态平面或生成原生文稿",
        description="默认只打包网页。surface 复核接收结构化 JSON 或宿主可信的静态 HTML。",
    )
    p.add_argument("target", choices=("surface", "space", "slides"))
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--evidence", type=Path, help="宿主提供的图表证据 JSON")
    p.add_argument("--proof", action="store_true", help="用本机 LibreOffice 复核 slides")
    _surface_options(p)
    p = subs.add_parser(
        "design-mcp",
        help="启动两工具设计服务",
        description="默认兼容旧版网页打包。启用观察或优化后仅接收 surface 和 slides 的结构化 JSON。",
    )
    p.add_argument("--root", type=Path, default=default_root / "Design")
    p.add_argument("--evidence", type=Path)
    p.add_argument("--proof", action="store_true")
    _surface_options(p)
    for key, desc in (("review-ui", "复核桌面和移动端"), ("extract", "导出 GLB 和材质快照")):
        p = subs.add_parser(key, help=desc + "，仅限可信本地 HTML")
        p.add_argument("site", type=Path)
        p.add_argument("-o", "--output", type=Path, required=True)
    p = subs.add_parser("nameplates", help="用活动信息和名单生成可编辑名牌、印刷 PDF 与渲染审查")
    p.add_argument("brief", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--compare", action="store_true", help="保留固定单行布局作对照")
    visuals = p.add_mutually_exclusive_group()
    visuals.add_argument("--reference", type=Path, help="从本地活动海报采样强调色")
    visuals.add_argument("--style", type=Path, help="复用上次导出的样式文件")
    p = subs.add_parser("impose", help="把 2∶1 单面 PDF 拼成每人一张的 A4 三折桌牌")
    p.add_argument("source", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True)
    p = subs.add_parser("inspect", help="读取可信本地稿的页文和图表序列，用于规划构图")
    p.add_argument("source", type=Path)
    p = subs.add_parser("assess", help="只读检查可编辑演示文稿的构图、文字与数据")
    p.add_argument("source", type=Path)
    p.add_argument("--pdf", type=Path, help="核对既有 PDF 的渲染及图表方向")
    p = subs.add_parser("recompose", help="用内容计划重构指定页面，保留原始可编辑图表")
    p.add_argument("source", type=Path)
    p.add_argument("plan", type=Path)
    p.add_argument("-o", "--output", type=Path, required=True)
    p.add_argument("--pdf", action="store_true", help="同时渲染可信的本地演示文稿")
    policy = p.add_mutually_exclusive_group()
    policy.add_argument("--exact", action="store_true", help="保留场景坐标，不做自动构图调整")
    policy.add_argument(
        "--optimize", action="store_true", help="在本机渲染原排版与候选方案，逐页择优并同时输出 PDF"
    )
    subs.add_parser("scene-schema", help="逐页设计计划的 JSON Schema")
    p = subs.add_parser("mcp", help="以 stdio 为模型宿主提供本地工具")
    p.add_argument("--root", type=Path, default=default_root)
    p.add_argument("--verify", action="store_true", help="创建和编辑必须通过 Impress 渲染检查")
    p = subs.add_parser("studio", help="在本机打开可信 PPTX，预览、对照、改版或新建")
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--root", type=Path, default=default_root / "Studio")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--preset", help="初次打开时自动重排，例如 auto 或 杂志风")
    p = subs.add_parser("ask", help="用中文重排已有 PPTX，或用本地模型从材料制作新演示")
    p.add_argument("instruction")
    p.add_argument("--source", type=Path, action="append", required=True)
    p.add_argument("--model", help="新建时使用的本机 Ollama 模型")
    p.add_argument("-o", "--output", type=Path, help="默认保存在 ~/Documents/Miyu 下")
    p.add_argument("--pdf", action="store_true", help="仅用于从资料新建演示")
    subs.add_parser("schema", help="输出文稿 JSON Schema")
    for name, desc in [
        ("build", "编译 Markdown 或 Deck JSON，可保存项目"),
        ("design", "本地模型选取原文，构图并导出可编辑的演示"),
        ("generate", "请本地模型起草并持久化任务"),
        ("retry", "重跑失败任务或从完成记录恢复项目"),
        ("explain", "列出逐页构图候选、字号与不适用原因"),
        ("show", "查看已保存的页面、来源和修订号"),
        ("export", "从项目导出 PPTX"),
        ("edit", "按页 ID 提交 JSON 字段补丁"),
        ("revise", "让本地模型只修改指定页"),
        ("move", "移动页面到指定位置，从 1 开始"),
        ("remove", "移除指定页，可撤销"),
        ("theme", "更换视觉主题"),
        ("undo", "撤销"),
        ("redo", "重做"),
    ]:
        p = subs.add_parser(name, help=desc)
        if name == "build":
            p.add_argument("input", type=Path)
            p.add_argument("--save", type=Path)
        elif name == "retry":
            p.add_argument("job", type=Path)
            p.add_argument("project", type=Path)
        else:
            p.add_argument("project", type=Path)
        if name in ("build", "export", "design"):
            p.add_argument("-o", "--output", required=True, type=Path)
            p.add_argument("--pdf", action="store_true", help="使用 LibreOffice 生成同名 PDF")
            p.add_argument("--font", help="东亚字体名称")
        if name in ("build", "generate", "theme", "design"):
            p.add_argument("--theme", choices=get_args(Theme), required=name == "theme")
        if name in ("generate", "retry", "revise", "design"):
            p.add_argument("--model", help="本地 Ollama 模型名称，默认读取 MIYU_MODEL")
        if name in ("generate", "design"):
            p.add_argument("--brief", required=True)
            p.add_argument("--source", type=Path, action="append", default=[])
        if name in ("edit", "revise", "move", "remove"):
            p.add_argument("slide_id")
        if name == "edit":
            p.add_argument("patch", help='例如 {"title":"新标题"}')
        if name == "revise":
            p.add_argument("instruction")
        if name == "move":
            p.add_argument("position", type=int)
        if name in ("edit", "move", "remove", "theme", "undo", "redo", "revise"):
            p.add_argument("--if-revision", type=int)
        if name == "show":
            p.add_argument("--full", action="store_true", help="输出完整 Deck JSON，含原文和图片")
    return parser


def _project_name(path: Path):
    if path.suffix != ".miyu":
        raise ValueError("请指定 .miyu 项目名")
    if path.exists():
        raise FileExistsError(f"项目已存在，请使用新文件名或打开 {path}")


def _summary(project: Project):
    deck = project.deck
    return {
        "revision": project.revision,
        "title": deck.title,
        "theme": deck.theme,
        "can_undo": project.can_undo,
        "can_redo": project.can_redo,
        "slides": [s.model_dump(include={"id", "title", "layout", "refs"}) for s in deck.slides],
        "sources": [s.model_dump(include={"id", "label"}) for s in deck.sources],
    }


def _export(deck, args):
    pptx = export_pptx(deck, args.output, font=args.font)
    info = {"pptx": str(pptx), "pages": len(deck.slides)}
    if args.pdf:
        info["pdf"] = str(preview(pptx))
        if deck.direction:
            from .critique import critique

            check = critique(info["pdf"], pptx)
            info["warnings"] = check["warnings"]
            if not check["ok"]:
                raise RuntimeError("文件已生成，但渲染检查未通过。" + "，".join(check["errors"]))
    return info


def execute(a):
    op = a.action
    if op == "proof":
        from .proof import run_proof

        return run_proof(a)
    if op == "directions":
        from .composition_mcp import Session
        from .directions import assess_directions

        if a.stage == "plan":
            if a.output.exists() or a.output.is_symlink():
                raise FileExistsError("请为新构图指定新目录")
            return Session(
                a.output,
                tuple(a.size),
                brief=a.brief.read_text() if a.brief else "",
                required=a.require,
                scope=json.loads(a.scope.read_bytes()) if a.scope else None,
                hold_for_review=a.hold_for_review,
                layout_revision=a.layout_revision,
                material=a.material,
            ).plan(json.loads(a.source.read_text()))
        if a.stage == "review":
            from .creative_review import review_proof

            return review_proof(a.folder, a.key, json.loads(a.reviews.read_text()), locked=a.lock)
        if a.stage == "adapt":
            from .adaptations import adapt_artwork

            return adapt_artwork(
                a.folder,
                a.slot,
                [tuple(size) for size in a.size],
                a.output,
                brief=a.brief.read_text() if a.brief else "",
            )
        if a.stage == "proof":
            return assess_directions(
                a.folder,
                a.output,
                brief=a.brief.read_text() if a.brief else "",
                reviews=json.loads(a.reviews.read_text()) if a.reviews else (),
                locked=a.lock,
            )
        meta = json.loads((a.folder / "plans.json").read_text())
        session = Session(a.folder, tuple(meta[0]["size"]))
        if a.stage == "review-plan":
            return session.review_plan(a.key, json.loads(a.reviews.read_text()), locked=a.lock)
        if a.stage == "draw":
            return session.draw(a.slot, a.svg.read_text())
        return session.finish()
    if op in ("review-ui", "extract"):
        from .inspect_ui import inspect_ui

        return inspect_ui(a.site, a.output, extract=op == "extract")
    if op in ("contract", "runtime", "make"):
        from .engine import build, contract, export_runtime

        if op == "contract":
            return {
                "target": a.target,
                "help": contract(a.target, optimize=a.optimize, observe=a.observe, size=a.size),
            }
        if op == "runtime":
            return export_runtime(a.output, a.target)
        # Keep the original line endings for the source digest in review reports.
        raw = a.source.read_bytes().decode("utf-8")
        evidence = json.loads(a.evidence.read_bytes()) if a.evidence else None
        content = json.loads(raw) if a.target == "slides" else raw
        return build(
            a.target,
            content,
            a.output,
            evidence=evidence,
            proof=a.proof,
            optimize=a.optimize,
            observe=a.observe,
            size=a.size,
            budget=a.budget,
        )
    if op == "nameplates":
        from .identity import Brief, Style
        from .nameplates import nameplates

        data = Brief.model_validate_json(a.brief.read_bytes())
        style = Style.model_validate_json(a.style.read_bytes()) if a.style else None
        return nameplates(data, a.output, reference=a.reference, style=style, compare=a.compare)
    if op == "impose":
        from .impose import impose

        return impose(a.source, a.output)
    if op == "assess":
        from .critique import critique
        from .design_audit import assess
        from .quantity_audit import screen_claims

        if a.pdf:
            return critique(a.pdf, a.source)
        return {"design": assess(a.source), "claims": screen_claims(a.source)}
    if op in ("inspect", "recompose", "scene-schema"):
        from .narrative import Narrative, inspect_source, read_plan, recompose

        if op == "inspect":
            return inspect_source(a.source)
        if op == "scene-schema":
            return Narrative.model_json_schema()
        from .preview import preview_native

        if a.optimize:
            from .visual_selection import refine

            return {"pptx": str(a.output), **refine(a.source, a.output, read_plan(a.plan))}
        pdf = a.output.with_suffix(".pdf")
        if a.pdf and (pdf.is_symlink() or pdf.exists()):
            raise FileExistsError("PDF 已存在，请选择新路径")
        result = recompose(a.source, a.output, read_plan(a.plan), adaptive=not a.exact)
        if a.pdf:
            result["pdf"] = str(preview_native(a.output, pdf, result["pages"]))
            from .critique import critique

            result["review"] = critique(pdf, a.output)
        return {"pptx": str(a.output), **result}
    if op == "ask":
        from uuid import uuid4

        if not a.instruction.strip():
            raise ValueError("请给出排版指令")
        if not a.output:
            a.output = Path.home() / "Documents" / "Miyu" / uuid4().hex / "deck.pptx"
            a.output.parent.mkdir(parents=True, mode=0o700)
        if a.output.suffix.lower() != ".pptx" or a.output.exists() or a.output.is_symlink():
            raise ValueError("请使用新的 .pptx 文件名，不覆盖现有文件")
        if any(p.suffix.lower() == ".pptx" for p in a.source):
            from .restyle import restyle

            if len(a.source) != 1 or a.pdf or a.model:
                raise ValueError("重排请只提供一份 .pptx，无需 --model 或 --pdf。工作台可查看 PDF")
            return {"pptx": str(a.output), **restyle(a.source[0], a.output, a.instruction)}
        if a.pdf and (
            a.output.with_suffix(".pdf").exists() or a.output.with_suffix(".pdf").is_symlink()
        ):
            raise ValueError("同名 PDF 已存在，请更换路径")
        a.project = a.output.with_suffix(".miyu")
        a.action, a.brief, a.theme, a.font = "design", a.instruction, None, None
        return execute(a)
    if op == "schema":
        return Deck.model_json_schema()
    if op == "build":
        if a.save:
            _project_name(a.save)
        if a.output.suffix.lower() != ".pptx":
            raise ValueError("输出文件名需以 .pptx 结尾")
        if a.input.suffix.lower() in {".md", ".txt"}:
            d = compose(
                a.input.read_text(encoding="utf-8"), theme=a.theme or "miyu", label=a.input.name
            )
        elif a.input.suffix.lower() == ".json":
            d = Deck.model_validate_json(a.input.read_bytes())
            if a.theme:
                d = retheme(d, a.theme)
        else:
            raise ValueError("build 接受 .md、.txt 或 Deck JSON。已有项目请用 export")
        if a.save:
            preflight(d, font=a.font)
            Project.create(a.save, d)
        return _export(d, a)
    if op in ("generate", "retry", "design"):
        _project_name(a.project)
        if op == "design" and a.output.suffix.lower() != ".pptx":
            raise ValueError("请指定 .pptx 输出")
        if op == "design":
            targets = {a.output.resolve()}
            if a.pdf:
                targets.add(a.output.with_suffix(".pdf").resolve())
            if targets.intersection(p.resolve() for p in a.source):
                raise ValueError("输出不能覆盖输入资料")
        if op in ("generate", "design"):
            sources = read_sources(a.source) if a.source else []
            a.job = prepare(
                a.project.with_suffix(".job.json"),
                a.brief,
                sources,
                model=a.model,
                theme=a.theme or "miyu",
                engine="studio" if op == "design" else "classic",
            )
        print(f"本地任务 {a.job}", file=sys.stderr)
        deck = resume(a.job, model=a.model)
        summary = _summary(Project.create(a.project, deck))
        if op == "design":
            summary.update(_export(deck, a))
        return summary
    p = Project.open(a.project)
    if op == "explain":
        from .composition import explain

        return explain(p.deck)
    if op == "show":
        return p.deck.model_dump() if a.full else _summary(p)
    if op == "export":
        if a.project.resolve() == a.output.resolve():
            raise ValueError("导出不能覆盖项目")
        return _export(p.deck, a)
    if a.if_revision is not None and a.if_revision != p.revision:
        raise ValueError("修订号已过期，请重新读取项目")
    if op in ("undo", "redo"):
        p.undo() if op == "undo" else p.redo()
        return _summary(p)
    if op == "edit":
        fields = json.loads(a.patch)
        if not isinstance(fields, dict) or "deck" in fields or "slide_id" in fields:
            raise ValueError("补丁必须是页面字段组成的 JSON 对象")
        changed = edit(p.deck, a.slide_id, **fields)
    elif op == "revise":
        changed = revise(p.deck, a.slide_id, a.instruction, model=a.model)
    elif op == "theme":
        changed = retheme(p.deck, a.theme)
    elif op == "remove":
        changed = remove(p.deck, a.slide_id)
    else:
        changed = move(p.deck, a.slide_id, a.position)
    preflight(changed)
    p.commit(changed)
    return _summary(p)


def main():
    args = _parser().parse_args()
    try:
        if args.action == "composer-mcp":
            from .composition_mcp import serve as serve_composer
            from .quality_surface import _size

            serve_composer(
                args.root,
                _size(args.size),
                brief=args.brief.read_text() if args.brief else "",
                required=args.require,
                scope=json.loads(args.scope.read_bytes()) if args.scope else None,
                hold_for_review=args.hold_for_review,
                layout_revision=args.layout_revision,
                material=args.material,
            )
            return 0
        if args.action == "design-mcp":
            from .engine import serve_design

            evidence = json.loads(args.evidence.read_bytes()) if args.evidence else None
            serve_design(
                args.root,
                evidence,
                proof=args.proof,
                optimize=args.optimize,
                observe=args.observe,
                size=args.size,
                budget=args.budget,
            ).run(transport="stdio")
            return 0
        if args.action == "mcp":
            from .bridge import serve

            serve(args.root, require_check=args.verify)
            return 0
        if args.action == "studio":
            from .local import serve

            serve(
                args.files, args.root, args.port, open_browser=not args.no_open, preset=args.preset
            )
            return 0
        result = execute(args)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        if args.action == "proof" and result["status"] == "fail":
            return 2
    except (ValueError, RuntimeError, OSError) as exc:
        print(
            json.dumps({"error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
