"""Network-free integration tests. A real MCP client spawns the installed module."""

import asyncio
import hashlib
import json
import shutil
import sys
from importlib import import_module
from pathlib import Path
from zipfile import ZipFile

import pytest
from mcp import Client, StdioServerParameters
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Pt
from pydantic import ValidationError

from miyu import PreviewError, Project
from miyu.bridge import Page, _input, _open, create_deck, create_server

CHART = {"name": "课堂演示样本（个）", "labels": ["甲组", "乙组"], "values": [9, 15]}
BRIEF = {
    "title": "读懂两组数据",
    "pages": [
        {
            "title": "哪组样本更多？",
            "body": "读出柱形对应的数字。",
            "notes": "讲者备注只留在本地。",
            "chart": CHART,
            "source": "课堂练习用例",
        },
        {"title": "从哪里看出差别？", "body": "先看纵轴单位。"},
    ],
}


def test_create_native_from_host_preserves_sources(monkeypatch):
    def no_model(*args, **kwargs):
        pytest.fail("Host-authored deck must not call an inference service")

    monkeypatch.setattr("miyu.agent._request", no_model)
    pages = [Page.model_validate(p) for p in BRIEF["pages"]]
    pages.append(
        Page(
            title="对照",
            items=[{"label": "甲", "text": "先读数"}, {"label": "乙", "text": "再比较"}],
        )
    )
    deck = create_deck(BRIEF["title"], pages)
    assert deck.direction.model == "host"
    assert deck.direction.style == "ledger"
    assert deck.sources[0].chart.values == [9, 15]
    assert deck.slides[1].refs == [deck.sources[0].id]
    assert deck.slides[1].notes == BRIEF["pages"][0]["notes"]
    assert deck.slides[-1].layout == "compare"
    assert deck.slides[1].visual == deck.direction.series
    with pytest.raises(ValueError):
        create_deck("空", [])


@pytest.mark.parametrize(
    "payload",
    [
        {"chart": CHART},
        {"chart": CHART, "source": "例", "items": [{"label": "首"}, {"label": "次"}]},
        {"items": [{"label": "一条"}]},
        {"chart": {**CHART, "values": [1]}, "source": "例"},
        {"chart": {**CHART, "labels": ["=bad", "ok"]}, "source": "例"},
        {"url": "file:///untrusted"},
        {"url": "https://"},
        {"url": "https://user@example.org/report"},
        {"unknown": "unsupported"},
    ],
)
def test_reject_unusable_page(payload):
    with pytest.raises(ValidationError):
        Page(title="示例", **payload)


def test_file_boundary(tmp_path):
    root = tmp_path / "data"
    inbox = root / "inbox"
    inbox.mkdir(parents=True)
    outside = tmp_path / "other.pptx"
    outside.write_bytes(b"outside")
    (inbox / "soft.pptx").symlink_to(outside)
    (inbox / "hard.pptx").hardlink_to(outside)
    assert _input(inbox, "hard.pptx").samefile(outside)
    for name in [
        "../../other.pptx",
        "/other.pptx",
        str(outside),
        ".private.pptx",
        "nested/other.pptx",
        r"nested\other.pptx",
        "soft.pptx",
        "",
    ]:
        with pytest.raises(ValueError):
            _input(inbox, name)
    project_id = "a" * 32
    (root / project_id).symlink_to(tmp_path, target_is_directory=True)
    for key in ("..", project_id):
        with pytest.raises(ValueError):
            _open(root, key, 1)


def test_linked_project_and_lock_boundaries(tmp_path):
    root = tmp_path / "work"

    async def run():
        async with Client(create_server(root)) as client:
            receipt = _result(await client.call_tool("miyu_create", BRIEF))
            project = Path(receipt["project"])
            backup = tmp_path / "sync.miyu"
            backup.hardlink_to(project)
            before = backup.read_bytes()
            args = {
                "project_id": receipt["project_id"],
                "if_revision": 1,
                "slide_id": "s2",
                "title": "第二页已修改",
            }
            lock = project.with_suffix(".miyu.lock")
            lock.unlink(missing_ok=True)
            for link in (lock.symlink_to, lock.hardlink_to):
                link(backup)
                assert (await client.call_tool("miyu_edit", args)).is_error
                assert backup.read_bytes() == before
                lock.unlink()
            project.unlink()
            project.symlink_to(backup)
            assert (await client.call_tool("miyu_edit", args)).is_error
            project.unlink()
            project.hardlink_to(backup)
            result = _result(await client.call_tool("miyu_edit", args))
            assert result["revision"] == 2
            assert not project.samefile(backup)
            assert backup.read_bytes() == before

    asyncio.run(run())


def test_changed_root_and_symlinked_inbox(tmp_path):
    other = tmp_path / "other"
    root = tmp_path / "work"
    other.mkdir()
    root.symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError):
        create_server(root)
    root.unlink()
    root.mkdir()
    (root / "inbox").symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError):
        create_server(root)
    (root / "inbox").unlink()
    server = create_server(root)

    async def run():
        async with Client(server) as client:
            root.rename(tmp_path / "original")
            root.symlink_to(other, target_is_directory=True)
            assert (await client.call_tool("miyu_create", BRIEF)).is_error
            root.unlink()
            root.mkdir()
            assert (await client.call_tool("miyu_create", BRIEF)).is_error
        assert not list(other.iterdir()) and not list(root.iterdir())

    asyncio.run(run())


def test_no_reflected_tool_arguments(tmp_path, caplog, monkeypatch):
    marker = "SYNTHETIC_PRIVATE_ARGUMENT"

    def broken(*args, **kwargs):
        raise KeyError(marker)

    async def run():
        async with Client(create_server(tmp_path)) as client:
            for page in (
                {"title": marker, "url": f"https://[{marker}]/index"},
                {"title": marker, marker: "unexpected"},
                {"title": marker, "body": marker * 500},
            ):
                response = await client.call_tool("miyu_create", {"title": marker, "pages": [page]})
                assert response.is_error and marker not in str(response.content)
            monkeypatch.setattr("miyu.bridge.export_pptx", broken)
            response = await client.call_tool("miyu_create", BRIEF)
            assert response.is_error and marker not in str(response.content)
        assert marker not in caplog.text

    caplog.set_level("INFO")
    asyncio.run(run())


def _server(root):
    return StdioServerParameters(
        command=sys.executable, args=["-m", "miyu.cli", "mcp", "--root", str(root)], cwd=root.parent
    )


def _result(response):
    assert not response.is_error, response.content
    assert response.structured_content is not None
    return response.structured_content


async def _protocol(root):
    async with Client(_server(root), read_timeout_seconds=90) as client:
        catalog = (await client.list_tools()).tools
        snapshots = Path(__file__).parents[1] / "specs"

        def load_contract(version):
            rows = json.loads((snapshots / version).read_text(encoding="utf-8"))
            return {row["function"]["name"]: row["function"]["parameters"] for row in rows}

        legacy = load_contract("003-global-studio/contracts/tools.v1.json")
        saved = load_contract("004-narrative-layout/contracts/tools.v2.json")
        live = {t.name: t.input_schema for t in catalog}
        assert legacy.keys() == {"miyu_create", "miyu_edit", "miyu_restyle"}
        assert saved.keys() == legacy.keys() | {"miyu_recompose"}
        assert {k: saved[k] for k in legacy} == legacy
        assert live == saved, "MCP inputs changed. Review the versioned contract before publishing."
        assert set(live["miyu_recompose"]["required"]) == {"filename", "plan_filename"}
        create = next(t for t in catalog if t.name == "miyu_create")
        assert {"title", "pages"} == set(create.input_schema["required"])
        assert "chart" in str(create.input_schema)
        bad = await client.call_tool(
            "miyu_create", {"title": "例", "pages": [{"title": "未引用", "chart": CHART}]}
        )
        assert bad.is_error
        assert list(root.iterdir()) == [root / "inbox"]
        delivered = _result(await client.call_tool("miyu_create", BRIEF))
        assert delivered["revision"] == 1
        assert delivered["slide_ids"] == ["s1", "s2", "s3"]
        assert not delivered["checked"]
        assert "讲者备注" not in str(delivered)

    first_file = Path(delivered["pptx"])
    project = Path(delivered["project"])
    first_hash = hashlib.sha256(first_file.read_bytes()).hexdigest()
    first = Project.open(project).deck
    slide = Presentation(first_file).slides[1]
    (native,) = [s.chart for s in slide.shapes if s.has_chart]
    assert list(native.series[0].values) == CHART["values"]
    assert "课堂练习用例" in slide.notes_slide.notes_text_frame.text
    assert first_file.parent == root / delivered["project_id"]

    # Re-open in a new stdio process, including the legacy MCP initialize handshake.
    async with Client(_server(root), mode="legacy", read_timeout_seconds=90) as client:
        paths = {first_file}
        for version in range(1, 4):
            changes = {
                "project_id": delivered["project_id"],
                "if_revision": version,
                "slide_id": "s2",
                "title": f"课堂问题 {version}",
            }
            receipt = _result(await client.call_tool("miyu_edit", changes))
            assert receipt["revision"] == version + 1
            assert Path(receipt["pptx"]).is_file()
            paths.add(Path(receipt["pptx"]))
            reopened = Project.open(project).deck
            assert reopened.slides[1].title == changes["title"]
            assert reopened.slides[0::2] == first.slides[0::2]
            assert reopened.sources == first.sources
        assert len(paths) == 4
        assert hashlib.sha256(first_file.read_bytes()).hexdigest() == first_hash
        before = set(root.iterdir())
        stale = await client.call_tool("miyu_edit", {**changes, "title": "旧版本"})
        assert stale.is_error and "版本" in str(stale.content)
        assert Project.open(project).revision == 4
        rejected = await client.call_tool(
            "miyu_restyle", {"filename": "../deck.pptx", "instruction": "商务"}
        )
        assert rejected.is_error and set(root.iterdir()) == before
        inbox = root / "inbox" / "待重排.pptx"
        inbox.hardlink_to(first_file)
        result = _result(
            await client.call_tool(
                "miyu_restyle", {"filename": inbox.name, "instruction": "技术蓝"}
            )
        )
        output = Path(result["pptx"])
        assert output.is_file() and output != inbox and output not in paths
        assert len(Presentation(output).slides) == 3
        assert result["report"]["source_sha256"] == first_hash
        assert result["report"]["changed"]
        assert result["report"]["output_sha256"] != first_hash
        assert result["report"]["charts"] == result["report"]["workbooks"] == 1
        assert hashlib.sha256(inbox.read_bytes()).hexdigest() == first_hash
        assert "讲者备注" not in str(result)

        plan = {
            "version": "scene/1",
            "source_sha256": first_hash,
            "scenes": [
                {
                    "page": 2,
                    "purpose": "只修改图表页",
                    "layers": [
                        {"kind": "text", "text": "重新比较两组", "box": [55, 40, 700, 80]},
                        {"kind": "chart", "box": [55, 145, 840, 335]},
                    ],
                }
            ],
        }
        design = inbox.with_name("排版.json")
        data = json.dumps(plan, ensure_ascii=False).encode("utf-8")
        design.write_bytes(data)
        args = {"filename": inbox.name, "plan_filename": design.name}
        result = _result(await client.call_tool("miyu_recompose", args))
        run = result["run_id"]
        assert len(run) == 32 and int(run, 16)
        assert result == {
            "run_id": run,
            "pptx": f"{run}/deck.pptx",
            "report": {"pages": 3, "changed_count": 1, "charts": 1, "workbooks": 1},
        }
        output = root / result["pptx"]
        page = Presentation(output).slides[1]
        assert page.shapes[0].text == "重新比较两组"
        assert list(page.shapes[1].chart.series[0].values) == CHART["values"]
        assert design.read_bytes() == data
        assert hashlib.sha256(inbox.read_bytes()).hexdigest() == first_hash
        with ZipFile(inbox) as original, ZipFile(output) as changed:
            for part in original.namelist():
                if part != "ppt/slides/slide2.xml":
                    assert changed.read(part) == original.read(part)


def test_real_stdio_roundtrip(tmp_path):
    asyncio.run(_protocol(tmp_path / "本地工作区"))


def test_recompose_input_boundary_and_private_report(tmp_path, monkeypatch, caplog):
    root = tmp_path / "workspace"
    server = create_server(root, require_check=True)
    inbox = root / "inbox"
    source = inbox / "input.pptx"
    plan = inbox / "layout.json"
    marker = "SYNTHETIC_PRIVATE_ARGUMENT"
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_textbox(Pt(60), Pt(60), Pt(700), Pt(100)).text = marker
    deck.save(source)
    before = source.read_bytes()
    digest = hashlib.sha256(before).hexdigest()
    scene = {
        "page": 1,
        "purpose": marker,
        "layers": [{"kind": "text", "text": marker, "box": [50, 55, 800, 95]}],
    }
    payload = {"source_sha256": digest, "scenes": [scene]}
    plan.write_text(json.dumps(payload))
    (inbox / "link.json").symlink_to(plan)
    (inbox / "link.pptx").symlink_to(source)

    def unexpected(*args, **kwargs):
        pytest.fail("An external Office file must not be rendered or sent to a model")

    monkeypatch.setattr("miyu.bridge.preview", unexpected)
    monkeypatch.setattr(import_module("miyu.preview"), "_convert", unexpected)
    monkeypatch.setattr("miyu.agent._request", unexpected)

    async def run():
        args = {"filename": source.name, "plan_filename": plan.name}
        async with Client(server) as client:
            for patch in (
                {"filename": "link.pptx"},
                {"filename": "../input.pptx"},
                {"filename": plan.name},
                {"plan_filename": "link.json"},
                {"plan_filename": "../layout.json"},
                {"plan_filename": str(plan)},
                {"plan_filename": source.name},
            ):
                assert (await client.call_tool("miyu_recompose", args | patch)).is_error
            for invalid in (payload | {"source_sha256": "0" * 64}, payload | {marker: marker}):
                plan.write_text(json.dumps(invalid))
                result = await client.call_tool("miyu_recompose", args)
                assert result.is_error
                assert all(s not in str(result) for s in (marker, digest, str(root)))
            assert list(root.iterdir()) == [inbox]
            plan.write_text(json.dumps(payload))
            result = await client.call_tool("miyu_recompose", args)
            destination = root / _result(result)["pptx"]
            assert destination.is_file() and not destination.with_suffix(".pdf").exists()
            assert all(s not in str(result) for s in (marker, digest, str(root), "scene_metrics"))
            assert source.read_bytes() == before
            assert marker not in caplog.text

    asyncio.run(run())


def test_selective_restyle_does_not_return_content(tmp_path):
    root = tmp_path / "private"
    inbox = root / "inbox"
    inbox.mkdir(parents=True)
    source = inbox / "原稿.pptx"
    deck = Presentation()
    deck.slide_width = Pt(960)
    deck.slide_height = Pt(540)
    for i in (1, 2):
        page = deck.slides.add_slide(deck.slide_layouts[6])
        page.background.fill.solid()
        page.background.fill.fore_color.rgb = RGBColor(255, 255, 255)
        page.shapes.add_textbox(Pt(80), Pt(40), Pt(600), Pt(90)).text = f"演示占位符 {i}"
    deck.save(source)
    before = source.read_bytes()

    async def run():
        async with Client(create_server(root)) as client:
            args = {"filename": source.name, "instruction": "只改第2页，技术蓝"}
            receipt = _result(await client.call_tool("miyu_restyle", args))
            assert receipt["report"]["changed"] == [2]
            assert "演示占位符" not in str(receipt)
            assert source.read_bytes() == before
            with ZipFile(source) as src, ZipFile(receipt["pptx"]) as exported:
                for part in src.namelist():
                    if part != "ppt/slides/slide2.xml":
                        assert src.read(part) == exported.read(part)
            assert (
                await client.call_tool("miyu_restyle", {**args, "instruction": "翻译第2页"})
            ).is_error

    asyncio.run(run())


def test_enforced_review_survives_host_opt_out(tmp_path, monkeypatch):
    def fail(*args):
        raise PreviewError("synthetic failure")

    monkeypatch.setattr("miyu.bridge.preview", fail)

    async def run():
        async with Client(create_server(tmp_path, require_check=True)) as client:
            response = await client.call_tool("miyu_create", {**BRIEF, "check": False})
            assert response.is_error and not list(tmp_path.glob("*/deck.pptx"))

    asyncio.run(run())


def test_failed_preview_and_competing_edits(tmp_path, monkeypatch):
    def fail(*args):
        raise PreviewError("private error details")

    monkeypatch.setattr("miyu.bridge.preview", fail)

    async def run():
        async with Client(create_server(tmp_path)) as client:
            created = _result(await client.call_tool("miyu_create", BRIEF))
            before = set(tmp_path.iterdir())
            args = {"project_id": created["project_id"], "if_revision": 1, "slide_id": "s1"}
            failed = await client.call_tool(
                "miyu_edit", {**args, "title": "失效的更改", "check": True}
            )
            assert failed.is_error and "private" not in str(failed.content)
            assert set(tmp_path.iterdir()) == before
            assert Project.open(created["project"]).revision == 1
            edits = await asyncio.gather(
                client.call_tool("miyu_edit", {**args, "title": "甲"}),
                client.call_tool("miyu_edit", {**args, "title": "乙"}),
            )
            assert sum(bool(r.is_error) for r in edits) == 1
            project = Project.open(created["project"])
            assert project.revision == 2
            assert project.deck.title == project.deck.slides[0].title
            assert len(set(tmp_path.iterdir()) - before) == 1

    asyncio.run(run())


@pytest.mark.skipif(not shutil.which("soffice"), reason="Requires Impress")
def test_real_optional_render(tmp_path):
    async def run():
        async with Client(_server(tmp_path / "render"), read_timeout_seconds=150) as client:
            rendered = _result(await client.call_tool("miyu_create", {**BRIEF, "check": True}))
            assert rendered["checked"] and Path(rendered["pdf"]).read_bytes().startswith(b"%PDF")

    asyncio.run(run())
