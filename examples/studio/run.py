"""Frozen local experiment. The baseline adapter only reads the resulting JSON."""

import argparse
import json
import time
from pathlib import Path

from miyu import design, edit, read_sources

HERE = Path(__file__).resolve().parent
CASES = {
    "science": (
        "面向大学生的天文课，借观测照片解释如何利用影长推算高度。",
        ["../saturn/11613.jpg", "../saturn/11518.jpg", "../saturn/11665.jpg"],
    ),
    "business": ("财务例会，用销售额的变化解释业务增长来自哪里。", ["sales.csv", "services.csv"]),
    "code": ("给工程团队做代码走查，解释原型里的输入与预览为什么不一致。", ["prototype.jsx"]),
    "week": ("向同事汇报本周交付与教训，提出下一轮要验证的问题。", []),
}
APPLE = "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm"
IMAGES = {
    "11613.jpg": ("photojournal/post-equinox-color", None),
    "11518.jpg": ("photojournal/from-rings-to-planet", {"x": 0.542, "y": 0.697, "zoom": 8}),
    "11665.jpg": ("resource/a-small-find-near-equinox", {"x": 0.494, "y": 0.486, "zoom": 4}),
}


def run(case, model):
    brief, attachments = CASES[case]
    sources = read_sources([HERE / f for f in [case + ".md", *attachments]])
    for s in sources:
        if s.label in IMAGES:
            s.url = "https://science.nasa.gov/" + IMAGES[s.label][0] + "/"
            s.text = "NASA / JPL / Space Science Institute"
        if case == "business":
            s.url = APPLE
        elif case == "science" and not s.image:
            s.url = "https://science.nasa.gov/saturn/facts/"
    d = design(brief, sources, model=model)
    for slide in d.slides:
        if slide.layout == "photo":
            label = next(s.label for s in sources if s.id == slide.visual)
            if label in IMAGES and IMAGES[label][1]:
                d = edit(d, slide.id, detail=IMAGES[label][1])
    return d


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--model", default="qwen2.5:0.5b")
    p.add_argument("--repeat", type=int, default=1)
    args = p.parse_args()
    for n in range(args.repeat):
        root = (
            args.directory if not n else args.directory.parent / (args.directory.name + str(n + 1))
        )
        root.mkdir(parents=True, exist_ok=True)
        for case in CASES:
            dest = root / (case + ".json")
            if dest.exists():
                raise FileExistsError(dest)
            t = time.monotonic()
            d = run(case, args.model)
            elapsed = round(time.monotonic() - t, 3)
            print(case, elapsed, [s.title for s in d.slides], flush=True)
            (root / (case + ".time.json")).write_text(
                json.dumps({"seconds": elapsed, "model": args.model})
            )
            with dest.open("x", encoding="utf8") as f:
                f.write(d.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
