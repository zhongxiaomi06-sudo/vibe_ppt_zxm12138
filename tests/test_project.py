"""Real disk and interpreter boundaries for the project store."""

import json
import subprocess
import sys

import pytest

from miyu.models import Deck, Slide, Source
from miyu.project import HISTORY_LIMIT, Project, ProjectConflictError, edit, move, remove, retheme


@pytest.fixture
def deck():
    return Deck(
        title="课堂汇报",
        sources=[Source(id="notes", label="课程笔记", text="一次写入、多页复用")],
        slides=[
            Slide(id="a", title="封面", layout="cover"),
            Slide(id="b", title="问题", body="怎样让引用可追溯？", refs=["notes"]),
            Slide(id="c", title="总结", layout="closing"),
        ],
    )


def test_edit_isolated_by_stable_id(deck):
    original = deck.model_dump()
    changed = edit(deck, "b", title="动机", notes="请先提问")
    assert changed.slides[1].title == "动机"
    assert changed.slides[1].notes == "请先提问"
    assert changed.slides[1].refs == ["notes"]
    assert changed.slides[::2] == deck.slides[::2]
    moved = move(changed, "b", 3)
    assert [item.id for item in moved.slides] == ["a", "c", "b"]
    assert move(moved, "b", 2) == changed
    trimmed = remove(moved, "a")
    assert trimmed.slides == moved.slides[1:]
    assert retheme(trimmed, "tide").theme == "tide"
    changed.slides[1].refs.clear()
    assert deck.model_dump() == original


@pytest.mark.parametrize("position", [0, -1, 4, True, 2.5])
def test_invalid_move(deck, position):
    with pytest.raises(ValueError):
        move(deck, "b", position)


@pytest.mark.parametrize(
    "fields", [{"id": "new"}, {"refs": ["missing"]}, {"theme": "ember"}, {"title": ""}, {}]
)
def test_invalid_page_edits(deck, fields):
    with pytest.raises(ValueError):
        edit(deck, "b", **fields)


def test_remove_guards(deck):
    with pytest.raises(ValueError):
        remove(deck, "absent")
    with pytest.raises(ValueError):
        remove(remove(remove(deck, "b"), "a"), "c")


def test_persistent_history_and_fork(tmp_path, deck):
    path = tmp_path / "子目录" / "课程 1.miyu"
    project = Project.create(path, deck)
    assert project.revision == 1
    with pytest.raises(ValueError):
        project.undo()
    original = project.deck
    changed = edit(original, "b", title="新问题")
    assert project.commit(changed) == changed
    reopened = Project.open(path)
    assert reopened.deck == changed
    assert reopened.undo() == original
    assert Project.open(path).redo() == changed
    assert Project.open(path).undo() == original
    fork = Project.open(path)
    assert fork.revision == 5 and fork.can_redo
    fork.commit(retheme(original, "ember"))
    assert not Project.open(path).can_redo
    with pytest.raises(ValueError):
        fork.redo()
    assert Project.open(path).revision == 6
    assert path.read_text("utf-8").count("一次写入、多页复用") == 1


def test_snapshot_cannot_mutate_project(tmp_path, deck):
    project = Project.create(tmp_path / "project.miyu", deck)
    deck.slides.clear()
    snapshot = project.deck
    snapshot.sources[0].text = "擅改来源"
    snapshot.slides[1].refs.clear()
    with pytest.raises(ValueError, match="来源"):
        project.commit(snapshot)
    assert project.revision == 1
    assert project.deck.slides[1].refs == ["notes"]
    assert project.deck.sources[0].text == "一次写入、多页复用"
    with pytest.raises(ValueError):
        project.commit(project.deck.model_copy(update={"slides": []}))


def test_existing_file_and_corruption(tmp_path, deck):
    path = tmp_path / "project.miyu"
    project = Project.create(path, deck)
    project.commit(edit(deck, "b", notes="保留旧版"))
    with pytest.raises(FileExistsError):
        Project.create(path, deck)
    record = json.loads(path.read_bytes())
    record["versions"][0]["slides"][1]["refs"] = ["missing"]
    path.write_text(json.dumps(record), "utf-8")
    with pytest.raises(ValueError):
        Project.open(path)
    with pytest.raises(ProjectConflictError):
        project.undo()
    assert project.revision == 2


def test_reopen_in_another_process_and_reject_stale_writer(tmp_path, deck):
    path = tmp_path / "project.miyu"
    stale = Project.create(path, deck)
    code = """
from miyu.project import Project, edit
import sys
project = Project.open(sys.argv[1])
project.commit(edit(project.deck, 'b', title='另一进程提交'))
"""
    subprocess.run([sys.executable, "-c", code, str(path)], check=True)
    with pytest.raises(ProjectConflictError):
        stale.commit(retheme(deck, "tide"))
    assert stale.revision == 1 and stale.deck == deck
    current = Project.open(path)
    assert current.revision == 2 and current.deck.slides[1].title == "另一进程提交"
    assert current.undo() == deck


def test_failed_replace_preserves_prior_revision(tmp_path, deck, monkeypatch):
    path = tmp_path / "project.miyu"
    project = Project.create(path, deck)
    before = path.read_bytes()
    changed = edit(deck, "b", title="保存重试")

    def fail(*args):
        raise OSError("无法写入")

    with monkeypatch.context() as patch:
        patch.setattr("miyu.project.os.replace", fail)
        with pytest.raises(OSError):
            project.commit(changed)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".miyu-*"))
    assert project.revision == 1 and project.deck == deck
    project.commit(changed)
    assert Project.open(path).deck == changed


def test_history_bounded(tmp_path, deck):
    path = tmp_path / "project.miyu"
    project = Project.create(path, deck)
    for index in range(HISTORY_LIMIT + 2):
        project.commit(edit(deck, "b", title=f"第 {index} 次修改"))
    reopened = Project.open(path)
    for _ in range(HISTORY_LIMIT):
        reopened.undo()
    assert reopened.deck.slides[1].title == "第 1 次修改"
    assert not reopened.can_undo
