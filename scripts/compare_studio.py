"""Prepare an annotated side-by-side proof from the two sets of actual Impress PDFs."""

import argparse
import json
import shutil
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

from miyu.critique import critique
from miyu.measure import face
from miyu.render import default_font

TOPICS = {"science": "天文观测", "business": "财报解读", "code": "源码走查", "week": "项目周报"}


def text(image, pos, value, size, bold=False, color="#171b21"):
    font = face(default_font(), bold)
    if not font:
        raise ValueError("对照手册需要 fc-match 和系统中文字体")
    ImageDraw.Draw(image).text(
        pos,
        value,
        font=ImageFont.truetype(font.path, size, index=font.index),
        fill=color,
        anchor="lt",
    )


def picture(doc, index, width):
    with (
        closing(doc[index]) as page,
        closing(page.render(scale=width / page.get_width())) as bitmap,
    ):
        return (
            bitmap.to_pil()
            .convert("RGB")
            .resize((width, round(width * 9 / 16)), Image.Resampling.LANCZOS)
        )


def edit_proof(folder):
    if not (folder / "locked" / "edit3.pdf").exists():
        return
    contact = Image.new("RGB", (1632, 1056), "#ECECE9")
    for i, (name, label) in enumerate(
        [
            ("week", "原稿  /  第三页"),
            ("locked/edit1", "第一轮  /  标题点出核对局限"),
            ("locked/edit2", "第二轮  /  正文换成修复结果"),
            ("locked/edit3", "第三轮  /  标题转向下次检查"),
        ]
    ):
        x, y = 22 + (i % 2) * 806, 18 + (i // 2) * 523
        text(contact, (x, y), label, 23, True)
        with pdfium.PdfDocument(folder / (name + ".pdf")) as doc:
            contact.paste(picture(doc, 2, 782), (x, y + 45))
    contact.save(folder / "edits.png")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("delivery", type=Path)
    p.add_argument("--master", type=Path, default=Path("out/v2lab/master"))
    args = p.parse_args()
    folder = args.delivery
    edit_proof(folder)
    dest = folder / "master"
    dest.mkdir(exist_ok=True)
    report = {}
    proofs = []
    contact = Image.new("RGB", (1472, 1802), "#ecece9")
    for x, label in ((24, "秘语  /  设计引擎 v2"), (748, "PPT Master  /  官方模板与导出器")):
        text(contact, (x, 25), label, 25, True)
    for j, (name, topic) in enumerate(TOPICS.items()):
        for ext in (".pptx", ".pdf"):
            shutil.copyfile(args.master / (name + ext), dest / (name + ext))
        report[name] = critique(dest / (name + ".pdf"), dest / (name + ".pptx"))
        with (
            pdfium.PdfDocument(folder / (name + ".pdf")) as a,
            pdfium.PdfDocument(dest / (name + ".pdf")) as b,
        ):
            if len(a) != len(b):
                raise RuntimeError("页数不一致")
            for i in range(len(a)):
                image = Image.new("RGB", (2352, 864), "#ecece9")
                text(image, (41, 29), f"{topic}     /     {i + 1:02d} — {len(a):02d}", 28, True)
                text(image, (1771, 35), "Qwen2.5 0.5B     ·     同稿排版对照", 25, False, "#535863")
                for k, (doc, label) in enumerate(
                    [(a, "秘语  /  设计引擎 v2"), (b, "PPT Master  /  官方模板与导出器")]
                ):
                    x = 40 + 1152 * k
                    text(image, (x, 101), label, 29, True)
                    frame = picture(doc, i, 1120)
                    image.paste(frame, (x, 153))
                    if i == 0:
                        contact.paste(
                            frame.resize((700, 394), Image.Resampling.LANCZOS),
                            (24 + 724 * k, 76 + 431 * j),
                        )
                text(
                    image,
                    (41, 809),
                    "两侧均为实际 PPTX 的 Impress 渲染。共用原文和小模型选句，右侧通过脚本适配官方模板，未运行完整宿主 Agent。",
                    23,
                    False,
                    "#41464b",
                )
                proofs.append(image)
    contact.save(folder / "covers.png")
    proofs[0].save(
        folder / "compare.pdf",
        "PDF",
        resolution=128,
        quality=93,
        save_all=True,
        append_images=proofs[1:],
    )
    if len(PdfReader(folder / "compare.pdf").pages) != len(proofs):
        raise RuntimeError("对照页数不一致")
    (dest / "checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print({k: (v["errors"], v["warnings"]) for k, v in report.items()})


if __name__ == "__main__":
    main()
