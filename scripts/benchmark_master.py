"""Two local, separate PPT Master baselines. See docs/master.md for their scope."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
import subprocess
import time
from pathlib import Path

from defusedxml.ElementTree import fromstring
from lxml import etree as xml
from PIL import Image
from pptx import Presentation

from miyu import Deck, preview
from miyu.agent import _local_model, _request
from miyu.critique import _leaves, critique
from miyu.typography import fit

LAB = Path(__file__).resolve().parents[1] / "out/v2lab"
PM = LAB / "ppt-master/skills/ppt-master"
PYTHON = LAB / "master-env/bin/python"
REV = "76eee170649692a55dba5eea6c172a8cedca9483"
STYLES = {
    "science": "editorial",
    "business": "data-journalism",
    "code": "blueprint",
    "week": "swiss-minimal",
}
SVG = "{http://www.w3.org/2000/svg}"
FONT = "Arial, PingFang SC"


def run(tool, *args, data=None, check=True):
    result = subprocess.run(
        [str(PYTHON), str(PM / "scripts" / (tool + ".py")), *args],
        input=data,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    if check and result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def init(work, label):
    run("project_manager", "init", label, "--dir", work, "--quick-generate")
    (project,) = work.glob(label + "_*")
    return project


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def checker(project):
    receipt = run(
        "svg_quality_checker",
        project,
        "--quick-generate",
        "--canonical-authoring",
        "--stage",
        "final",
        "--receipt",
        "json",
        check=False,
    )
    return json.loads(receipt)


def screen_svg(raw):
    """Only permit passive, self-contained vector/text elements from the model."""
    raw = re.sub(r"\A\s*\x60\x60\x60(?:svg|xml)?\s*|\s*\x60\x60\x60\s*\Z", "", raw)
    if len(raw) > 32_000:
        raise ValueError("SVG too long")
    root = fromstring(raw, forbid_dtd=True)
    if root.tag != SVG + "svg" or root.get("viewBox") != "0 0 1280 720":
        raise ValueError('需要 SVG 命名空间和 viewBox="0 0 1280 720"')
    tags = {
        "svg",
        "rect",
        "line",
        "circle",
        "ellipse",
        "path",
        "polygon",
        "polyline",
        "text",
        "tspan",
        "g",
    }
    attrs = {
        "width",
        "height",
        "viewBox",
        "lang",
        "font-family",
        "font-size",
        "font-weight",
        "text-anchor",
        "id",
        "x",
        "y",
        "x1",
        "x2",
        "y1",
        "y2",
        "dx",
        "dy",
        "rx",
        "ry",
        "cx",
        "cy",
        "r",
        "d",
        "points",
        "data-pptx-bounds",
        "data-pptx-page-role",
        "fill",
        "fill-opacity",
        "opacity",
        "stroke",
        "stroke-width",
    }
    for n, el in enumerate(root.iter()):
        tag = el.tag.removeprefix(SVG)
        if n > 140 or el.tag != SVG + tag or tag not in tags or (n and tag == "svg"):
            raise ValueError("只接受 SVG 基本图形和文字")
        if set(el.attrib) - attrs:
            raise ValueError("不接受外部引用或其他未许可属性")
        for key, val in el.attrib.items():
            if key in ("fill", "stroke") and not re.fullmatch(r"#[0-9a-fA-F]{6}|none", val):
                raise ValueError("颜色限六位 HEX 或 none")
            if re.search(r"url|[\\@:;/\(\)]", val, re.IGNORECASE):
                raise ValueError("不接受 URL 或函数")
    # Serialize the parsed tree only, dropping any processing instructions.
    from xml.etree import ElementTree

    ElementTree.register_namespace("", SVG[1:-1])
    return ElementTree.tostring(root, encoding="utf-8"), "".join(root.itertext())


def direct(name, deck, work, model):
    """A text-only cover probe. Prompt excerpts are not the full agent runtime."""
    model = _local_model(model)
    page = deck.slides[0]
    refs = PM / "references"
    core = (refs / "shared-standards-core.md").read_text().split("### 1.0")[1].split("### 1.1")[0]
    style = (refs / f"visual-styles/{STYLES[name]}.md").read_text()
    system = (
        "按 PPT Master 视觉规范制作一页纯文字矢量封面，输出完整 SVG XML，不输出解释或代码块。"
        "只画背景、基本图形和文字。禁止外部资源、脚本和图片。\n" + core + "\n" + style
    )
    brief = {"标题": page.title, "副标题": columns(page, deck, 1, None)["SUBTITLE"]}
    prompt = (
        "只可用 svg、text、rect、line、circle、ellipse。文字必须原样保留，不能增加内容。"
        "用下列根元素开头并正确闭合。"
        '<svg xmlns="http://www.w3.org/2000/svg" lang="zh-CN" width="1280" '
        'height="720" viewBox="0 0 1280 720" data-pptx-page-role="cover" font-family="Arial, PingFang SC">\n'
        + json.dumps(brief, ensure_ascii=False)
    )
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    options = {"num_ctx": 6144, "temperature": 0, "seed": 42, "num_predict": 720}
    dump(work / "prompt.json", {"messages": messages, "options": options})
    results = []

    def compact(s):
        return "".join(s.split())

    for n in range(1, 3):
        started = time.monotonic()
        response = _request(
            "chat", {"model": model, "messages": messages, "options": options, "stream": False}, 180
        )
        output = response["message"]["content"]
        row = {
            "seconds": round(time.monotonic() - started, 2),
            "tokens": response.get("eval_count"),
            "reason": response.get("done_reason"),
            "exported": False,
        }
        results.append(row)
        dump(work / f"reply-{n}.json", response)
        try:
            svg, text = screen_svg(output)
        except (ValueError, SyntaxError) as exc:
            row["problem"] = str(exc)
        else:
            project = init(work, "probe" + str(n))
            (project / "svg_output/01_cover.svg").write_bytes(svg)
            test = row["checker"] = checker(project)
            if not test["ok"]:
                row["problem"] = str(test["blocking"])[:600]
            elif compact(text) != compact("".join(brief.values())):
                row["problem"] = "文字与原稿内容或顺序不一致，禁止自行加字"
            else:
                path = work / f"probe-{n}.pptx"
                run(
                    "svg_to_pptx",
                    project,
                    "--quick-generate",
                    "--no-notes",
                    "--no-animations",
                    "-o",
                    path,
                )
                pdf = preview(path)
                row["exported"] = True
                review = critique(pdf, path)
                dump(work / f"probe-{n}.review.json", review)
                row["render_ok"] = review["ok"]
                if review["ok"]:
                    break
                row["problem"] = (
                    "，".join(review["errors"]) + "。请先画完背景，再绘制不被覆盖的文字。"
                )
        messages.extend(
            [
                {"role": "assistant", "content": output},
                {"role": "user", "content": "请改正以下问题并重新输出完整 SVG。" + row["problem"]},
            ]
        )
    return {"model": model, "style": STYLES[name], "attempts": results}


def choose(slide, case, index):
    """Layout numbers refer to the checked-out distribution's prototype filenames."""
    kind = slide.layout
    if kind == "cover":
        if slide.visual:
            return "editorial_bleed/01"
        return {"code": "presentation_core/01", "week": "presentation_core/10"}.get(
            case, "report_core/01"
        )
    if kind == "chart":
        return "report_core/08"
    if kind == "photo":
        return "editorial_bleed/04" if index % 2 == 0 else "editorial_bleed/03"
    if slide.items:
        if len(slide.items) == 2:
            return "presentation_core/05"
        return "presentation_core/12" if len(slide.items) == 3 else "presentation_core/14"
    if case == "science":
        return "editorial_bleed/09"
    if kind == "closing":
        return "presentation_core/03" if case == "code" else "report_core/13"
    if case == "week":
        return "report_core/02"
    return "presentation_core/10"


def columns(slide, deck, i, source):
    """Map visible copy to the template's named carriers, without generating new claims."""
    title = slide.title.replace("\n", "")
    body = slide.body or slide.kicker
    if slide.layout == "cover" and not body and len(deck.slides) > 1:
        body = deck.slides[1].title
    if deck.direction and slide.layout == "focus":
        snippet = next((s.snippet for s in deck.direction.decisions if s.page == slide.id), "")
        if snippet:
            body = f"{snippet}\n{body}"
    title_keys = "TITLE PAGE_TITLE CHAPTER_TITLE KEY_MESSAGE CLOSING_MESSAGE"
    body_keys = "SUBTITLE CHAPTER_DESC CONTACT_LINE CONTENT_AREA SUPPORT_TEXT"
    values = {key: title for key in title_keys.split()}
    values.update({key: body for key in body_keys.split()})
    values.update(
        CHAPTER_NUM=f"{i:02d}",
        PAGE_NUM=str(i),
        FOOTER_NOTE=deck.title,
        DATE=slide.kicker if slide.body else "",
    )
    if slide.layout == "chart":
        values.update(KEY_MESSAGE=body, SOURCE=source.chart.name)
    if slide.items:
        if len(slide.items) == 2:
            for side, item in zip(["LEFT", "RIGHT"], slide.items):
                values[side + "_TITLE"] = item.label
                values[side + "_CONTENT"] = item.text
        for n, item in enumerate(slide.items, 1):
            values["STEP_" + str(n)] = values["CARD_" + str(n)] = "\n".join(
                filter(None, [item.label, item.text])
            )
        values.update(KEY_MESSAGE=body)
    return values


def wrap(slot, node, value):
    """Fit text to the original prototype's bounding box. No hand-positioned slides."""
    _, top, w, h = map(float, slot.get("data-pptx-bounds").split())
    size = int(node.get("font-size"))
    node.attrib.pop("font-family", None)
    size, lines = fit(value, w, h, size, min(14, size), leading=1.31, name=node.get("id"))
    node.set("font-size", str(size))
    node.text = None
    if len(lines) == 1:
        node.text = lines[0]
    else:
        y = min(float(node.get("y")), top + h - (len(lines) - 1) * size * 1.31 - size * 0.35)
        node.set("y", f"{y:.1f}")
        node.text = lines[0]
        for line in lines[1:]:
            child = xml.SubElement(node, SVG + "tspan", x=node.get("x"), dy=f"{size * 1.31:.1f}")
            child.text = line


def fill(page, name, i, deck):
    layout = choose(page, name, i)
    family, number = layout.split("/")
    (prototype,) = (PM / "templates/layouts" / family / "templates").glob(number + "_*.svg")
    root = xml.parse(str(prototype)).getroot()
    root.set("lang", "zh-CN")
    root.set("font-family", FONT)
    root.set(
        "data-pptx-page-role", {"cover": "cover", "closing": "ending"}.get(page.layout, "content")
    )
    source = next((s for s in deck.sources if s.id == page.visual), None)
    values = columns(page, deck, i, source)
    if name == "code":
        # PPT Master technical-deepdive color scheme.
        colors = {
            "#FFFFFF": "#0F1C2B",
            "#F4F6F8": "#16283C",
            "#1E293B": "#E6EDF5",
            "#334155": "#4FC9E8",
            "#64748B": "#E6EDF5",
            "#CBD5E1": "#4FC9E8",
            "#D6DCE3": "#4A7BA7",
            "#94A3B8": "#4A7BA7",
        }
        for obj in root.iter():
            for attr in ("fill", "stroke"):
                if obj.get(attr) in colors:
                    obj.set(attr, colors[obj.get(attr)])
    for slot in root.findall(SVG + "g"):
        if slot.get("data-pptx-placeholder") == "chart":
            frame = dict(
                zip(("x", "y", "width", "height"), map(float, slot.get("data-pptx-bounds").split()))
            )
            data = {
                "type": "column_chart",
                "key": "series",
                "frame": frame,
                "labels": "all",
                "series": [{"name": source.chart.name, "values": source.chart.values}],
                "categories": source.chart.labels,
                "theme": {"font_family": FONT, "palette": ["#2B6CB0"]},
            }
            group = xml.fromstring(
                run("data_visual_svg", "render", "--input", "-", data=json.dumps(data)).encode()
            )
            group.set("data-pptx-carrier", "true")
            slot.replace(slot[0], group)
        elif slot.get("data-pptx-placeholder") == "picture":
            image = slot.find(SVG + "image")
            raw = base64.b64decode(source.image, validate=True)
            with Image.open(io.BytesIO(raw)) as picture:
                if (
                    picture.format not in ("JPEG", "PNG")
                    or picture.width * picture.height > 30_000_000
                ):
                    raise ValueError("Unsupported image")
                picture.verify()
            image.set("href", f"data:image/{picture.format.lower()};base64,{source.image}")
            image.set("preserveAspectRatio", "xMidYMid slice")
        else:
            for node in slot.findall(SVG + "text"):
                match = re.fullmatch(r"\{\{(\w+)\}\}", node.text or "")
                if match:
                    value = values[match.group(1)]
                    if value:
                        wrap(slot, node, value)
                    else:
                        root.remove(slot)
    if 1 < len(page.items) <= 3 and page.body:
        size, _ = fit(page.body.replace("\n", ""), 1152, 31, 19, 14, leading=1.31, name="caption")
        group = xml.SubElement(root, SVG + "g", id="caption")
        group.set("data-pptx-bounds", "64 111 1152 36")
        caption = xml.SubElement(
            group, SVG + "text", x="64", y="135", fill="#E6EDF5" if name == "code" else "#334155"
        )
        caption.set("font-size", str(size))
        caption.text = page.body.replace("\n", "")
    # Treat layouts as visual references in Quick flat mode. Remove *only* template
    # bindings, preserving chart semantics, geometry and glyphs. On macOS, Impress
    # imposes extra bullets and can break lines when importing master placeholders.
    for node in root.iter():
        for attr in list(node.attrib):
            if attr.startswith(("data-pptx-layout", "data-pptx-master")) or attr in {
                "data-pptx-layer",
                "data-pptx-editable",
                "data-pptx-placeholder",
                "data-pptx-idx",
                "data-pptx-carrier",
            }:
                node.attrib.pop(attr)
    # Repair contrast advisories on neutral placeholder text from the prototypes.
    for node in root.findall(SVG + "g/" + SVG + "text"):
        dark = root.find(SVG + "rect").get("fill") in {"#0F172A", "#1E293B", "#0F1C2B"}
        if name == "code" and node.get("fill") == "#4A7BA7":
            node.set("fill", "#E6EDF5")
        elif node.get("fill") in {"#64748B", "#94A3B8"}:
            node.set("fill", "#CBD5E1" if dark else "#475569")
    for node in root:
        if node.tag in (SVG + "rect", SVG + "line", SVG + "circle"):
            kind = "background" if node.get("id") == "master-background" else "decoration"
            node.set("data-pptx-role", kind)
    return f"{family}/{prototype.name}", xml.tostring(root, encoding="UTF-8", xml_declaration=True)


def validate_file(path, deck):
    """Re-open the exported native package and compare editable objects with the input."""
    slides = Presentation(path).slides
    charts = {s.id: s.chart for s in deck.sources if s.chart}
    for page, slide in zip(deck.slides, slides, strict=True):
        shapes = list(_leaves(slide.shapes))
        copy = "".join("".join(s.text.split()) for s in shapes if s.has_text_frame)
        evidence = [
            page.title,
            page.body,
            *(x for item in page.items for x in (item.label, item.text)),
        ]
        if any("".join(item.split()) not in copy for item in evidence):
            raise ValueError("Missing editable copy on " + page.id)
        if not slide.has_notes_slide or not slide.notes_slide.notes_text_frame.text.strip():
            raise ValueError("Missing presenter notes on " + page.id)
        if page.layout == "chart":
            source = charts[page.visual]
            (chart,) = [s.chart for s in shapes if s.has_chart]
            labels = [c.label for c in chart.plots[0].categories]
            if labels != source.labels or list(chart.series[0].values) != source.values:
                raise ValueError("Native data mismatch on " + page.id)


def templates(name, deck, work, out):
    started = time.monotonic()
    project = init(work, "templates")
    (project / "notes").mkdir(exist_ok=True)
    layouts = []
    charts = any(s.layout == "chart" for s in deck.slides)
    notes = []
    for i, page in enumerate(deck.slides, 1):
        layout, svg = fill(page, name, i, deck)
        stem = f"{i:02d}_page"
        layouts.append(layout)
        (project / "svg_output" / (stem + ".svg")).write_bytes(svg)
        speech = page.notes or page.body or page.title
        notes.append(f"# {stem}\n\n{speech}")
    if charts:
        check = run("data_visual_svg", "verify", project, "--json")
        (work / "chart.json").write_text(check)
    result = checker(project)
    if not result["ok"]:
        raise ValueError(result["blocking"])
    (project / "notes" / "total.md").write_text("\n\n---\n\n".join(notes) + "\n")
    run("total_md_split", project)
    path = (out / f"{name}.pptx").absolute()
    log = run(
        "svg_to_pptx",
        project,
        "--quick-generate",
        "--no-animations",
        "-o",
        path,
        *(["--native-charts-and-tables"] if charts else []),
    )
    (work / "export.log").write_text(log)
    elapsed = time.monotonic() - started
    validate_file(path, deck)
    report = critique(preview(path), path)
    dump(work / "critique.json", report)
    if not report["ok"]:
        raise ValueError(report["errors"])
    return {"layouts": layouts, "seconds": round(elapsed, 2), "checker": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=STYLES)
    parser.add_argument("--input", type=Path, help="JSON path of validated Deck")
    parser.add_argument("--output", type=Path, default=LAB / "master")
    parser.add_argument("--mode", choices=["template", "direct"], default="template")
    parser.add_argument("--model", default="qwen2.5:0.5b")
    args = parser.parse_args()
    if subprocess.check_output(["git", "-C", PM, "rev-parse", "HEAD"], text=True).strip() != REV:
        raise ValueError("Use the pinned PPT Master checkout")
    run("attribution_guard")
    raw = (args.input or LAB / "content" / (args.case + ".json")).read_bytes()
    deck = Deck.model_validate_json(raw)
    work = args.output / (args.case + "-" + args.mode)
    work.mkdir(parents=True, exist_ok=False)
    if args.mode == "template":
        result = templates(args.case, deck, work, args.output)
    else:
        result = direct(args.case, deck, work, args.model)
    result.update(mode=args.mode, revision=REV, source_sha256=hashlib.sha256(raw).hexdigest())
    dump(work / "result.json", result)
    print(work / "result.json")


if __name__ == "__main__":
    main()
