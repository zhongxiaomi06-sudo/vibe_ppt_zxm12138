"""Cross-layer tests using the same static browser used for delivery."""

import json
from pathlib import Path

import pytest

from miyu.quality_surface import optimize_surface

BASE = """<!doctype html><body style="margin:0">
<main style="background:white;position:relative;width:720px;height:460px">
<h1 data-role="title" style="position:absolute;left:45px;top:40px;margin:0;font-size:52px">一月</h1>
<p data-role="body" style="position:absolute;left:45px;top:166px;margin:0;font-size:32px;color:#eeeeee">内容不被修改</p>
<div data-role="brand" data-lock style="position:absolute;right:15px;bottom:24px;background:navy;width:80px;height:40px;"></div>
</main></body>"""


def test_original_gated_repair_and_receipt(tmp_path):
    out = tmp_path / "proof"
    data = optimize_surface(BASE, out, size=(720, 460), budget=4)
    report = json.loads(Path(data["report"]).read_bytes())
    assert report["candidates"][0]["hard"]["contrast"] > 0
    assert report["status"] == "verified" and report["selected"] != "authored"
    assert (out / "source.html").read_text() == BASE
    assert "内容不被修改" in Path(data["html"]).read_text()
    assert "内容不被修改" not in json.dumps(report, ensure_ascii=False)
    assert len(report["candidates"]) <= 4
    with pytest.raises(FileExistsError):
        optimize_surface(BASE, out)


def test_auto_has_a_real_choice(tmp_path):
    nodes = [
        {"id": "k" + str(i), "role": role, "text": text}
        for i, (role, text) in enumerate(
            [
                ("title", "三个步骤"),
                ("step", "检查说明"),
                ("step", "连接设备"),
                ("step", "记录读数"),
            ]
        )
    ]
    out = tmp_path / "auto"
    data = optimize_surface({"nodes": nodes}, out, budget=7)
    r = json.loads(Path(data["report"]).read_bytes())
    assert r["selected"] != "authored" and r["status"] == "verified"
    assert len(r["alternatives"]) >= 2 and all(
        (out / c["preview"]).is_file() for c in r["alternatives"]
    )


def test_locked_failure_never_masquerades_as_success(tmp_path):
    data = optimize_surface(
        BASE.replace("<p ", "<p data-lock "), tmp_path / "issue", size=(720, 460), budget=3
    )
    assert data["status"] == "needs_review" and data["selected"] == "authored"


def test_reject_active_and_keep_destination_clean(tmp_path):
    out = tmp_path / "bad"
    with pytest.raises((ValueError, RuntimeError)):
        optimize_surface(BASE + "<script>throw Error('unsafe')</script>", out)
    assert not out.exists()
