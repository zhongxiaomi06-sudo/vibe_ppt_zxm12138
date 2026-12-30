"""Use actual OOXML, native objects, and independent CLI invocations."""

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData

from miyu import (
    AgentError,
    Chart,
    Deck,
    LayoutError,
    Project,
    Slide,
    Source,
    compose,
    edit,
    export_pptx,
    jobs,
    prepare,
    preview,
    read_sources,
    resume,
)
from miyu.typography import fit

ROOT = Path(__file__).resolve().parents[1]


def command(*args, ok=True):
    result = subprocess.run(
        [sys.executable, "-m", "miyu.cli", *map(str, args)],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "MIYU_MODEL": ""},
    )
    assert result.returncode == (0 if ok else 1), result.stderr
    return json.loads(result.stdout if ok else result.stderr.splitlines()[-1])


def test_cli_lifecycle(tmp_path):
    project = tmp_path / "quick.miyu"
    initial = tmp_path / "initial.pptx"
    command("build", ROOT / "examples/quick.md", "--save", project, "-o", initial)
    before = command("show", project, "--full")
    result = command("edit", project, "p2", '{"title":"两种文件"}', "--if-revision", 1)
    assert result["revision"] == 2
    assert command("undo", project, "--if-revision", 1, ok=False)["error"] == "ValueError"
    command("undo", project)
    assert command("show", project, "--full") == before
    command("redo", project)
    latest = tmp_path / "latest.pptx"
    command("export", project, "-o", latest)
    with ZipFile(initial) as a, ZipFile(latest) as b:
        paths = [f"ppt/slides/slide{i}.xml" for i in range(1, 5)]
        assert [a.read(p) == b.read(p) for p in paths] == [True, False, True, True]
    assert command("move", project, "p2", 1)["slides"][0]["id"] == "p2"
    assert command("theme", project, "--theme", "tide")["theme"] == "tide"
    assert len(command("remove", project, "p4")["slides"]) == 3
    assert command("revise", project, "p2", "重写", ok=False)["error"] == "AgentError"
    assert Project.open(project).revision == 7


def test_malformed_cli_and_json_import(tmp_path):
    data = tmp_path / "slide.json"
    data.write_text(compose("# 输入\n## 证据\n原文").model_dump_json())
    output = tmp_path / "a.pptx"
    assert command("build", data, "-o", output)["pages"] == 2
    assert command("schema")["properties"]["schema_version"]["const"] == 1
    prior = output.read_bytes()
    data.write_text('{"unexpected":1}')
    assert command("build", data, "-o", output, ok=False)["error"] == "ValidationError"
    assert prior == output.read_bytes()


def test_jobs_recovery(tmp_path, monkeypatch):
    monkeypatch.delenv("MIYU_MODEL", raising=False)
    src = Source(id="s", label="原文", text="事实")
    path = prepare(tmp_path / "brief.job.json", "中文", [src])
    with pytest.raises(AgentError, match="未配置"):
        resume(path)
    assert json.loads(path.read_text())["status"] == "failed"
    with pytest.raises(FileExistsError):
        prepare(path, "换稿", [])
    src.text = "改后的材料"
    calls = []

    def local(brief, sources, *, model, theme):
        calls.append(model)
        assert sources[0].text == "事实"
        return Deck(title=brief, sources=sources, slides=[Slide(id="s1", title=brief, refs=["s"])])

    monkeypatch.setattr(jobs, "generate", local)
    recovered = resume(path, model="configured")
    assert resume(path) == recovered
    assert calls == ["configured"]
    assert json.loads(path.read_text())["attempts"] == 2


def _deck():
    source = read_sources([ROOT / "examples/data/births.csv"])[0]
    slide = Slide(
        id="chart",
        layout="chart",
        title="历年数据",
        refs=[source.id],
        visual=source.id,
        highlight="2024",
        notes="单位见图例",
    )
    return Deck(title="统计", sources=[source], slides=[slide])


def test_native_text_chart_workbook_roundtrip(tmp_path):
    path = export_pptx(_deck(), tmp_path / "source.pptx")
    deck = Presentation(path)
    slide = deck.slides[0]
    chart = next(s.chart for s in slide.shapes if s.has_chart)
    assert list(chart.series[0].values) == [1062, 956, 902, 954, 792]
    assert "births.csv" in slide.notes_slide.notes_text_frame.text
    title = next(s for s in slide.shapes if s.name == "chart/title")
    assert "a:ea typeface=" in title._element.xml
    title.text_frame.paragraphs[0].runs[0].text = "编辑测试"
    replacement = CategoryChartData()
    replacement.categories = ["甲", "乙"]
    replacement.add_series("校验样本", [2, 3])
    chart.replace_data(replacement)
    other = tmp_path / "edited.pptx"
    deck.save(other)
    updated = Presentation(other).slides[0]
    assert any(s.has_text_frame and s.text == "编辑测试" for s in updated.shapes)
    edited = next(s.chart for s in updated.shapes if s.has_chart)
    assert list(edited.series[0].values) == [2, 3]
    with ZipFile(io.BytesIO(edited.part.chart_workbook.xlsx_part.blob)) as z:
        assert b"<v>3</v>" in z.read("xl/worksheets/sheet1.xml")
    assert "历年数据" in "".join(
        s.text for s in Presentation(path).slides[0].shapes if s.has_text_frame
    )


def test_edit_overflow_cannot_replace_valid_export(tmp_path):
    path = export_pptx(_deck(), tmp_path / "deck.pptx")
    data = path.read_bytes()
    with pytest.raises(LayoutError, match="chart/body"):
        export_pptx(edit(_deck(), "chart", body="密" * 360), path)
    assert path.read_bytes() == data


def test_text_fit():
    style = {"leading": 1.22, "name": "cover"}
    assert fit("同一年出生人口\n是增还是减？", 443, 221, 60, 26, **style)[1] == [
        "同一年出生人口",
        "是增还是减？",
    ]
    assert fit("秘语 PPT 如何走出原型？", 443, 221, 60, 26, **style)[1] == [
        "秘语 PPT",
        "如何走出原型？",
    ]
    text = "合上论文，用自己的话说出一条发现和一个仍待验证的问题。"
    assert fit(text, 625, 151, 22, 15, leading=1.5, name="body")[1][-1] != "题。"


@pytest.mark.parametrize(
    "fields", [{"highlight": "1960"}, {"visual": "x"}, {"refs": []}, {"layout": "photo"}]
)
def test_invalid_reference(fields):
    with pytest.raises(ValueError):
        edit(_deck(), "chart", **fields)


@pytest.mark.parametrize(
    "labels,values",
    [
        (["A", "A"], [1, 2]),
        (["a", "b"], [1, 2, 3]),
        (["=1+1", "B"], [1, 2]),
        (["a", "b"], [0, float("nan")]),
    ],
)
def test_malformed_charts(labels, values):
    with pytest.raises(ValueError):
        Chart(name="表", labels=labels, values=values)


def test_native_picture_crop(tmp_path):
    data = tmp_path / "wide.png"
    Image.new("RGB", (800, 300), "#123456").save(data)
    asset = read_sources([data])[0]
    pages = [
        Slide(id="cover", layout="cover", title="图片", visual=asset.id, refs=[asset.id]),
        Slide(
            id="photo",
            layout="photo",
            title="局部",
            visual=asset.id,
            refs=[asset.id],
            detail={"x": 0.55, "y": 0.4},
        ),
    ]
    path = export_pptx(Deck(title="照片", sources=[asset], slides=pages), tmp_path / "photo.pptx")
    for page in Presentation(path).slides:
        for pic in [s for s in page.shapes if s.name.endswith(("/detail", "/image"))]:
            ratio = (
                800
                * (1 - pic.crop_left - pic.crop_right)
                / (300 * (1 - pic.crop_top - pic.crop_bottom))
            )
            assert ratio == pytest.approx(pic.width / pic.height, rel=0.001)
    with ZipFile(path) as z:
        assert len([f for f in z.namelist() if f.startswith("ppt/media/")]) == 1


@pytest.mark.skipif(not shutil.which("soffice"), reason="requires local Impress")
def test_real_render(tmp_path):
    path = export_pptx(_deck(), tmp_path / "sample.pptx")
    assert preview(path).read_bytes().startswith(b"%PDF")
