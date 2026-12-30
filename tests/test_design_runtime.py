"""End-to-end tests for target contracts, package integrity and local transport."""

import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from pptx import Presentation

from miyu import build, contract, export_runtime
from miyu.cli import _parser, execute

SAMPLE = {"title": "试验", "pages": [{"title": "两组数据", "chart": "m"}]}
EVIDENCE = {"m": {"source": "合成样本", "name": "数量", "labels": ["甲", "乙"], "values": [4, 3]}}


def test_surface_and_space_are_independent(tmp_path):
    source = "<!doctype html><body>示例</body>"
    for name in ["space", "surface"]:
        folder = tmp_path / name
        result = build(name, source, folder)
        assert not result["executed"]
        assert Path(result["html"]).read_text() == source
        assert (folder / "three.min.js").exists() == (name == "space")
        assert ("function space(" in (folder / "miyu.js").read_text()) == (name == "space")
        assert "Miyu.audit" in contract(name)
        assert len(contract(name)) < 720
        assert "fetch(" not in (folder / "miyu.js").read_text()
        with pytest.raises(FileExistsError):
            build(name, "other", folder)
        with pytest.raises(FileExistsError):
            export_runtime(folder)
        assert Path(result["html"]).read_text() == source
    with pytest.raises(ValueError):
        export_runtime(tmp_path / "error", "unknown")
    assert not (tmp_path / "error").exists()


def test_chart_authority_and_collisions(tmp_path):
    target = tmp_path / "delivery"
    for invalid in [{**SAMPLE, "evidence": EVIDENCE}, {**SAMPLE, "proof": False}, SAMPLE]:
        with pytest.raises(ValueError):
            build("slides", invalid, target)
        assert not target.exists()
    result = build("slides", SAMPLE, target, evidence=EVIDENCE)
    doc = Presentation(result["pptx"])
    assert next(x.chart for x in doc.slides[1].shapes if x.has_chart).series[0].values == (4, 3)
    with pytest.raises(FileExistsError):
        build("slides", SAMPLE, target, evidence=EVIDENCE)
    link = tmp_path / "folder"
    link.symlink_to(target)
    with pytest.raises(FileExistsError):
        build("space", "hello", link)


def test_new_and_legacy_cli(tmp_path):
    parser = _parser()
    assert parser.parse_args(["build", "in.md", "-o", "out.pptx"]).action == "build"
    assert len(execute(parser.parse_args(["contract", "slides"]))["help"]) < 360
    file = tmp_path / "user.html"
    file.write_text("<script>throw new Error('never run')</script>")
    result = execute(parser.parse_args(["make", "space", str(file), "-o", str(tmp_path / "ui")]))
    assert Path(result["html"]).read_bytes() == file.read_bytes()
    with pytest.raises(ValueError):
        build("surface", "", tmp_path / "empty")


def test_real_stdio(tmp_path):
    async def run():
        root = tmp_path / "out"
        evidence = tmp_path / "data.json"
        evidence.write_text(json.dumps(EVIDENCE))
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "miyu.cli", "design-mcp", "--root", str(root), "--evidence", str(evidence)],
            cwd=tmp_path,
        )
        async with Client(server, read_timeout_seconds=30) as c:
            assert {t.name for t in (await c.list_tools()).tools} == {
                "design_contract",
                "design_build",
            }
            spec = await c.call_tool("design_contract", {"target": "space"})
            assert "Miyu.space" in spec.content[0].text
            for target, data in [("slides", json.dumps(SAMPLE)), ("space", "<html></html>")]:
                res = await c.call_tool("design_build", {"target": target, "content": data})
                assert not res.is_error
                receipt = res.structured_content
                assert receipt["target"] == target
                assert Path(receipt.get("pptx") or receipt["html"]).is_file()
            rejected = await c.call_tool(
                "design_build", {"target": "slides", "content": '{"evidence":"sensitive"}'}
            )
            assert "error" in rejected.structured_content and "sensitive" not in str(rejected)
            assert len(list(root.iterdir())) == 2

    asyncio.run(run())
