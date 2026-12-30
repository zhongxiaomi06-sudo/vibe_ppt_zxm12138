"""Deterministic integration tests. Exercise SDK, jobs and CLI with no local model or network."""

import json
import sys

import pytest
from pptx import Presentation

from miyu import (
    AgentError,
    Chart,
    Project,
    Source,
    agent,
    cli,
    design,
    edit,
    move,
    prepare,
    read_sources,
    resume,
    revise,
    studio,
)


def _doc(text, key="doc"):
    return Source(id=key, label="讲稿.md", text=text)


def _chart(key="table"):
    return Source(
        id=key,
        label="销量.csv",
        chart=Chart(name="销量", labels=["春", "冬"], values=[22, 33]),
    )


@pytest.fixture(autouse=True)
def local(monkeypatch):
    calls = []
    monkeypatch.delenv("MIYU_MODEL", raising=False)

    def no_network(*args, **kwargs):
        pytest.fail("规划单测禁止实际模型请求")

    def resolve(name):
        if name != "tiny":
            raise AgentError("未配置本地模型")
        return name

    def answer(endpoint, payload, timeout):
        assert endpoint == "chat" and payload["model"] == "tiny"
        assert payload["stream"] is False and timeout > 0
        schema = payload["format"]
        assert schema["additionalProperties"] is False
        fields = schema["properties"]
        assert set(schema["required"]) == set(fields)
        calls.append(fields)
        pick = {key: value["enum"][0] for key, value in fields.items()}
        if "support" in fields:
            pick["support"] = fields["support"]["enum"][-1]
        return {"done": True, "message": {"content": json.dumps(pick)}, "eval_count": 9}

    monkeypatch.setattr(agent, "_request", no_network)
    monkeypatch.setattr(studio, "_local_model", resolve)
    monkeypatch.setattr(studio, "_request", answer)
    return calls


def test_oral_brief_and_plain_sentences(local):
    brief = "云从哪里来？水汽冷却。形成小水滴。悬在空中。可以移动。也会消散。"
    deck = design(brief, [], model="tiny")
    assert len(local) == 2
    assert deck.sources[0].text == brief
    assert all(page.refs == ["brief"] for page in deck.slides)
    assert "".join(page.notes for page in deck.slides[1:]) == brief
    assert [len(q.sentences) for q in deck.direction.decisions] == [5, 1]
    assert all(q.tokens == 9 for q in deck.direction.decisions)
    assert deck.slides[1].title == "云从哪里来？"
    assert deck.slides[1].body == "可以移动。"
    assert deck.direction.model == "tiny"


def test_long_plain_sentence():
    sentence = (
        "本周完成了数据备份、校验、离线恢复和重新打开测试，验证了软件关闭之后资料依然能够正确读取。"
    )
    deck = design("工作周报", [_doc(sentence)], model="tiny")
    assert sentence in deck.slides[1].notes


@pytest.mark.parametrize("brief", ["", "   ", "字" * 2001])
def test_bad_brief_cannot_infer(brief, local):
    with pytest.raises(AgentError):
        design(brief, [], model="tiny")
    assert not local


@pytest.mark.parametrize("name", [None, "aliased-cloud", "https://remote"])
def test_model_guard_before_inference(name, local, monkeypatch):
    monkeypatch.setattr(studio, "_local_model", agent._local_model)
    with pytest.raises(AgentError):
        design("课堂科普", [], model=name)
    assert not local


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"done": True, "message": {"content": "not JSON"}},
        {"done": True, "message": {"content": "null"}},
        {"done": True, "message": {"content": "{}"}},
        {"done": False},
        {"done": "false"},
        {"done": True, "done_reason": "length"},
        {"done": True, "message": {"content": '{"lead":"3","support":"0","intent":"explain"}'}},
        {"done": True, "message": {"content": '{"lead":0,"support":"0","intent":"explain"}'}},
        {
            "done": True,
            "message": {"content": '{"lead":"0","support":"0","intent":"explain","title":"外文"}'},
        },
    ],
)
def test_rejects_malformed_incomplete_or_invalid_choice(monkeypatch, reply):
    if "done" in reply:
        valid = {"content": '{"lead":"0","support":"0","intent":"explain"}'}
        reply = {"message": valid, **reply}
    monkeypatch.setattr(studio, "_request", lambda *_: reply)
    with pytest.raises(AgentError):
        design("课程", [_doc("今天有雨。")], model="tiny")


def test_ambiguous_attachment_or_duplicate_id_rejected_before_chat(local):
    text = _doc("销量对照。\n![统计](销量.csv)")
    for sources in (
        [text, _chart("spring"), _chart("winter")],
        [_doc("标题。\n![统计](../未传入.csv)")],
        [_doc("甲。"), _doc("乙。")],
    ):
        with pytest.raises(AgentError):
            design("商业解读", sources, model="tiny")
    assert not local


def test_duplicate_names_disambiguated_by_id():
    deck = design(
        "汇报",
        [_doc("销量对照。\n![统计](winter)"), _chart("spring"), _chart("winter")],
        model="tiny",
    )
    assert deck.slides[1].visual == "winter"
    assert set(deck.slides[1].refs) == {"doc", "winter"}
    assert deck.direction.style == "ledger"


def test_title_origin_and_code_line_selection(local):
    report = _doc("检查无效输入。\n![入口](check.py)", "details")
    code = Source(id="source", label="check.py", text="\n# X\nif value is None:\n    return False")
    deck = design("源码解读", [_doc("# 一处边界条件"), report, code], model="tiny")
    assert "doc" in deck.slides[0].refs
    assert set(deck.slides[1].refs) == {"details", "source"}
    assert deck.direction.style == "technical"
    assert deck.direction.decisions[0].snippet == "if value is None:"
    assert "line" in local[0]


def test_numbers_never_borrowed_from_another_page():
    deck = design("业务", [_doc("春季销量。"), _chart()], model="tiny")
    with pytest.raises(AgentError):
        revise(deck, "s2", "标题改成「春季销量为 22」", model="tiny")
    updated = revise(deck, "s3", "标题改成「春季销量为 22」", model="tiny")
    assert updated.slides[2].title == "春季销量为 22"
    assert updated.sources == deck.sources


@pytest.mark.parametrize("patch", [{"refs": ["other"]}, {"visual": "other"}, {"layout": "closing"}])
def test_edit_cannot_rewire_planning_evidence(patch):
    deck = design("周报", [_doc("第一份。"), _doc("第二份。", "other")], model="tiny")
    with pytest.raises(ValueError):
        edit(deck, "s2", **patch)
    assert deck.slides[1].refs == ["doc"]


def test_empty_and_identical_revisions_rejected(local):
    deck = design("周报", [_doc("开始。信息。结束。")], model="tiny")
    local.clear()
    for instruction in ("   ", "标题改为「开始」"):
        with pytest.raises(AgentError):
            revise(deck, "s2", instruction, model="tiny")
    assert not local


def test_revision_project_reopen_and_history(tmp_path):
    path = tmp_path / "weekly.miyu"
    deck = design("项目周报", [_doc("开始。记录细节。需要验证。\n\n结束。")], model="tiny")
    project = Project.create(path, move(deck, "s2", 3))
    original = project.deck
    assert original.slides[2].id == "s2"
    first = project.commit(revise(original, "s2", "将标题改成另一句", model="tiny"))
    assert first.slides[2].title == "记录细节"
    project = Project.open(path)
    second = project.commit(revise(project.deck, "s2", "正文改为「仍需验证」", model="tiny"))
    third = project.commit(edit(second, "s2", notes="注意验证流程"))
    for version in (first, second, third):
        assert version.slides[:2] == original.slides[:2]
        assert version.sources == original.sources
        assert version.direction == original.direction
    reopened = Project.open(path)
    assert reopened.revision == 4
    assert reopened.deck == third
    assert reopened.undo() == second
    assert reopened.redo() == third


def test_job_failure_retry_and_replay(tmp_path, local):
    source = _doc("记录已保存。")
    path = prepare(tmp_path / "lesson.job.json", "记录", [source], engine="studio")
    source.text = "不应随外部修改。"
    with pytest.raises(AgentError):
        resume(path)
    assert json.loads(path.read_text())["status"] == "failed"
    assert not local
    deck = resume(path, model="tiny")
    assert deck.sources[0].text == "记录已保存。"
    assert deck.direction.engine == "studio/2"
    assert resume(path) == deck and len(local) == 1
    job = json.loads(path.read_text())
    assert (job["attempts"], job["status"], job["engine"]) == (2, "ready", "studio")


def test_cli_design_from_files(tmp_path, local, monkeypatch, capsys):
    source = tmp_path / "输入.txt"
    source.write_text("# 城市自然观察\n\n屋檐留下水迹。午后放晴。")
    project = tmp_path / "城市.miyu"
    pptx = tmp_path / "演示.pptx"
    argv = ["miyu", "design", str(project), "--brief", "课堂", "--source", str(source)]
    monkeypatch.setattr(sys, "argv", [*argv, "--model", "tiny", "-o", str(pptx)])
    assert cli.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["pages"] == len(Presentation(pptx).slides) == 2
    assert Project.open(project).deck.sources == read_sources(source)
    assert Project.open(project).deck.direction.model == "tiny"
    before = pptx.read_bytes()
    assert cli.main() == 1
    assert pptx.read_bytes() == before
    assert len(local) == 1


def test_uncited_revision_candidate_leaves_project_untouched(tmp_path, monkeypatch):
    path = tmp_path / "review.miyu"
    plan = design("周报", [_doc("进度。风险。计划。")], model="tiny")
    project = Project.create(path, plan)
    before = path.read_bytes()
    invalid = {"done": True, "message": {"content": '{"selection":"20"}'}}
    monkeypatch.setattr(studio, "_request", lambda *_: invalid)
    with pytest.raises(AgentError):
        project.commit(revise(project.deck, "s2", "选一条不同的标题", model="tiny"))
    assert path.read_bytes() == before
    assert Project.open(path).deck == plan


def test_sections_over_budget_avoid_model(local):
    with pytest.raises(AgentError):
        design("汇报", [_doc("\n\n".join(["一段。"] * 41))], model="tiny")
    assert not local


def test_cli_without_model_is_explicit_and_retryable(tmp_path, monkeypatch, capsys):
    project, target = tmp_path / "review.miyu", tmp_path / "review.pptx"
    monkeypatch.setattr(
        sys,
        "argv",
        ["miyu", "design", str(project), "--brief", "看上周数据。", "-o", str(target)],
    )
    assert cli.main() == 1
    assert not project.exists() and not target.exists()
    failure = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert failure["error"] == "AgentError"
    job = project.with_suffix(".job.json")
    assert json.loads(job.read_text())["status"] == "failed"
    monkeypatch.setattr(sys, "argv", ["miyu", "retry", str(job), str(project), "--model", "tiny"])
    assert cli.main() == 0
    assert Project.open(project).deck.direction.model == "tiny"


def test_quotation_can_contain_body_keyword_without_touching_body():
    deck = design("技术汇报", [_doc("进度。下一步。")], model="tiny")
    revised = revise(deck, "s2", "改标题为「说明进度」", model="tiny")
    assert revised.slides[1].title == "说明进度"
    assert revised.slides[1].body == deck.slides[1].body


@pytest.mark.parametrize("suffix", [".pdf", ".pptx"])
def test_design_never_overwrites_explicit_source(tmp_path, monkeypatch, capsys, local, suffix):
    source = tmp_path / ("original" + suffix)
    target = source.with_suffix(".pptx")
    project = tmp_path / "new.miyu"
    source.write_bytes(b"source bytes")
    # Verify rejection before any attempt to parse the input as Office or PDF.
    argv = ["miyu", "design", str(project), "--brief", "报告", "--source", str(source)]
    monkeypatch.setattr(sys, "argv", [*argv, "-o", str(target), "--pdf", "--model", "tiny"])
    assert cli.main() == 1
    assert "覆盖" in json.loads(capsys.readouterr().err.splitlines()[-1])["message"]
    assert source.read_bytes() == b"source bytes"
    assert not project.exists() and not project.with_suffix(".job.json").exists()
    assert not local
