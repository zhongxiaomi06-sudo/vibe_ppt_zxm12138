"""Offline blind-review tests. Never read or generate real submissions."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

with pytest.MonkeyPatch.context() as _imports:
    _imports.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from experiments.quality import review
    from experiments.quality.collect import submission

CASE = {"id": "fixture", "width": 480, "height": 320, "brief": "一张测试页。"}
SOURCE = """<!doctype html><body style="margin:0">
<main style="position:relative;background:white;width:480px;height:320px">
<h1 data-role="title">标题</h1><p data-role="body">测试内容</p></main></body>"""


def digest(data):
    return sha256(data).hexdigest()


def collect(root, arm, *, source=SOURCE, case=CASE, **overrides):
    """Write only the wire artifacts used by the collectors."""
    folder = root / case["id"] / arm
    (folder / "site").mkdir(parents=True)
    prompt, tool = submission(case)
    kimi = arm in "AB"
    files = {"prompt.txt": prompt, "tool.txt": tool, "transport.py": "do not execute"}
    if kimi:
        files["agent.md"] = "kimi"
    for name, text in files.items():
        (folder / name).write_bytes(text.encode())
    run = {
        "arm": arm,
        "program": "Kimi Code" if kimi else "Codex CLI",
        "model": "k" if kimi else "c",
        "version": "1.0",
        "inputs": {name: digest(s.encode()) for name, s in files.items()},
        "seconds": 1.75,
        "ok": True,
        "sealed": True,
        "exit": 0,
        "prompt_sha256": digest(prompt.encode()),
        "html_sha256": digest(source.encode()),
    }
    if not kimi:
        run["effort"] = "high"
    run.update(overrides)
    (folder / "run.json").write_text(json.dumps(run))
    (folder / "raw.html").write_bytes(source.encode())
    (folder / "site/index.html").write_bytes(source.encode())
    return folder


@pytest.fixture()
def renders(monkeypatch):
    """Stub the host for protocol edge cases. A CLI test uses the actual renderer."""
    seen = []

    def render(source, out, *, size, budget, observe):
        seen.append((source, observe, budget))
        out.mkdir()
        names = ["authored"] if observe else ["authored", "move"]
        candidates = []
        for index, name in enumerate(names):
            image = Image.new("RGB", size, "white" if not index else "black")
            if not index:
                image.save(out / "authored.png")
            path = out / "index.png"
            image.save(path)
            candidates.append({"name": name, "sha256": digest(path.read_bytes())})
        report = {
            "schema": "miyu.quality/1",
            "source_sha256": digest(source.encode()),
            "width": size[0],
            "height": size[1],
            "selected": names[-1],
            "candidates": candidates,
            "reason": "observe" if observe else "repair",
            "status": "verified",
        }
        (out / "report.json").write_text(json.dumps(report))

    monkeypatch.setattr(review, "optimize_surface", render)
    return seen


def test_blind_separation(tmp_path, renders):
    root, out = tmp_path / "runs", tmp_path / "review"
    for arm in "ABCD":
        folder = collect(root, arm, source=SOURCE + f"<!--{arm}-->")
        (folder / "usage.json").write_text('[{"output": 5}]')
    result = review.review([CASE], root, out)
    assert json.loads((out / "manifest.json").read_bytes()) == result
    assert renders == [(SOURCE + f"<!--{arm}-->", arm in "AC", 8) for arm in "ABCD"]
    rows = result["cases"][0]["arms"]
    for arm, row in rows.items():
        assert row["seconds"] == 1.75 and row["usage_state"] == "present"
        assert row["observe"] == (arm in "AC") and row["changed"] == (arm in "BD")
        assert row["status"] == "verified"
        assert (out / row["input_dir"] / "raw.html.txt").read_bytes() == (
            root / CASE["id"] / arm / "raw.html"
        ).read_bytes()
    group, *pairs = result["cases"][0]["sheets"]
    assert group["kind"] == "independent" and group["complete"]
    assert sorted((s["arm"], s["variant"]) for s in group["slots"]) == [
        ("A", "authored"),
        ("B", "index"),
        ("C", "authored"),
        ("D", "index"),
    ]
    assert sorted(s["slots"][0]["arm"] for s in pairs) == ["B", "D"]
    for pair in pairs:
        assert pair["kind"] == "same_draft" and pair["complete"]
        assert len({s["arm"] for s in pair["slots"]}) == 1
        assert sorted(s["variant"] for s in pair["slots"]) == ["authored", "index"]
    assert all(p.suffix == ".png" for p in (out / "blind").rglob("*") if p.is_file())
    with pytest.raises(FileExistsError):
        review.review([CASE], root, out)


@pytest.mark.parametrize(
    "field",
    [
        "prompt.txt",
        "tool.txt",
        "transport.py",
        "agent.md",
        "arm",
        "program",
        "model",
        "version",
        "effort",
        "wrong_case",
        "inputs",
    ],
)
def test_mixed_inputs_refused_before_any_render(tmp_path, renders, field):
    root, out = tmp_path / "runs", tmp_path / "review"
    arms = "CD" if field == "effort" else "AB"
    collect(root, arms[0])
    folder = collect(root, arms[1])
    if field.endswith((".txt", ".md", ".py")):
        with (folder / field).open("ab") as f:
            f.write(b" ")
    elif field != "wrong_case":
        run = json.loads((folder / "run.json").read_bytes())
        run[field] = "wrong"
        (folder / "run.json").write_text(json.dumps(run))
    case = dict(CASE, brief="另一个题目") if field == "wrong_case" else CASE
    with pytest.raises(ValueError):
        review.review([case], root, out)
    assert not renders and not out.exists()


def test_interruption_keeps_evidence_and_other_arms(tmp_path, renders):
    root, out = tmp_path / "runs", tmp_path / "review"
    partial = collect(root, "A", source="<main>")
    (partial / "run.json").write_text('{"arm":"A","model":"k"}')
    (partial / "site/index.html").unlink()
    good = collect(root, "B")
    (good / "usage.json").write_text("truncated")
    collect(root, "D", ok=False, exit=124, sealed=False)
    case = review.review([CASE], root, out)["cases"][0]
    rows = case["arms"]
    assert [rows[a]["status"] for a in "ABCD"] == [
        "interrupted",
        "verified",
        "missing_arm",
        "interrupted",
    ]
    assert (out / rows["A"]["input_dir"] / "raw.html.txt").read_bytes() == b"<main>"
    assert rows["B"]["usage_state"] == "invalid" and rows["C"]["seconds"] is None
    assert renders == [(SOURCE, False, 8)]
    assert sum(c["complete"] for c in case["sheets"]) == 1
    assert sum(s["available"] for s in case["sheets"][0]["slots"]) == 1


def test_untrusted_seals_and_failed_cli_are_never_scored(tmp_path, renders):
    root, out = tmp_path / "runs", tmp_path / "review"
    (collect(root, "A") / "site/index.html").write_text("<main/>")
    collect(root, "B", html_sha256=None)
    collect(root, "C", sealed=False)
    collect(root, "D", exit=1, ok=False)
    case = review.review([CASE], root, out)["cases"][0]
    assert [case["arms"][a]["status"] for a in "ABCD"] == [
        "seal_mismatch",
        "hash_mismatch",
        "unsealed",
        "generation_failed",
    ]
    assert not renders
    assert not any(s["available"] for sheet in case["sheets"] for s in sheet["slots"])


def test_cli_partial_actual_renderer(tmp_path):
    root, out = tmp_path / "runs", tmp_path / "review"
    collect(root, "A")
    collect(root, "B")
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([CASE]))
    cmd = [sys.executable, review.__file__, str(root), str(out), "--cases", str(cases)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
    assert result.returncode == 1, result.stderr
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["available"] == 2 and manifest["expected"] == 4
    rows = manifest["cases"][0]["arms"]
    assert rows["A"]["changed"] is False and rows["B"]["observe"] is False
    for arm in "AB":
        assert rows[arm]["pictures"]["authored"]["sha256"]
        assert (out / rows[arm]["report"]).is_file()
    assert Path(out / "blind/fixture/independent.png").is_file()


def test_render_fault_and_mixed_proof_leave_holes(tmp_path, renders, monkeypatch):
    root, out = tmp_path / "runs", tmp_path / "review"
    for arm in "ABCD":
        collect(root, arm, source=SOURCE + f"<!--{arm}-->")
    render = review.optimize_surface

    def unreliable(source, proof, **kwargs):
        if source.endswith("A-->"):
            raise RuntimeError("synthetic browser fault")
        render(source, proof, **kwargs)
        if source.endswith("B-->"):
            (proof / "index.png").write_bytes((proof / "authored.png").read_bytes())

    monkeypatch.setattr(review, "optimize_surface", unreliable)
    rows = review.review([CASE], root, out)["cases"][0]["arms"]
    assert [rows[a]["status"] for a in "ABCD"] == [
        "render_failed",
        "invalid_proof",
        "verified",
        "verified",
    ]
    assert rows["A"]["error_type"] == "RuntimeError" and len(renders) == 3
    assert (out / rows["A"]["input_dir"] / "raw.html.txt").exists()


def test_different_observed_models_block_even_if_cli_arguments_match(tmp_path, renders):
    root, out = tmp_path / "runs", tmp_path / "review"
    for arm in "AB":
        collect(root, arm, usage={"status": "observed", "models": [arm]})
    with pytest.raises(ValueError):
        review.review([CASE], root, out)
    assert not renders and not out.exists()


def test_linked_seal_is_not_read(tmp_path, renders):
    root, out = tmp_path / "runs", tmp_path / "review"
    folder = collect(root, "C")
    (folder / "site").rename(folder / "other")
    (folder / "site").symlink_to(folder / "other", target_is_directory=True)
    with pytest.raises(ValueError):
        review.review([CASE], root, out)
    assert not renders and not out.exists()
