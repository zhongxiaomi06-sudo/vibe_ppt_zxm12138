"""A real local inference, followed by an isolated, persisted AI edit."""

from pathlib import Path
from time import monotonic

from miyu import Project, export_pptx, generate, preflight, read_sources, revise

HERE = Path(__file__).resolve().parent
MODEL = "qwen2.5:7b"


def run(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "project.miyu"
    if path.exists():
        raise FileExistsError("已有同名示例，换一个输出目录以保留既有稿件")
    sources = read_sources([HERE / "review.md"])
    sources[
        0
    ].url = "https://github.com/zhongxiaomi06-sudo/vibe_ppt_zxm12138/blob/fb9441f42730986667506185574c35a5d5ffba0a/src/App.jsx"
    sources[0].label = "秘语 PPT 代码走查与重构记录"
    t = monotonic()
    d = generate((HERE / "brief.txt").read_text(), sources, model=MODEL)
    print("generated", round(monotonic() - t, 1), flush=True)
    (folder / "draft.json").write_text(d.model_dump_json(indent=2), encoding="utf-8")
    preflight(d)
    Project.create(path, d)
    project = Project.open(path)
    title = "为什么换了主题，预览却没变？"
    t = monotonic()
    e = revise(project.deck, "s2", f"只把标题改成「{title}」", model=MODEL)
    print("revised", round(monotonic() - t, 1), flush=True)
    assert e.slides[1].title == title
    assert d.slides[0] == e.slides[0] and d.slides[2:] == e.slides[2:]
    assert d.slides[1].model_dump(exclude={"title"}) == e.slides[1].model_dump(exclude={"title"})
    preflight(e)
    project.commit(e)
    (folder / "revised.json").write_text(e.model_dump_json(indent=2), encoding="utf-8")
    export_pptx(Project.open(path).deck, folder / "project.pptx")


if __name__ == "__main__":
    import sys

    run(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1] / "out/live")
