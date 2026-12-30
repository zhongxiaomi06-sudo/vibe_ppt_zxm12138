"""Local adapter boundary tests. The opt-in Ollama smoke test uses public facts."""

import json
import os

import pytest

from miyu import agent
from miyu.models import Chart, Deck, Slide, Source

WATER = Source(
    id="water",
    label="新华社，良渚古城遗址申遗报道",
    text="2009年至2015年考古发现，良渚古城外围有11条水坝组成的水利系统。",
    url="https://www.moe.gov.cn/jyb_xwfb/s5147/201801/t20180131_326103.html",
)
JADE = Source(
    id="jade",
    label="浙江省，良渚文明报道",
    text="良渚出土的玉器中有玉琮，玉器象征权力。良渚古城遗址在2019年申遗成功。",
    url="https://www.zjsjw.gov.cn/toutiao/201907/t20190708_2611986.shtml",
)
BRIEF = "为第一次来良渚的高中生写三页博物馆导览。封面后对比水坝与玉琮，结尾用一个问题引导观察。"
EDIT = "只把标题改为「从水坝到玉琮」，保留其余内容。"
LOCAL = {"details": {"format": "gguf"}, "capabilities": ["completion"]}


def page(**changes):
    return {
        "layout": "focus",
        "title": "寻找良渚的水坝",
        "body": "古城外围有11条水坝。",
        "items": [],
        "refs": ["water"],
        "visual": "",
        "notes": "",
        **changes,
    }


def response(*pages):
    return {"done": True, "message": {"content": json.dumps({"slides": pages})}}


def transport(monkeypatch, *responses):
    calls = []
    queue = iter(responses)

    def request(endpoint, payload, timeout):
        calls.append((endpoint, payload))
        assert 0 < timeout <= 240
        return LOCAL if endpoint == "show" else next(queue)

    monkeypatch.setattr(agent, "_request", request)
    monkeypatch.setenv("MIYU_MODEL", "qwen2.5:7b")
    return calls


def test_missing_model_does_not_call_network(monkeypatch):
    calls = transport(monkeypatch)
    monkeypatch.delenv("MIYU_MODEL")
    with pytest.raises(agent.AgentError, match="未配置"):
        agent.generate(BRIEF, [WATER])
    assert not calls


def test_remote_alias_blocked_before_sending_sources(monkeypatch):
    calls = []

    def request(endpoint, payload, timeout):
        calls.append((endpoint, payload))
        return {**LOCAL, "remote_host": "https://example.com"}

    monkeypatch.setattr(agent, "_request", request)
    with pytest.raises(agent.AgentError, match="本地"):
        agent.generate(BRIEF, [WATER], model="alias")
    assert calls == [("show", {"model": "alias"})]


def test_no_proxy_or_redirect(monkeypatch):
    opened = []

    class Redirect:
        status = 302

        def __init__(self, host, port, timeout):
            opened.append((host, port))

        def request(self, method, path, body, headers):
            assert method == "POST" and path == "/api/show"
            assert json.loads(body) == {"model": "qwen2.5:7b"}

        def getresponse(self):
            return self

        def close(self):
            pass

    monkeypatch.setenv("HTTP_PROXY", "http://example.com")
    monkeypatch.setattr(agent, "HTTPConnection", Redirect)
    with pytest.raises(agent.AgentError, match="302"):
        agent.generate(BRIEF, [WATER], model="qwen2.5:7b")
    assert opened == [("127.0.0.1", 11434)]


@pytest.mark.parametrize(
    "bad_page",
    [
        page(title="99条水坝"),
        page(notes="2019年", refs=["water"]),  # Present in JADE, which was not cited.
        page(body="11.5条水坝"),
        page(body="11%"),
        page(body="11 万元"),
        page(body="三十条水坝"),
        page(refs=["missing"]),
        page(refs=[]),
        page(layout="compare"),
        page(layout="chart", visual="water"),
        page(chart={"values": [1, 2]}),
    ],
)
def test_rejects_bad_output_and_explicit_retry(monkeypatch, bad_page):
    transport(monkeypatch, response(bad_page), response(page()))
    with pytest.raises(agent.AgentError) as error:
        agent.generate("写一页", [WATER, JADE])
    assert "良渚" not in str(error.value)
    deck = agent.generate("写一页", [WATER, JADE])
    assert deck.slides[0].body == page()["body"]


def test_local_chart_authority_and_image_privacy(monkeypatch):
    photo = Source(id="photo", label="实拍", image="NO_IMAGE_IN_PROMPT")
    data = Source(
        id="data",
        label="表格",
        chart=Chart(name="测试数据", labels=["甲", "乙"], values=[7891, 1234]),
    )
    chart = page(layout="chart", body="", refs=["data"], visual="data")
    calls = transport(monkeypatch, response(chart))
    deck = agent.generate("做一页", [photo, data])
    request = calls[1][1]
    assert request["format"]["type"] == "object" and request["stream"] is False
    assert "NO_IMAGE_IN_PROMPT" not in str(request) and "7891" not in str(request)
    assert deck.sources == [photo, data] and deck.slides[0].visual == data.id


def test_standalone_brief_is_recorded(monkeypatch):
    transport(monkeypatch, response(page(refs=["brief"])))
    deck = agent.generate(WATER.text, [])
    assert deck.sources[0].id == "brief" and deck.sources[0].text == WATER.text


def test_revision_keeps_identity_and_other_pages(monkeypatch):
    first = Slide(id="first", layout="cover", title="良渚", refs=["water"])
    second = Slide(id="target", title="旧标题", kicker="现场", refs=["water"])
    deck = Deck(title="导览", slides=[first, second], sources=[WATER])
    before = deck.model_dump()
    transport(monkeypatch, response(page(), page()), response(page(title="从水坝到玉琮")))
    with pytest.raises(agent.AgentError, match="1 页"):
        agent.revise(deck, "target", EDIT)
    with pytest.raises(agent.AgentError, match="指定"):
        agent.revise(deck, "missing", EDIT)
    revised = agent.revise(deck, "target", EDIT)
    assert deck.model_dump() == before
    assert revised.slides[1] == second.model_copy(update={"title": "从水坝到玉琮"})
    assert revised.slides[0] == first
    revised.slides[0].title = "其他"
    assert deck.slides[0] == first
    assert revised.slides[1].kicker == "现场" and revised.slides[1].id == "target"


@pytest.mark.skipif(not os.getenv("MIYU_OLLAMA_SMOKE"), reason="需显式启用真实本地推理")
def test_real_ollama():
    model = os.environ["MIYU_OLLAMA_SMOKE"]
    deck = agent.generate(BRIEF, [WATER, JADE], model=model)
    print(deck.model_dump_json(exclude={"sources"}))
    assert len(deck.slides) == 3
    edited = agent.revise(deck, "s2", EDIT, model=model)
    print(edited.slides[1].model_dump_json())
    assert edited.slides[1] == deck.slides[1].model_copy(update={"title": "从水坝到玉琮"})
    assert deck.slides[0] == edited.slides[0] and deck.slides[2] == edited.slides[2]


@pytest.mark.parametrize(
    "task, expected",
    [
        ("为高中生写三页", 3),
        ("共 6 页", 6),
        ("写两页", 2),
        ("第二页做对比", None),
        ("每一页只讲一点", None),
    ],
)
def test_explicit_page_count(task, expected):
    assert agent._page_count(task) == expected


def test_model_limits_fail_before_transmission(monkeypatch):
    calls = transport(monkeypatch)
    for task in ("写十二页", "写0页", "长" * 5000):
        with pytest.raises(agent.AgentError):
            agent.generate(task, [WATER])
    assert not calls


def test_revision_rejects_wrong_title_and_missing_numbers(monkeypatch):
    deck = Deck(title="导览", sources=[WATER], slides=[Slide(id="a", title="水坝", refs=["water"])])
    transport(monkeypatch, response(page()), response(page(title="2024年")), response(page()))
    with pytest.raises(agent.AgentError, match="指定标题"):
        agent.revise(deck, "a", EDIT)
    with pytest.raises(agent.AgentError, match="数字"):
        agent.revise(deck, "a", "只把标题改为「2024年」")
    updated = agent.revise(deck, "a", "重写这一页，简练具体。")
    assert updated.slides[0].body == page()["body"]
    assert deck.slides[0].body == ""
