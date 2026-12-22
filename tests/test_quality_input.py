"""Protocol fixtures are synthetic, with no network or model credentials."""

import json
from copy import deepcopy

import pytest
from lxml.html import fromstring

from miyu.quality_input import normalize_design, render_design

TITLE = {"id": "h", "role": "title", "text": "  默认 <script> & 方向  ", "bold": True}
INTENT = {
    "width": 960,
    "height": 540,
    "background": "#eeeeee",
    "nodes": [
        TITLE,
        {
            "id": "x",
            "role": "body",
            "text": "甲\n乙",
            "group": "g",
            "box": [32, 100, 230, 100],
            "color": "#AB1234",
            "font": 22,
        },
    ],
}
TEXT = json.dumps(INTENT, ensure_ascii=False)
TOOL = {"name": "submit_design", "arguments": TEXT}


def chat(**kwargs):
    return {"choices": [{"message": {"role": "assistant", **kwargs}, "finish_reason": "stop"}]}


def stream(delta, finish=None):
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


@pytest.mark.parametrize(
    "wrapped",
    [
        INTENT,
        TEXT,
        "\n" + TEXT + "\n",
        "\x60\x60\x60json\n" + TEXT + "\n\x60\x60\x60",
        chat(content=TEXT),
        chat(content=[{"type": "text", "text": TEXT}]),
        chat(content=None, tool_calls=[{"type": "function", "function": TOOL}]),
        chat(function_call=TOOL),
        {"output_text": TEXT},
        {
            "output": [
                {"type": "reasoning"},
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": TEXT}],
                },
            ]
        },
        {"output": [{"type": "function_call", **TOOL}]},
        {
            "content": [
                {"type": "thinking", "thinking": "none"},
                {"type": "tool_use", "name": "design", "input": INTENT},
            ]
        },
        {"content": [{"type": "text", "text": TEXT}]},
        {
            "content": [
                {
                    "type": "tool_use",
                    "name": "design_build",
                    "input": {"target": "surface", "content": TEXT},
                }
            ]
        },
        [
            stream({"content": TEXT[:18]}),
            stream({"content": TEXT[18:]}, "stop"),
            {"choices": [], "usage": {}},
        ],
        [
            stream(
                {
                    "tool_calls": [
                        {"index": 0, "function": {"name": "submit_design", "arguments": TEXT[:22]}}
                    ]
                }
            ),
            stream(
                {"tool_calls": [{"index": 0, "function": {"arguments": TEXT[22:]}}]}, "tool_calls"
            ),
        ],
    ],
)
def test_protocol_equivalence(wrapped):
    old = deepcopy(wrapped)
    expected = normalize_design(INTENT)
    assert normalize_design(wrapped) == expected == normalize_design(expected)
    assert wrapped == old
    assert render_design(wrapped) == render_design(INTENT)


def test_dom_is_inert_preserves_order_and_measurable_auto_nodes():
    doc = fromstring(render_design(INTENT))
    (main,) = doc.xpath("//main")
    assert [n.get("id") for n in main] == ["h", "x"]
    assert [n.get("data-role") for n in main] == ["title", "body"]
    assert main[0].get("data-auto") is not None and main[1].get("data-auto") is None
    assert main[1].get("data-group") == "g"
    assert "width:960px" in main.get("style")
    assert "position:absolute" in main[0].get("style")
    assert main[0].text == TITLE["text"] and main[1].text == "甲\n乙"
    assert not doc.xpath("//script|//*[@src or @href or @onclick]")


@pytest.mark.parametrize(
    "bad",
    [
        {"choices": chat(content=TEXT)["choices"] * 2},
        {**chat(content=TEXT), "output_text": TEXT},
        chat(content=TEXT, tool_calls=[{"type": "function", "function": TOOL}]),
        chat(content=TEXT, refusal="no"),
        {"content": [{"type": "tool_use", "input": INTENT, "name": "shell"}]},
        chat(
            function_call={
                "name": "design_build",
                "arguments": {"target": "space", "content": TEXT},
            }
        ),
        {"output": [{"type": "function_call", **TOOL}] * 2},
        {"output_text": TEXT, "status": "incomplete"},
        [stream({"content": TEXT})],
        [stream({"content": TEXT}, "length")],
        [stream({"tool_calls": [{"index": 1, "function": TOOL}]}, "tool_calls")],
        [stream({"content": TEXT}, "stop"), stream({"content": TEXT}, "stop")],
        chat(content=TEXT.replace('"width":', '"width": 3, "width":')),
        TEXT + " unknown",
        TEXT + TEXT,
        "not-json",
        "{}",
        "[]",
        None,
        {**INTENT, "score": 99},
        {**INTENT, "width": True},
        {**INTENT, "height": 90000},
        {**INTENT, "height": 3000, "width": 3000},
        {"nodes": [{**TITLE, "id": f"m{k}"} for k in range(33)]},
        {"nodes": [{**TITLE, "role": "decor"}]},
        {**chat(content=TEXT), "proof": True},
        chat(content=TEXT, locked=True),
        {"choices": [{"message": {"content": TEXT}, "finish_reason": None}]},
        {"choices": [{"message": {"content": TEXT}, "finish_reason": "length"}]},
        [
            {"id": "a", **stream({"content": TEXT[:8]})},
            {"id": "b", **stream({"content": TEXT[8:]}, "stop")},
        ],
        {"role": "user", "content": TEXT},
        {**INTENT, "nodes": [TITLE, TITLE]},
        {**INTENT, "nodes": []},
    ],
)
def test_reject_ambiguous_or_untrusted_payloads(bad):
    with pytest.raises(ValueError):
        normalize_design(bad)


@pytest.mark.parametrize(
    "patch",
    [
        {"id": 'x" onclick="a'},
        {"role": "undefined"},
        {"role": "background"},
        {"group": "a>"},
        {"text": " \n"},
        {"text": "\0hi"},
        {"text": "x" * 600000},
        {"font": True},
        {"font": float("nan")},
        {"bold": "yes"},
        {"color": "url(data:abc)"},
        {"fill": "#ff00ff;position:fixed"},
        {"box": [1, 1, 10, -5]},
        {"box": [1, 1, True, 3]},
        {"locked": True},
        {"style": "color:red"},
        {"proof": True},
        {"quality": 1},
        {"svg": "<svg/>"},
        {"url": "https://example.org/"},
    ],
)
def test_reject_bad_nodes_without_echoing_content(patch):
    with pytest.raises(ValueError) as err:
        render_design({"nodes": [{**TITLE, **patch}]})
    assert "默认" not in str(err.value)
