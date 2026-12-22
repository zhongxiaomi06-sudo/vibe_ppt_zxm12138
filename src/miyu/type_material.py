"""Local type casting for measured compositions. Fonts and surfaces are data, not prompts."""

from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import random
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).parent / "vendor/typekit"
HAN = re.compile(r"[\u3400-\u9fff]")
# A display face, reading face, detail face, CJK counterpart, and surface.
# Distinct mechanisms: aspect, stroke modulation, letter skeleton and slant.
PAIRS = {
    "editorial": ("playfair-display", "dm-sans", "space-grotesk", "zcoolxiaowei", "cotton"),
    "soft": ("fraunces", "dm-sans", "ibm-plex-mono", "zcoolxiaowei", "fibre"),
    "narrow": ("barlow-condensed", "lora", "ibm-plex-mono", "zcoolqingkehuangyou", "screen"),
    "poster": ("archivo-black", "dm-sans", "space-grotesk", "zcoolkuaile", "fibre"),
    "signal": ("space-grotesk", "dm-sans", "ibm-plex-mono", "zcoolqingkehuangyou", "flat"),
    "pen": ("fraunces-italic", "dm-sans", "space-grotesk", "zcoolkuaile", "cotton"),
}
INTENT = {
    "sans": ("signal", "editorial", "narrow"),
    "serif": ("editorial", "soft", "pen"),
    "mono": ("signal", "narrow", "editorial"),
    "humanist": ("soft", "pen", "signal"),
    "heavy": ("poster", "narrow", "soft"),
}


def inventory():
    return {
        **json.loads((ROOT / "manifest.json").read_text()),
        **json.loads((ROOT / "cjk/manifest.json").read_text()),
    }


def _file(folder, name, digest):
    if name != Path(name).name:
        raise ValueError("bad font path")
    raw = (folder / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("font or license changed")
    return raw


@lru_cache(maxsize=32)
def font_data(name, han):
    from fontTools import subset
    from fontTools.ttLib import TTFont

    spec = inventory().get(name)
    if spec is None:
        raise ValueError("unknown face")
    cjk = name.startswith("zcool")
    folder = ROOT / "cjk" if cjk else ROOT
    raw = _file(folder, spec["file"], spec["sha256"])
    license_text = _file(folder, spec["license"], spec["license_sha256"]).decode()
    if not cjk:
        return raw, license_text
    face = TTFont(io.BytesIO(raw), recalcTimestamp=False)
    cut = subset.Subsetter()
    cut.populate(text=han)
    cut.subset(face)
    # Modified subsets get distinct internal names as well as CSS aliases.
    alias = "MiyuSubset" + spec["sha256"][:8]
    for record in face["name"].names:
        if record.nameID in (1, 3, 4, 6, 16):
            record.string = alias.encode(record.getEncoding())
    face.flavor = "woff2"
    out = io.BytesIO()
    face.save(out)
    return out.getvalue(), license_text


@lru_cache(maxsize=16)
def coverage(name):
    from fontTools.ttLib import TTFont

    spec = inventory()[name]
    folder = ROOT / "cjk" if name.startswith("zcool") else ROOT
    with TTFont(io.BytesIO(_file(folder, spec["file"], spec["sha256"]))) as face:
        return frozenset(map(chr, face.getBestCmap()))


def _names(p):
    return sorted({p[k] for k in ("latin", "chinese", "body", "detail", "accent_face") if p[k]})


def font_styles(options):
    """Encode only the faces and CJK glyphs needed. No project font paths in the export."""
    selected = {}
    for p in options:
        for name in _names(p):
            selected.setdefault(name, set()).update(p["han"])
    result = []
    manifest = inventory()
    for name, han in sorted(selected.items()):
        b, license_text = font_data(name, "".join(sorted(han)) if name.startswith("zcool") else "")
        entry = manifest[name]
        result.append("/*" + license_text.replace("*/", "* /").replace("<", "&lt;") + "*/")
        result.append(
            "@font-face{font-family:my-"
            + name
            + ";font-weight:"
            + str(entry["weight"])
            + ";font-style:"
            + entry["style"]
            + ";src:url(data:font/woff2;base64,"
            + base64.b64encode(b).decode("ascii")
            + ") format('woff2');}"
        )
    return "".join(result)


def system_brief(text):
    """Respect an explicit existing visual system without guessing a company's style."""
    match = re.compile(
        r"(?:遵循|贴近|严格按照|符合|沿用|延续|保持|参照).{0,32}?"
        r"(?:品牌规范|品牌语言|品牌视觉|品牌风格|设计语言|视觉规范|视觉系统|视觉风格)"
        r"|\b(?:match|follow|respect|adhere to|align with)\b.{0,42}?"
        r"\b(?:brand guidelines|brand style|brand identity|visual identity|design system)\b",
        re.IGNORECASE,
    )
    for clause in re.split(r"[；;，,。！？!?\n]", text):
        if re.search(
            r"(?:不必|无需|不用|无须|不要|不要求|do not|don't|no need to)", clause, re.IGNORECASE
        ):
            continue
        if match.search(clause):
            return True
    return False


def profiles(c, *, cohesive=False):
    """Offer different fits before measuring. Explicit copy always stays intact."""
    picks = list(INTENT[c["face"]])
    words = c["title"].split()
    han = "".join(sorted(set(HAN.findall(c["title"]))))
    if len(words) > 7 or len(c["title"]) > 42:
        picks.insert(0, "narrow")
    if c["focus"] == "type" and len(words) <= 5:
        picks.insert(0, "poster" if c["face"] in ("heavy", "sans") else "soft")
    if han:
        # Cross-script titles need alternatives with genuinely different Han shapes.
        picks = list(dict.fromkeys(picks + ["editorial", "poster", "signal"]))
        picks = list({PAIRS[k][3]: k for k in reversed(picks)}.values())[::-1]
    else:
        picks = list(dict.fromkeys(picks))[:3]
    # Avoid imposing decorative contrast on a client-directed system.
    # Derive width and contrast from the host's own intent, never a brand name.
    if cohesive:
        picks = {
            "serif": ["editorial", "soft"],
            "heavy": ["poster", "narrow"],
            "humanist": ["signal", "narrow"],
            "sans": ["signal", "narrow"],
            "mono": ["signal"],
        }[c["face"]]
    options = []
    faces = inventory()
    for i, name in enumerate(picks):
        display, body, detail, zh, material = PAIRS[name]
        if cohesive:
            if c["face"] == "mono":
                display = "ibm-plex-mono"
            body = detail = "dm-sans"
            material = "flat"
        chinese = zh if han and set(han) & coverage(zh) else ""
        unsupported = "".join(sorted(set(han) - coverage(zh))) if han else ""
        # Emphasize a complete unit, never a fragment or an arbitrary proper name.
        mark = None
        if (
            not cohesive
            and not han
            and name in ("signal", "poster", "soft")
            and len(words) in range(2, 7)
        ):
            token = re.search(r"(?i)\b([a-z]{4,15})[.?!]?$", c["title"])
            if (
                token
                and token[1].islower()
                and token[1]
                not in {"with", "from", "about", "that", "this", "your", "their", "into"}
            ):
                mark = token[1]
        accent_face = "fraunces-italic" if mark else ""
        reason = (
            "Han coverage"
            if han
            else "long copy"
            if len(words) > 7 or len(c["title"]) > 42
            else "display emphasis"
            if c["focus"] == "type"
            else "requested " + c["face"]
        )
        p = {
            "pair": name,
            "display": chinese or display,
            "latin": display,
            "chinese": chinese,
            "han": han,
            "missing": unsupported,
            "body": body,
            "detail": detail,
            "material": material,
            "accent_face": accent_face,
            "emphasis": mark or "",
            "reason": reason,
            "rank": i,
        }
        p["files"] = {k: faces[k]["sha256"] for k in _names(p)}
        if cohesive:
            p["policy"] = "cohesive"
        options.append(p)
    return options


# Revision 4 decouples the display family, reading face and finish. Keep PAIRS
# and profiles() above immutable so historical sessions remain reproducible.
MATERIALS = ("flat", "cotton", "fibre", "screen")
_DISPLAY = {
    "mono": ("ibm-plex-mono",),
    "heavy": ("archivo-black", "barlow-condensed"),
    "serif": ("playfair-display", "fraunces"),
    "sans": ("space-grotesk", "barlow-condensed"),
    "humanist": ("fraunces", "lora"),
}
_HAN = ("zcoolqingkehuangyou", "zcoolxiaowei", "zcoolkuaile")


def intent_profiles(c, *, cohesive, material):
    """Measure at most three title casts by two reading casts. No forced accent span."""
    face = c["face"]
    # Within a fixed visual system prefer the restrained sans substitutes
    # used by the earlier cohesive policy over a decorative display face.
    preferred = _DISPLAY["sans" if cohesive and face == "humanist" else face]
    latin = list(dict.fromkeys((*preferred, "barlow-condensed", "space-grotesk")))[:3]
    han = "".join(sorted(set(HAN.findall(c["title"]))))
    other = {ch for ch in c["title"] if not ch.isspace()} - set(han)
    main = {"serif": _HAN[1], "humanist": _HAN[1], "heavy": _HAN[2]}.get(face, _HAN[0])
    chinese = list(dict.fromkeys((main, *_HAN)))
    if han:
        # For a Han-only headline, do not report an unused Latin switch as
        # a change of design. Keep the requested Latin run on mixed titles.
        latin = [preferred[0]] * 3 if not other else [preferred[0], preferred[0], latin[-1]]
    faces = inventory()
    for rank, display in enumerate(latin):
        zh = chinese[rank] if han and not set(han).isdisjoint(coverage(chinese[rank])) else ""
        missing = set(han) - coverage(zh) if zh else set(han)
        missing.update(other - coverage(display))
        # A long reading passage or a heavy sans display benefits from a
        # contrasting reading face. Fit and measured wrapping still decide.
        prose = len(c["lead"].split()) >= 14
        bodies = ["lora", "dm-sans"] if prose or face == "heavy" else ["dm-sans", "lora"]
        if cohesive or not c["lead"]:
            bodies = ["dm-sans"]
        for i, body in enumerate(bodies):
            if body == display:
                continue
            p = {
                "pair": display,
                "display": zh or display,
                "latin": display,
                "chinese": zh,
                "han": han,
                "missing": "".join(sorted(missing)),
                "body": body,
                "detail": "dm-sans" if cohesive or face != "mono" else "ibm-plex-mono",
                "material": material,
                "accent_face": "",
                "emphasis": "",
                "rank": rank + i * 0.2,
                "reason": "requested " + face,
                "face_match": (not other or display in preferred) and (not han or zh == main),
            }
            if cohesive:
                p["policy"] = "cohesive"
            p["files"] = {k: faces[k]["sha256"] for k in _names(p)}
            yield p


def cast(c, p):
    styles = {}
    manifest = inventory()
    for role in ("title", "lead", "eyebrow", "note"):
        title = role == "title"
        face = p["latin" if title else "body" if role == "lead" else "detail"]
        info = manifest[face]
        design = [f"my-{face}"]
        if title and p["chinese"]:
            design.append("my-" + p["chinese"])
        design.extend(["'PingFang SC'", "'Microsoft YaHei'", "sans-serif"])
        tracking = (
            (
                ".02em"
                if p["han"]
                else "-.015em"
                if face in ("barlow-condensed", "playfair-display")
                else "-.03em"
            )
            if title
            else (".078em" if role == "eyebrow" else ".004em")
        )
        leading = 1.18 if title and p["han"] else 1.09 if title else 1.34
        color = c["styles"][role].split("color:")[-1].rstrip(";")
        styles[role] = (
            "white-space:pre-wrap;text-wrap:balance;word-break:normal;line-break:strict;"
            f"overflow-wrap:normal;font-family:{','.join(design)};font-weight:{info['weight']};"
            f"font-style:{info['style']};letter-spacing:{tracking};line-height:{leading};color:{color};"
            "font-kerning:normal;font-variant-numeric:lining-nums;"
        )
    return dict(c, styles=styles, cast=p, headline=headline(c["title"], p))


def headline(title, p):
    mark = p["emphasis"]
    if not mark:
        return html.escape(title)
    start = title.rindex(mark)
    return (
        html.escape(title[:start])
        + '<span style="font-family:my-fraunces-italic,serif;font-weight:700;font-style:italic;letter-spacing:-.02em;">'
        + html.escape(mark)
        + "</span>"
        + html.escape(title[start + len(mark) :])
    )


@lru_cache(maxsize=18)
def texture(kind, dark):
    """Tileable transparent ink. No source photo, no noise over glyphs."""
    if kind == "flat":
        return ""
    if kind not in {"cotton", "fibre", "screen"}:
        raise ValueError("unknown surface")
    rng = random.Random(kind)
    n = 128
    mask = Image.new("L", (n, n))
    for _ in range(5200 if kind == "cotton" else 2200):
        x, y = rng.randrange(n), rng.randrange(n)
        for i in range(rng.randrange(1, 6) if kind == "fibre" else 1):
            mask.putpixel(((x + i) % n, y), rng.randrange(3, 14))
    if kind == "screen":
        for y in range(0, n, 4):
            for x in range(0, n, 4):
                mask.putpixel((x + (y // 4 % 2) * 2, y), 16)
    img = Image.new("RGBA", (n, n), "white" if dark else "black")
    img.putalpha(mask)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return (
        "background-image:url(data:image/png;base64,"
        + base64.b64encode(out.getvalue()).decode()
        + ");"
    )
