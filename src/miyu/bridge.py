"""A local-only MCP adapter. The calling host writes the copy. No secondary model."""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated, Any, Self
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import Field, ValidationError, model_validator

from .models import Chart, Deck, Direction, Item, Model, Slide, Source
from .narrative import Link
from .preview import PreviewError, preview
from .project import Project, ProjectConflictError, edit
from .render import export_pptx
from .sources import SourceError
from .typography import LayoutError


class Page(Model):
    """一张内页。并列项与图表二选一，也可只给标题和正文。"""

    title: str = Field(min_length=1, max_length=96, description="观众应记住的一句话")
    body: str = Field(default="", max_length=360, description="投影上看到的短说明")
    notes: str = Field(default="", max_length=3000, description="演讲者备注")
    items: list[Item] = Field(default_factory=list, max_length=4, description="两到四项并列事实")
    chart: Chart | None = Field(default=None, description="原始分类和数值，name 应含单位")
    source: str = Field(default="", max_length=180, description="原始材料名称，图表须给出处")
    url: str = Field(default="", max_length=1024, description="可选 HTTP(S) 出处，仅作备注")

    @model_validator(mode="after")
    def material(self) -> Self:
        if len(self.items) == 1 or (self.chart and self.items):
            raise ValueError("请提供两到四项并列内容，图表请单独成页")
        if self.chart and not (self.source or self.url):
            raise ValueError("图表须提供原始资料名称或来源链接")
        if self.url:
            try:
                link = urlsplit(self.url)
            except ValueError:
                raise ValueError("来源网址格式无效") from None
            if (
                link.scheme not in ("http", "https")
                or not link.hostname
                or link.username is not None
            ):
                raise ValueError("来源链接须使用不带凭据的 HTTP(S) 地址")
        return self


def create_deck(title: str, pages: list[Page], instruction: str = "") -> Deck:
    """Create an editable v2 deck from host-supplied facts, without inference or file IO."""
    if not 1 <= len(pages) <= 40:
        raise ValueError("需要 1 至 40 张内页")
    cover = Slide(id="s1", layout="cover", title=title)
    slides, sources = [cover], []
    motif, series = [], ""
    for n, raw in enumerate(pages, 2):
        page = Page.model_validate(raw)
        source = Source(
            id=f"src{n}",
            label=page.source or f"调用方原稿 · 第 {n} 页",
            text=page.model_dump_json(exclude={"chart"}),
            chart=page.chart,
            url=page.url,
        )
        sources.append(source)
        layout = "closing" if n == len(pages) + 1 and n > 2 else "focus"
        if page.chart:
            layout = "chart"
            series = series or source.id
        elif page.items:
            layout = "compare" if len(page.items) == 2 else "list"
            if not motif:
                motif = page.items
                cover.refs.append(source.id)
        slides.append(
            Slide(
                id=f"s{n}",
                layout=layout,
                title=page.title,
                body=page.body,
                notes=page.notes,
                items=page.items,
                refs=[source.id],
                visual=source.id if page.chart else "",
            )
        )
    if series:
        cover.refs.append(series)
    style = "ledger" if series else "editorial"
    if instruction.strip():
        from .restyle import choose_style

        style = choose_style(instruction)
    direction = Direction(
        model="host", brief=instruction, style=style, decisions=[], motif=motif, series=series
    )
    return Deck(title=title, slides=slides, sources=sources, direction=direction)


def _regular(path: Path) -> bool:
    # A sync provider may keep hard links. Inputs are read-only and Project
    # writes via atomic replacement, so neither operation mutates another link.
    return not path.is_symlink() and path.is_file()


def _input(inbox: Path, filename: str, suffix: str = ".pptx") -> Path:
    if not filename or filename.startswith(".") or any(c in filename for c in "/\\:\0"):
        raise ValueError("仅接受 inbox 下的单个文件名")
    entry = inbox / filename
    if inbox.is_symlink() or entry.suffix.lower() != suffix or not _regular(entry):
        raise ValueError("请先把指定类型的普通文件放入 inbox")
    return entry


def _open(root: Path, project_id: str, revision: int) -> Project:
    if not re.fullmatch("[a-f0-9]{32}", project_id):
        raise ValueError("项目 ID 无效")
    folder = root / project_id
    path = folder / "deck.miyu"
    lock = folder / "deck.miyu.lock"
    if (
        folder.is_symlink()
        or not _regular(path)
        or lock.is_symlink()
        # FileLock can truncate the lock in place. It must be exclusive.
        or (lock.exists() and (not _regular(lock) or lock.stat().st_nlink != 1))
    ):
        raise ValueError("找不到本地项目")
    project = Project.open(path)
    if project.revision != revision:
        raise ProjectConflictError("版本冲突")
    return project


def _render(deck: Deck, target: Path, check: bool) -> dict[str, Any]:
    path = export_pptx(deck, target / "deck.pptx")
    result = {"slide_ids": [page.id for page in deck.slides], "checked": False}
    if check:
        from .critique import critique

        report = critique(preview(path), path)
        result.update(checked=True, warnings=report["warnings"])
        if not report["ok"]:
            raise PreviewError("渲染检查未通过")
    return result


def create_server(root: Path, *, require_check: bool = False):
    """Limit file access to a dedicated operator-owned root, fixed at process launch."""
    from mcp import types
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    class PublicMessage(ToolError):
        """A fixed, reviewed error message with no data from an argument or document."""

    class PrivateServer(MCPServer):
        async def call_tool(self, name, arguments, context=None):
            try:
                return await super().call_tool(name, arguments, context)
            except ToolError as error:
                # SDK validation errors can include extra field names and rejected
                # values. Handle before the default transport logger and responder.
                cause = error.__cause__
                message = "无法完成工具调用，请检查工具名称和参数。"
                if isinstance(cause, PublicMessage):
                    message = str(cause)
                elif isinstance(cause, ValidationError):
                    message = "参数不符合工具定义，请检查字段、长度、数据和图表出处。"
                return types.CallToolResult(
                    is_error=True, content=[types.TextContent(type="text", text=message)]
                )

    root = Path(root).expanduser()
    if root.is_symlink():
        raise ValueError("工作目录不能是符号链接")
    root = root.resolve()
    inbox = root / "inbox"
    if inbox.is_symlink():
        raise ValueError("inbox 不能是符号链接")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    inbox.mkdir(exist_ok=True, mode=0o700)
    identity = root.stat()
    server = PrivateServer(
        "miyu", instructions="本地 PPTX 排版与单页修改。仅使用有证据的内容。不会另调模型。"
    )
    # MCP may dispatch synchronous tool calls on several worker threads. PDFium
    # operations must run serially; project.commit separately guards other processes.
    operation = Lock()

    @contextmanager
    def output():
        # Stage privately. Failed validation, a stale revision or a failed export
        # must not expose a partial delivery as the result of a successful call.
        folder = root / uuid4().hex
        try:
            with operation:
                if (
                    root.is_symlink()
                    or root.resolve() != root
                    or not os.path.samestat(root.stat(), identity)
                ):
                    raise PublicMessage("工作目录已变化，请检查目录后重新连接。")
                with TemporaryDirectory(dir=root, prefix=".pending-") as scratch:
                    stage = Path(scratch)
                    yield stage, folder
                    stage.rename(folder)
        except ProjectConflictError:
            raise PublicMessage("项目版本已变化，请使用最近一次成功返回的 revision。") from None
        except LayoutError:
            raise PublicMessage("页面内容无法放入画布，请缩短正文或拆页。") from None
        except PreviewError:
            raise PublicMessage("Impress 未完成渲染检查，请检查本地 LibreOffice 和排版。") from None
        except OSError:
            raise PublicMessage("本地文件不可访问，请检查工作目录权限。") from None
        except (ValueError, RuntimeError):
            raise PublicMessage("请检查输入内容、页 ID 和项目 ID。") from None

    @server.tool()
    def miyu_create(
        title: Annotated[str, Field(min_length=1, max_length=96)],
        pages: Annotated[list[Page], Field(min_length=1, max_length=40)],
        instruction: Annotated[str, Field(max_length=2000)] = "",
        check: bool = False,
    ) -> dict[str, Any]:
        """将给定内页排成可编辑的 PPTX，自动加封面。提供已核实的内容和原始图表数据。instruction 指定视觉风格，check 通过本地 Impress 检查渲染。保留返回的项目 ID 和版本以便改稿。"""
        check = check or require_check
        with output() as (stage, folder):
            deck = create_deck(title, pages, instruction)
            result = _render(deck, stage, check)
            project = Project.create(stage / "deck.miyu", deck)
            result.update(
                project_id=folder.name,
                project=str(folder / "deck.miyu"),
                revision=project.revision,
                pptx=str(folder / "deck.pptx"),
            )
            if check:
                result["pdf"] = str(folder / "deck.pdf")
        return result

    @server.tool()
    def miyu_edit(
        project_id: Annotated[str, Field(pattern="^[a-f0-9]{32}$")],
        if_revision: Annotated[int, Field(ge=1)],
        slide_id: Annotated[str, Field(pattern="^s[1-9][0-9]?$")],
        title: Annotated[str, Field(min_length=1, max_length=96)] | None = None,
        body: Annotated[str, Field(max_length=360)] | None = None,
        notes: Annotated[str, Field(max_length=3000)] | None = None,
        check: bool = False,
    ) -> dict[str, Any]:
        """按项目 ID、当前版本和页 ID 局部改稿。可改 title、body、notes，未指定字段保留。返回新文件与修订号，旧 PPTX 留存。"""
        fields = {
            k: v for k, v in {"title": title, "body": body, "notes": notes}.items() if v is not None
        }
        if not fields:
            raise PublicMessage("请提供 title、body 或 notes。")
        check = check or require_check
        with output() as (stage, folder):
            project = _open(root, project_id, if_revision)
            original = project.deck
            deck = edit(original, slide_id, **fields)
            if deck == original:
                raise PublicMessage("修改内容与原页相同。")
            if deck.slides[0].id == slide_id:
                deck.title = deck.slides[0].title
            result = _render(deck, stage, check)
            project.commit(deck)
            result.update(
                project_id=project_id,
                project=str(root / project_id / "deck.miyu"),
                revision=project.revision,
                pptx=str(folder / "deck.pptx"),
            )
            if check:
                result["pdf"] = str(folder / "deck.pdf")
        return result

    @server.tool()
    def miyu_restyle(
        filename: Annotated[str, Field(min_length=1, max_length=255)],
        instruction: Annotated[str, Field(min_length=1, max_length=2000)],
    ) -> dict[str, Any]:
        """重排 PPTX 并另存副本。只传工作目录 inbox 内的文件名。可指定「第2页」「第3-5页」「封面」及「杂志红」「技术蓝」「财经绿」「暖色纪实」。不返回原稿正文。"""
        with output() as (stage, folder):
            try:
                path = _input(inbox, filename)
            except ValueError:
                raise PublicMessage("请先将普通 PPTX 副本放入 inbox，只传文件名。") from None
            from .restyle import restyle

            try:
                info = restyle(path, stage / "deck.pptx", instruction)
            except SourceError:
                raise PublicMessage(
                    "文件未通过格式与保真检查，未重排。请提供标准 PPTX 副本。"
                ) from None
            except ValueError:
                raise PublicMessage(
                    "重排请求或所选页面不支持。请指定可编辑的简单文字页和风格，例如「第2页 技术蓝」。"
                ) from None
            result = {"pptx": str(folder / "deck.pptx"), "report": info}
        return result

    @server.tool()
    def miyu_recompose(
        filename: Annotated[str, Field(min_length=1, max_length=255)],
        plan_filename: Annotated[str, Field(min_length=1, max_length=255)],
        links: Annotated[list[Link], Field(min_length=2, max_length=4)] | None = None,
    ) -> dict[str, Any]:
        """按本机已有的 scene/1 设计计划重构指定页并另存。只传 inbox 中的 PPTX 文件名和对应 JSON 文件名。可选 links 只改唯一开放关系图，每项用 when 表示条件、why 表示原因、result 表示结果。返回工作目录内相对路径及计数。"""
        from .narrative import read_plan, recompose

        with output() as (stage, folder):
            try:
                source = _input(inbox, filename)
                plan_path = _input(inbox, plan_filename, ".json")
            except ValueError:
                raise PublicMessage("请把普通 PPTX 和 JSON 副本放入 inbox，只传文件名。") from None
            try:
                info = recompose(
                    source, stage / "deck.pptx", plan=read_plan(plan_path), links=links
                )
            except SourceError:
                raise PublicMessage("文件未通过结构或保真检查，未重构。") from None
            except LayoutError:
                raise PublicMessage("设计计划无法排版，请在本机核对版面和原稿图表。") from None
            except ValueError:
                raise PublicMessage("请在本机核对设计计划格式、页码和原稿绑定。") from None
            # Report only counts and an opaque local destination. Detailed scene
            # metrics, filenames and source fingerprints stay on the machine.
            result = {
                "run_id": folder.name,
                "pptx": f"{folder.name}/deck.pptx",
                "report": {
                    "pages": info["pages"],
                    "changed_count": len(info["changed"]),
                    "charts": info["charts"],
                    "workbooks": info["workbooks"],
                },
            }
        return result

    return server


def serve(root: Path, *, require_check: bool = False) -> None:
    """Run on stdio only. No listener, remote endpoint or other model is initialized."""
    create_server(root, require_check=require_check).run(transport="stdio")
