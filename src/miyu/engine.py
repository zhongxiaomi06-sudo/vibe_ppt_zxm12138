"""Small, target-specific contracts for SDK, CLI and agent integrations."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal
from uuid import uuid4

from .briefs import BRIEF_HELP, compile_brief
from .design_runtime import export_runtime, runtime_help
from .quality_surface import _size, optimize_surface

Target = Literal["surface", "space", "slides"]
_SURFACE_JSON = (
    '提交平面 JSON 对象 {"width":%d,"height":%d,"background":"#FFFFFF",'
    '"nodes":[{"id":"a","role":"title","text":"标题"}]}。'
    "节点各有唯一英文标识 id、纯文字 text 和 role，角色可选 title subtitle body label "
    "metric visual step meta source brand decor。可选 group、box [左,上,宽,高]、"
    "font 像素、bold 布尔、align (left/center/right)、color 和 fill (#RRGGBB)。"
    "最多 32 个内容节点，含装饰最多 64 个。禁止 HTML、资源、路径或评分配置。"
)


def _mode(optimize, observe, size=None, budget=None):
    if type(optimize) is not bool or type(observe) is not bool or (optimize and observe):
        raise ValueError("请在 optimize 和 observe 中只启用一项")
    if not (optimize or observe):
        if size is not None or budget is not None:
            raise ValueError("设置画幅或渲染次数须明确选择 optimize 或 observe")
        return None
    if budget is not None and (type(budget) is not int or not 1 <= budget <= 16):
        raise ValueError("每页允许 1 到 16 次渲染")
    if size is not None:
        if not isinstance(size, (tuple, list)) or len(size) != 2:
            raise ValueError("画幅需给出宽、高两个整数")
        _size(size)
    return "optimize" if optimize else "observe"


def contract(
    target: Target,
    *,
    optimize: bool = False,
    observe: bool = False,
    size: tuple[int, int] | None = None,
) -> str:
    mode = _mode(optimize, observe, size)
    if mode:
        if target != "surface":
            raise ValueError("优化与观察仅适用于 surface")
        help_text = _SURFACE_JSON % (tuple(size) if size else (1280, 720))
        if size:
            help_text += "画幅由宿主固定，须与示例一致。"
        return help_text + (
            "自动构图并复核，可省略 box。" if optimize else "仅观察原稿，不排版，请提供各节点 box。"
        )
    return BRIEF_HELP if target == "slides" else runtime_help(target)


def build(
    target: Target,
    content: str | dict | list,
    output: Path,
    *,
    evidence: dict | None = None,
    proof: bool = False,
    optimize: bool = False,
    observe: bool = False,
    size: tuple[int, int] | None = None,
    budget: int | None = None,
) -> dict:
    """Package by default. Opt into a local, script-free static surface review."""
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError("不覆盖已有目录")
    mode = _mode(optimize, observe, size, budget)
    if mode:
        if target != "surface" or evidence is not None or proof:
            raise ValueError("优化与观察仅适用于 surface，不能设置 evidence 或 proof")
        result = optimize_surface(
            content, output, size=size, budget=8 if budget is None else budget, observe=observe
        )
        return {
            "target": target,
            "mode": mode,
            "needs_review": result["status"] != "verified",
            **result,
        }
    if target == "slides":
        if not isinstance(content, dict) or set(content) - {"title", "pages", "instruction"}:
            raise ValueError("文稿只接收 title、pages、instruction。证据由宿主提供")
    else:
        runtime_help(target)
        if not isinstance(content, str) or not content.strip() or len(content.encode()) > 2_000_000:
            raise ValueError("请输入非空 HTML，最多 2 MB")
        if evidence is not None or proof:
            raise ValueError("evidence 和 proof 仅适用于 slides")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        directory = Path(tmp) / "files"
        if target == "slides":
            data = {**content, "evidence": {} if evidence is None else evidence, "proof": proof}
            delivery = compile_brief(data, directory / "deck.pptx")
            delivery["pptx"] = str(output / "deck.pptx")
        else:
            export_runtime(directory, target)
            (directory / "index.html").write_text(content, encoding="utf-8")
            delivery = {"html": str(output / "index.html"), "executed": False}
        # O_EXCL-style reservation. Publish the entry last so missing JS is
        # never reported as a ready, working document.
        output.mkdir(mode=0o700)
        for path in sorted(directory.iterdir(), key=lambda p: p.name == "index.html"):
            os.link(path, output / path.name)
    return {"target": target, **delivery}


def serve_design(
    root: Path,
    evidence: dict | None = None,
    *,
    proof: bool = False,
    optimize: bool = False,
    observe: bool = False,
    size: tuple[int, int] | None = None,
    budget: int | None = None,
):
    """Compact separate MCP surface. Old presentation clients retain their tool list."""
    from mcp import types
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    mode = _mode(optimize, observe, size, budget)

    root = Path(root).expanduser()
    if root.is_symlink():
        raise ValueError("拒绝符号链接工作区")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = root.resolve()
    owner = root.stat()

    def deliver(target, payload):
        if root.is_symlink() or root.resolve() != root or not os.path.samestat(owner, root.stat()):
            raise ValueError("工作区已变更，请重连")
        if target == "slides":
            return build(target, payload, root / uuid4().hex, evidence=evidence, proof=proof)
        return build(
            target,
            payload,
            root / uuid4().hex,
            optimize=optimize,
            observe=observe,
            size=size,
            budget=budget,
        )

    if mode:
        # Reject extra arguments *before* the SDK can drop them or pre-parse JSON
        # strings with last-key-wins semantics. The model never controls policy or paths.
        class StructuredServer(MCPServer):
            async def call_tool(self, name, arguments, context=None):
                try:
                    arguments = _structured_arguments(name, arguments)
                    return await super().call_tool(name, arguments, context)
                except (ToolError, ValueError, TypeError, RecursionError, OverflowError):
                    return types.CallToolResult(
                        is_error=True,
                        content=[
                            types.TextContent(
                                type="text",
                                text="未交付，请核对结构化输入、画幅、复核环境和工作区。",
                            )
                        ],
                    )

        app = StructuredServer(
            "miyu-design", instructions="仅接收结构化平面或文稿。复核策略由宿主指定。"
        )

        @app.tool(name="design_contract")
        def structured_contract(target: Literal["surface", "slides"]) -> str:
            """读取平面或文稿的 JSON 接口。"""
            if target == "slides":
                return BRIEF_HELP
            return contract(target, optimize=optimize, observe=observe, size=size)

        @app.tool(name="design_build")
        def structured_build(
            target: Literal["surface", "slides"], content: dict[str, Any]
        ) -> dict[str, Any]:
            """提交单份平面 nodes 或文稿 pages 对象。needs_review 为真时仍须人工复核。"""
            if target == "surface" and "nodes" not in content:
                raise ValueError("仅接收 nodes 结构")
            return deliver(target, content)

        return app

    app = MCPServer(
        "miyu-design",
        instructions="本地设计引擎。先按目标读取短接口，文件交付后由用户决定是否运行。",
    )

    @app.tool()
    def design_contract(target: Target) -> str:
        """按需读取 surface 平面网页、space 三维网页或 slides 可编辑 PPT 的最小接口。"""
        return contract(target)

    @app.tool()
    def design_build(target: Target, content: str) -> dict[str, Any]:
        """交付 HTML 源码或 slides JSON 字符串。不会执行网页。图表仅引用宿主授权的证据键。"""
        try:
            if len(content.encode()) > 2_000_000:
                return {"error": "请缩减内容至 2 MB 以内"}
            payload = json.loads(content) if target == "slides" else content
            return deliver(target, payload)
        except (ValueError, OSError, RuntimeError, RecursionError):
            return {"error": "请核对目标、输入格式、证据键、版面容量和工作区权限"}

    return app


def _unique_object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("不允许重复 JSON 键")
    return data


def _structured_arguments(name, arguments):
    expected = {"target", "content"} if name == "design_build" else {"target"}
    if set(arguments) != expected:
        raise ValueError
    if "content" not in arguments:
        return arguments
    value = arguments["content"]
    raw = (
        value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, allow_nan=False)
    )
    if len(raw.encode()) > (512 * 1024 if arguments["target"] == "surface" else 2_000_000):
        raise ValueError
    if isinstance(value, str):
        value = json.loads(value, object_pairs_hook=_unique_object)
    if not isinstance(value, dict):
        raise TypeError
    return {**arguments, "content": value}
