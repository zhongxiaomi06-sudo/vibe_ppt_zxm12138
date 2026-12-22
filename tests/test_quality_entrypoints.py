"""Exercise host controls and untrusted tool inputs without a model or network."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

from miyu import build
from miyu.cli import _parser, execute, main
from miyu.engine import serve_design

NODE = {"id": "headline", "role": "title", "text": "试验记录"}
DESIGN = {"width": 640, "height": 360, "nodes": [NODE]}


def test_cli_review_does_not_claim_success_for_an_unplaced_node(tmp_path, monkeypatch, capsys):
    inp, out = tmp_path / "input.json", tmp_path / "review"
    inp.write_text(json.dumps(DESIGN))
    args = ["miyu", "make", "surface", str(inp), "--observe", "-o", str(out)]
    monkeypatch.setattr(sys, "argv", args)
    assert main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "observe" and result["selected"] == "authored"
    assert result["needs_review"] is True and result["status"] == "needs_review"
    report = json.loads(Path(result["report"]).read_text())
    assert len(report["candidates"]) == 1
    assert (report["width"], report["height"]) == (640, 360)
    assert main() == 1
    error = capsys.readouterr()
    assert not error.out and json.loads(error.err)["error"] == "FileExistsError"


def test_cli_static_html_and_sdk_use_the_same_optimizer(tmp_path):
    page = '<main style="position:relative">\r\n<h1>同一份原稿</h1></main>'
    path = tmp_path / "local.html"
    path.write_bytes(page.encode())
    args = _parser().parse_args(
        [
            "make",
            "surface",
            str(path),
            "--optimize",
            "--size",
            "640",
            "360",
            "--budget",
            "2",
            "-o",
            str(tmp_path / "cli"),
        ]
    )
    cli = execute(args)
    sdk = build("surface", page, tmp_path / "sdk", optimize=True, size=(640, 360), budget=2)
    assert cli["target"] == sdk["target"] == "surface"
    assert cli["mode"] == sdk["mode"] == "optimize"
    assert 1 <= cli["candidates"] == sdk["candidates"] <= 2
    assert cli["needs_review"] == (cli["status"] == "needs_review")
    assert (tmp_path / "cli" / "source.html").read_bytes() == path.read_bytes()
    assert Path(cli["preview"]).read_bytes() == Path(sdk["preview"]).read_bytes()


@pytest.mark.parametrize(
    "target,options",
    [
        ("space", {"optimize": True}),
        ("slides", {"observe": True}),
        ("surface", {"optimize": True, "observe": True}),
        ("surface", {"optimize": "false"}),
        ("surface", {"budget": 3}),
        ("surface", {"size": (640, 360)}),
        ("surface", {"observe": True, "evidence": {}}),
        ("surface", {"optimize": True, "size": (800, 360)}),
        ("surface", {"optimize": True, "budget": 17}),
    ],
)
def test_host_controls_cannot_be_silently_ignored(tmp_path, target, options):
    with pytest.raises(ValueError):
        build(target, DESIGN, tmp_path / "result", **options)
    assert not list(tmp_path.iterdir())


def test_cli_error_never_produces_a_verified_receipt(tmp_path, monkeypatch, capsys):
    inp, out = tmp_path / "malformed.json", tmp_path / "bad"
    inp.write_text('{"nodes":[],"nodes":' + json.dumps([NODE]) + "}")
    args = ["miyu", "make", "surface", str(inp), "-o", str(out), "--optimize"]
    monkeypatch.setattr(sys, "argv", args)
    assert main() == 1
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["error"] == "ValueError"
    assert not out.exists()
    with pytest.raises(SystemExit):
        _parser().parse_args([*args[1:], "--observe"])


def test_cli_missing_renderer_reports_failure(tmp_path, monkeypatch, capsys):
    inp, out = tmp_path / "design.json", tmp_path / "bad"
    inp.write_text(json.dumps(DESIGN))
    monkeypatch.setattr(
        sys, "argv", ["miyu", "make", "surface", str(inp), "-o", str(out), "--observe"]
    )
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main() == 1
    failure = capsys.readouterr()
    assert not failure.out and json.loads(failure.err)["error"] == "RuntimeError"
    assert not out.exists()


def test_mcp_checks_the_host_canvas_and_workspace(tmp_path):
    root = tmp_path / "workspace"
    with pytest.raises(ValueError):
        serve_design(root, optimize=True, size=(4096, 4096))
    assert not root.exists()

    async def run():
        server = serve_design(root, optimize=True, size=(800, 400))
        spec = await server.call_tool("design_contract", {"target": "surface"})
        assert '"width":800,"height":400' in spec.content[0].text
        mismatch = await server.call_tool("design_build", {"target": "surface", "content": DESIGN})
        assert mismatch.is_error
        pages = {"target": "slides", "content": {"title": "提纲", "pages": [{"title": "结论"}]}}
        slides = await server.call_tool("design_build", pages)
        assert Path(slides.structured_content["pptx"]).is_file()
        root.rename(tmp_path / "former")
        root.mkdir()
        assert (await server.call_tool("design_build", pages)).is_error
        assert not list(root.iterdir())

    asyncio.run(run())


def test_mcp_does_not_forward_markup_paths_or_host_options(tmp_path):
    async def run():
        server = serve_design(tmp_path, optimize=True)
        for content in (
            "<main><h1>private</h1></main>",
            "/private/file",
            [DESIGN],
            {**DESIGN, "output": "/private/file"},
            {**DESIGN, "budget": 4},
            {"content": json.dumps(DESIGN), "path": "/private/file"},
            {"nodes": [{**NODE, "src": "https://private.invalid"}]},
            '{"nodes":[],"nodes":' + json.dumps([NODE]) + "}",
        ):
            res = await server.call_tool("design_build", {"target": "surface", "content": content})
            assert res.is_error and "private" not in str(res)
        for extra in ({"path": "private"}, {"observe": True}, {"target": "space"}):
            res = await server.call_tool(
                "design_build", {"target": "surface", "content": DESIGN, **extra}
            )
            assert res.is_error and "private" not in str(res)
        assert not list(tmp_path.iterdir())

    asyncio.run(run())


@pytest.mark.parametrize("flag", ["--observe", "--optimize"])
def test_real_stdio_is_structured_and_policy_is_host_owned(tmp_path, flag):
    async def run():
        root = tmp_path / "out"
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "miyu.cli", "design-mcp", flag, "--root", str(root), "--budget", "3"],
            cwd=tmp_path,
        )
        async with Client(server, read_timeout_seconds=40) as client:
            spec = await client.call_tool("design_contract", {"target": "surface"})
            assert "nodes" in spec.content[0].text
            args = {
                "target": "surface",
                "content": DESIGN if flag == "--optimize" else json.dumps(DESIGN),
            }
            result = await client.call_tool("design_build", args)
            assert not result.is_error
            receipt = result.structured_content
            assert receipt["mode"] == flag[2:]
            assert receipt["candidates"] <= (1 if flag == "--observe" else 3)
            assert receipt["needs_review"] == (receipt["status"] == "needs_review")
            assert Path(receipt["preview"]).is_relative_to(root)
            assert Path(receipt["preview"]).is_file()
            invalid = await client.call_tool(
                "design_build", {**args, "content": "<main>private</main>"}
            )
            assert invalid.is_error and "private" not in str(invalid)
            assert len(list(root.iterdir())) == 1

    asyncio.run(run())
