"""Lossless identity semantics, reference swatches and reusable optical constraints."""

from __future__ import annotations

import colorsys
import re
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from statistics import median
from typing import Annotated, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .knowledge import Rule
from .measure import length

# 1200 x 600 optical units. Geometric constraints are independent of the roster.
VERSION = "identity/1"
EAST = "Source Han Sans CN"
LATIN = "Helvetica Neue"
SCALE = 180 / 25.4 * 72 / 1200
Text = Annotated[
    str, StringConstraints(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")
]
Hex = Annotated[str, StringConstraints(pattern=r"^[A-Fa-f0-9]{6}$")]


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Text
    edition: Text
    guests: list[Text] = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def complete(self):
        if any(not s.strip() or s.strip() != s for s in [self.event, self.edition, *self.guests]):
            raise ValueError("空白值或首尾空格需要核对")
        return self


Role = Literal["alias", "bilingual", "single", "handle"]


class Seed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    main_cap: float = Field(ge=32, le=220)
    detail_cap: float = Field(ge=0, le=76)
    tracking: float = Field(ge=0, le=22)


class Style(BaseModel):
    """Portable swatches. No identity, local paths or source images."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["identity/1"] = VERSION
    motif: Literal["playful-night"] = "playful-night"
    pink: Hex = "FA4098"
    blue: Hex = "3983FA"
    mint: Hex = "4DCC92"
    orange: Hex = "F69232"
    aqua: Hex = "46C5B4"
    seeds: dict[Role, Seed] = Field(default_factory=dict)


def sample_style(path: Path | None):
    """Estimate saturated hue families from the supplied local artwork, without OCR."""
    style = Style()
    if path is None:
        return style, {"source": "defaults"}
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("参考图超过 32 MB")
    with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as im:
        if im.width * im.height > 40_000_000:
            raise ValueError("参考图尺寸过大")
        im.thumbnail((400, 500))
        im = im.convert("RGB")
        counts = Counter(
            im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
        )
    families = {"blue": 218, "aqua": 172, "orange": 29, "pink": 330, "mint": 151}
    bins = {key: [] for key in families}
    dark = 0
    for rgb, num in counts.items():
        h, s, v = colorsys.rgb_to_hsv(*(k / 255 for k in rgb))
        dark += num * (v < 0.16)
        if s < 0.49 or v < 0.66:
            continue
        distance, key = min((abs(h * 360 - hue), key) for key, hue in families.items())
        if distance < 16:
            bins[key].append((num, rgb))
    updated = {}
    matches = {}
    for key, bucket in bins.items():
        total = sum(count for count, _ in bucket)
        if total < max(20, counts.total() * 0.0006):
            continue
        matches[key] = total
        rgb = [round(sum(count * color[i] for count, color in bucket) / total) for i in range(3)]
        updated[key] = "".join(f"{c:02X}" for c in rgb)
    return style.model_copy(update=updated), {
        "source": "reference",
        "sha256": sha256(path.read_bytes()).hexdigest(),
        "matches": matches,
        "dark_fraction": round(dark / counts.total(), 3),
        "fallback": sorted(set(families) - set(matches)),
    }


@dataclass(frozen=True)
class Identity:
    raw: str
    primary: str
    join: str = ""
    secondary: str = ""
    role: str = "single"


def parse(raw: str) -> Identity:
    # Split only unambiguous suffixes. Never infer a job, employer or person ID.
    m = re.fullmatch(r"(.+?)( *)(（[^（）]+）|\([^()]+\))", raw)
    if m:
        return Identity(raw, *m.groups(), role="alias")
    m = re.fullmatch(r"([\u3400-\u9fff·]+)( +)([A-Za-z][A-Za-z .'-]*)", raw)
    if m:
        return Identity(raw, *m.groups(), role="bilingual")
    return Identity(raw, raw, role="handle" if length(raw, EAST, True, LATIN) > 5 else "single")


GUIDES = (
    Rule(
        "primary", "identity", "all", "优先保证远距可辨的主名", "不能以超界、截字、遗漏换取放大", 32
    ),
    Rule(
        "byline",
        "identity",
        "alias bilingual",
        "次名独立成行，保持括号和单词",
        "保留完整原始拼法，避免等大并排",
        20,
    ),
    Rule(
        "continuous", "identity", "handle", "保持长网名的完整阅读顺序", "不按字数硬切或擅自缩写", 10
    ),
    Rule(
        "breathing",
        "identity",
        "all",
        "短姓名用字距和留白控制重心",
        "不拉伸字形，给装饰让出安全区域",
        15,
    ),
    Rule(
        "ink",
        "identity",
        "all",
        "按渲染的墨迹中心和实测对比度修正",
        "同时检查背景、主字边界和版面占比",
        18,
    ),
)


@dataclass(frozen=True)
class Layout:
    identity: Identity
    route: str
    main: str
    sub: str
    size: float
    tracking: float
    second_size: float
    center: float
    second_center: float
    accent: float
    shift: float = 0
    second_shift: float = 0

    @property
    def span(self):
        return width(self.main, self.size, self.tracking)


def width(s, size, track=0):
    return length(s, EAST, True, LATIN) * size + max(0, len(s) - 1) * track


def fitted(text, cap, area, track=0):
    avail = area - max(0, len(text) - 1) * track
    result = min(cap, avail / max(0.01, length(text, EAST, True, LATIN)))
    if result < 32:
        raise ValueError("文字过长，无法在单面安全排出，请核对输入")
    return round(result, 2)


def propose(raw: str, style: Style | None = None) -> list[Layout]:
    """Raw order is the control. Both tracks share medium, palette and artwork."""
    who = parse(raw)
    if who.primary + who.join + who.secondary != raw:
        raise ValueError("姓名拆分无法无损还原")
    ordinary = Layout(who, "single-line", raw, "", fitted(raw, 169, 907), 0, 0, 297, 0, 425)
    plans = [ordinary]
    short = len(who.primary) <= 4 and not who.primary.isascii()
    for large in (True, False):
        base = (204 if large else 178) if not who.secondary else (174 if large else 153)
        area = 952 if large else 866
        track = (19 if large else 12) if short else (4 if not who.primary.isascii() else 0)
        size = fitted(who.primary, base, area, track)
        byline = fitted(who.secondary, 68 if large else 61, 765) if who.secondary else 0
        if who.secondary:
            route = "stack"
            center, second, accent = 253, 404, 477
        else:
            route = "wide" if who.role == "handle" else "display"
            center, second, accent = 305, 0, round(325 + size * 0.64)
        plans.append(
            Layout(
                who,
                route + ("-bold" if large else "-airy"),
                who.primary,
                who.secondary,
                size,
                track,
                byline,
                center,
                second,
                accent,
            )
        )
    # A previous run contributes a candidate only. Refit the new text and re-render it.
    if style and (seed := style.seeds.get(who.role)):
        byline = fitted(who.secondary, max(40, seed.detail_cap), 765) if who.secondary else 0
        track = seed.tracking if (short or seed.tracking <= 5) else track
        chosen = fitted(who.primary, seed.main_cap, 920, track)
        plans.append(
            replace(
                plans[1],
                route="prior-" + who.role,
                size=chosen,
                tracking=track,
                second_size=byline,
                accent=477 if byline else round(325 + chosen * 0.64),
            )
        )
    return plans


def snapshot(style: Style, layouts: list[Layout]) -> Style:
    """Export project-local medians only. No names, image paths or per-person corrections."""
    seeds = dict(style.seeds)
    for role in sorted({item.identity.role for item in layouts}):
        group = [item for item in layouts if item.identity.role == role]
        seeds[role] = Seed(
            main_cap=median(p.size for p in group),
            detail_cap=median(p.second_size for p in group),
            tracking=median(p.tracking for p in group),
        )
    return style.model_copy(update={"seeds": seeds})
