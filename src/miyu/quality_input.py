"""Decode a single static design. No provider client, tool dispatcher or markup execution."""

from __future__ import annotations

import json
import re
from html import escape
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .quality_types import ROLES

_COLOR = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
_KEY = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
_EDGE = Annotated[int, Field(ge=128, le=4096)]
_LIMIT = 512 * 1024
_HOST_ONLY = {"locked", "score", "weights", "proof", "trusted", "evidence", "quality"}
_ERROR = "需要唯一完整的平面设计 JSON，请检查协议、节点和字段"


class _Object(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class _Node(_Object):
    id: _KEY
    role: str
    text: str = Field(min_length=1, max_length=4096)
    group: _KEY | None = None
    box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    align: Literal["left", "center", "right"] = "left"
    font: float = Field(default=24.0, ge=6, le=1024)
    bold: bool = False
    color: _COLOR | None = None
    fill: _COLOR | None = None

    @field_validator("role")
    @classmethod
    def role_name(cls, value):
        if value not in ROLES or value == "background":
            raise ValueError
        return value

    @field_validator("text")
    @classmethod
    def plain_text(cls, value):
        if not value.strip() or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", value):
            raise ValueError
        return value

    @field_validator("box")
    @classmethod
    def geometry(cls, value):
        if value is not None and (min(value[2:]) < 1 or max(map(abs, value)) > 16384):
            raise ValueError
        return value


class _Design(_Object):
    width: _EDGE = 1280
    height: _EDGE = 720
    background: _COLOR = "#FFFFFF"
    nodes: list[_Node] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def bounds(self):
        if self.width * self.height > 8_500_000:
            raise ValueError
        if len({n.id for n in self.nodes}) != len(self.nodes):
            raise ValueError
        if not 1 <= sum(n.role != "decor" for n in self.nodes) <= 32:
            raise ValueError
        return self


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs) or _HOST_ONLY.intersection(result):
        raise ValueError
    return result


def _invalid(_):
    raise ValueError


def _parse(value):
    if isinstance(value, str):
        # A single whole Markdown fence is unambiguous. Never scrape embedded fragments.
        raw = value.strip()
        fence = re.fullmatch(
            r"\x60{3}(?:json)?[ \t]*\r?\n(.*)\r?\n\x60{3}", raw, re.IGNORECASE | re.DOTALL
        )
        value = json.loads(
            fence[1] if fence else raw, object_pairs_hook=_unique, parse_constant=_invalid
        )
    return value


def _tool(name, arguments):
    obj = _parse(arguments)
    if name == "design_build":
        if set(obj) != {"target", "content"} or obj["target"] != "surface":
            raise ValueError
        return _parse(obj["content"])
    if name not in ("submit_design", "design", "render_design"):
        raise ValueError
    return obj


def _message(data):
    if data.get("role", "assistant") != "assistant" or data.get("refusal"):
        raise ValueError
    calls = []
    texts = []
    if data.get("function_call"):
        calls.append(data["function_call"])
    for call in data.get("tool_calls") or []:
        if call.get("type", "function") != "function":
            raise ValueError
        calls.append(call["function"])
    content = data.get("content")
    if isinstance(content, str):
        texts.append(content)
    elif content is not None:
        for part in content:
            kind = part["type"]
            if kind in ("text", "output_text"):
                texts.append(part["text"])
            elif kind == "tool_use":
                calls.append({"name": part["name"], "arguments": part["input"]})
            elif kind not in ("thinking", "redacted_thinking"):
                raise ValueError
    text = "".join(texts)
    if not calls:
        return _parse(text)
    if text.strip() or len(calls) != 1:
        raise ValueError
    return _tool(calls[0]["name"], calls[0]["arguments"])


def _choice(data):
    (choice,) = data["choices"]
    if choice.get("index", 0) != 0 or choice.get("finish_reason") not in (
        None,
        "stop",
        "tool_calls",
        "function_call",
    ):
        raise ValueError
    return choice


def _stream(chunks):
    """One fully decoded sequence of OpenAI-compatible chat deltas."""
    text, names, arguments = [], [], []
    ended = False
    ids = set()
    call_ids = set()
    for frame in chunks:
        if ended and frame.get("choices") == [] and "usage" in frame:
            continue
        if ended or frame.get("error"):
            raise ValueError
        if "id" in frame:
            ids.add(frame["id"])
        choice = _choice(frame)
        delta = choice["delta"]
        if (
            delta.get("role", "assistant") != "assistant"
            or delta.get("refusal")
            or delta.get("function_call")
        ):
            raise ValueError
        if delta.get("content") is not None:
            text.append(delta["content"])
        if delta.get("tool_calls"):
            (call,) = delta["tool_calls"]
            if call.get("index", 0) != 0 or call.get("type", "function") != "function":
                raise ValueError
            if call.get("id"):
                call_ids.add(call["id"])
            fn = call["function"]
            names.append(fn.get("name") or "")
            arguments.append(fn.get("arguments") or "")
        ended = bool(choice.get("finish_reason"))
    if not ended or len(ids) > 1 or len(call_ids) > 1:
        raise ValueError
    msg = {"content": "".join(text)}
    if names:
        msg["function_call"] = {"name": "".join(names), "arguments": "".join(arguments)}
    return _message(msg)


def _unwrap(value):
    if isinstance(value, list):
        return _stream(value)
    if "nodes" in value:
        return value
    if (
        value.get("error")
        or value.get("status", "completed") != "completed"
        or value.get("stop_reason") not in (None, "end_turn", "tool_use", "stop_sequence")
    ):
        raise ValueError
    # Do not choose between parallel completions or mixed protocols.
    kinds = set(value) & {"choices", "output", "output_text"}
    if set(value) & {"content", "tool_calls", "function_call"}:
        kinds.add("message")
    (kind,) = kinds
    if kind == "choices":
        choice = _choice(value)
        if choice.get("finish_reason", "stop") is None:
            raise ValueError
        return _message(choice["message"])
    if kind == "output_text":
        return _parse(value["output_text"])
    if kind == "output":
        (item,) = [p for p in value["output"] if p["type"] != "reasoning"]
        if item.get("status", "completed") != "completed":
            raise ValueError
        if item["type"] == "function_call":
            return _tool(item["name"], item["arguments"])
        if item["type"] != "message":
            raise ValueError
        return _message(item)
    return _message(value)


def normalize_design(value: dict | str | list) -> dict:
    """One design in, one validated plain dict out. Never echo model data on failure."""
    try:
        raw = (
            value
            if isinstance(value, str)
            else json.dumps(value, allow_nan=False, ensure_ascii=False)
        )
        if len(raw.encode()) > _LIMIT:
            raise ValueError
        result = _Design.model_validate(_unwrap(_parse(raw)))
        return result.model_dump(exclude_none=True)
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError, OverflowError):
        raise ValueError(_ERROR) from None


def render_design(value: dict | str | list) -> str:
    """Create only the measurement surface. Automatic coordinates require the layout engine."""
    design = normalize_design(value)
    elements = []
    for node in design["nodes"]:
        attrs = [f'id="{node["id"]}"', f'data-role="{node["role"]}"']
        styles = [
            "position:absolute",
            "white-space:pre-wrap",
            "overflow-wrap:anywhere",
            f"text-align:{node['align']}",
            f"font-size:{node['font']:g}px",
            "font-weight:700" if node["bold"] else "font-weight:400",
        ]
        if "group" in node:
            attrs.append(f'data-group="{node["group"]}"')
        if "box" in node:
            styles.extend(
                f"{key}:{v:g}px"
                for key, v in zip(("left", "top", "width", "height"), node["box"], strict=True)
            )
        else:
            attrs.append('data-auto="1"')
            styles.extend(["top:0", "left:0", "width:max-content", "max-width:100%"])
        for key, prop in [("fill", "background-color"), ("color", "color")]:
            if key in node:
                styles.append(f"{prop}:{node[key]}")
        elements.append(
            f'<div {" ".join(attrs)} style="{";".join(styles)}">{escape(node["text"])}</div>'
        )
    return (
        '<!doctype html><html><meta charset="utf-8"><body style="margin:0">'
        f'<main style="position:relative;width:{design["width"]}px;height:{design["height"]}px;'
        f'background:{design["background"]};font-family:sans-serif;line-height:1.25">'
        + "".join(elements)
        + "</main></body></html>"
    )
