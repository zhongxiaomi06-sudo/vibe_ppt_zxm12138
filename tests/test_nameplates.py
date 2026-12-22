"""No event materials or real identities in regression tests."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pydantic import ValidationError

from miyu import nameplates
from miyu.identity import Brief, Style, parse, propose, sample_style, snapshot
from miyu.identity_review import corrected
from miyu.preview import PreviewError, _office

BRIEF = {
    "event": "River Club",
    "edition": "Summer",
    "guests": ["轻舟", "远山（山水）", "听雨 Sky Lee", "晴天的蓝色帐篷"],
}


@pytest.mark.parametrize(
    "raw,role",
    [
        ("白云（云 朵）", "alias"),
        ("原野 (小鹿)", "alias"),
        ("小溪 Jade P.", "bilingual"),
        ("雨辰", "single"),
        ("春天的纸飞机", "handle"),
        ("Rose Gold", "single"),
        ("新月（旧称）之旅", "handle"),
        ("海鸥  Rain", "bilingual"),
    ],
)
def test_identity_split_is_lossless(raw, role):
    i = parse(raw)
    assert i.raw == i.primary + i.join + i.secondary == raw
    assert i.role == role
    options = propose(raw)
    assert options[0].main == raw and all(o.main == i.primary for o in options[1:])
    assert all(o.span <= 953 for o in options)


@pytest.mark.parametrize("names", [[], [" "], ["前缀 "], ["后\n缀"], ["\x00"]])
def test_bad_input_is_explicit(names):
    with pytest.raises(ValidationError):
        Brief.model_validate({**BRIEF, "guests": names})


def test_invalid_style_and_ambiguous_source(tmp_path):
    with pytest.raises(ValidationError):
        Style.model_validate({"version": "future"})
    with pytest.raises(ValueError):
        nameplates(BRIEF, tmp_path / "unused", reference=tmp_path / "ref", style=Style())
    with pytest.raises(ValueError):
        nameplates({**BRIEF, "guests": ["很" * 60]}, tmp_path / "unused")
    assert not (tmp_path / "unused").exists()


def test_extraction_and_opt_in_reuse(tmp_path):
    ref = tmp_path / "local.png"
    Image.new("RGB", (96, 96), (249, 67, 158)).save(ref)
    style, proof = sample_style(ref)
    assert style.pink == "F9439E" and "blue" in proof["fallback"]
    old = replace(propose("灯火")[2], size=158)
    local = snapshot(style, [old])
    assert "灯火" not in local.model_dump_json()
    assert propose("晚霞", local)[-1].size == 158
    assert propose("晚霞")[-1].size != 158
    assert len(propose("海边 Sky", local)) == 3
    assert not style.seeds


def test_feedback_is_bounded_and_rejects_blind_mutation(tmp_path):
    p = propose("光影")[1]
    observed = {"main": {"optical_dx": 49, "left": 108, "right": 1064}, "secondary": None}
    refined = corrected(p, observed)
    assert -4 <= refined.shift < 0 and refined.size < p.size
    assert p.shift == 0
    with pytest.raises(FileExistsError):
        nameplates(BRIEF, tmp_path)


def test_production_staging_rejects_render_failure(tmp_path, monkeypatch):
    import importlib

    api = importlib.import_module("miyu.nameplates")

    def refuse(*args):
        raise PreviewError("render failed")

    monkeypatch.setattr(api, "preview_native", refuse)
    with pytest.raises(PreviewError):
        nameplates(BRIEF, tmp_path / "publish")
    assert not any(tmp_path.iterdir())


def test_local_office_end_to_end(tmp_path):
    try:
        _office()
    except PreviewError as exc:
        pytest.skip(str(exc))
    out = tmp_path / "first"
    result = nameplates(BRIEF, out, compare=True)
    assert result["rendered_candidates"] == 12
    report = json.loads(Path(result["audit"]).read_text())
    assert all(not p["final"]["issues"] for p in report["pages"])
    assert len(report["design"]["sides"]) == 4 == len(report["basic"]["sides"])
    shapes = Presentation(result["pptx"])
    for name, s in zip(BRIEF["guests"], shapes.slides, strict=True):
        assert s.notes_slide.notes_text_frame.text == name
        assert all(t.shape_type != MSO_SHAPE_TYPE.PICTURE for t in s.shapes)
    assert not any(n in (out / "style.json").read_text() for n in BRIEF["guests"])
    with pytest.raises(FileExistsError):
        nameplates(BRIEF, out)
