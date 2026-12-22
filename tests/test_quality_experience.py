import json

import pytest

from miyu.quality_experience import generalize, record_feedback
from miyu.quality_surface import optimize_surface


def example(path, text, bg="#FFFFFF", locked=False):
    content = (
        f'<body style="margin:0"><main style="width:640px;height:360px;background:{bg}">'
        f'<div data-role="title" {"data-lock" if locked else ""} '
        f'style="position:absolute;left:50px;top:90px;color:#eee;font-size:32px">{text}</div></main>'
    )
    optimize_surface(content, path, size=(640, 360), budget=4)
    return path


def test_generalization_no_copy_or_overstatement(tmp_path):
    a = example(tmp_path / "client-name", "Private offering")
    b = example(tmp_path / "sibling", "其他任务", "#F8F8F8")
    c = example(tmp_path / "unresolved", "Lost", "#FAFAFA", True)
    assert generalize([a, a])["contrast"]["state"] == "single"
    record_feedback(a, "neutral", "Secret name")
    result = generalize([a, b])
    assert result["contrast"]["state"] == "candidate"
    for s in ("Secret", "Private", "client-name", "其他任务", "sha256", "Lost"):
        assert s not in json.dumps(result, ensure_ascii=False)
    assert generalize([a, b, c])["contrast"]["state"] == "review"
    assert json.loads((a / "feedback.jsonl").read_text())["note"] == "Secret name"
    record_feedback(b, "rejected", "")
    assert generalize([a, b])["contrast"]["state"] == "review"
    with pytest.raises(ValueError):
        record_feedback(a, "verified", "")
    (a / "index.png").write_bytes(b"x")
    with pytest.raises(ValueError):
        generalize([a, b])


def test_record_links_and_no_invented_feedback(tmp_path):
    path = example(tmp_path / "client", "Test")
    note = json.loads((path / "experience.json").read_text())
    assert note["feedback"] is None and note["transfer"] == "untested"
    for img in ("before", "after"):
        assert (path / note[img]["file"]).is_file()
    assert note["outcome"] == "verified"
    assert any(x["id"] == "contrast" and x["resolved"] for x in note["observations"])
