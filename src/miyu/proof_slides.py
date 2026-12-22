"""Read-only slide proofs for trusted local presentations."""

from __future__ import annotations

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .critique import critique
from .local import _RENDER, _png
from .package import Package
from .preview import PreviewError, preview_native

_COUNTS = ("editable_text_boxes", "charts", "pictures")
_PAGE = re.compile(r"第 (\d+)(?:–(\d+))? 页")
_KINDS = (
    ("字形超出画布", "text-clipped"),
    ("可编辑文字缺少", "text-missing"),
    ("字形区域近乎纯色", "text-obscured"),
    ("字形大面积重合", "text-overlap"),
    ("整页空白", "blank-slide"),
    ("页面尺寸不一致", "page-size"),
    ("页第 ", "chart"),
)


def _issues(audit: dict, frames: list[dict]) -> None:
    """Keep every critique finding, including chart, range and whole-deck findings."""
    for severity in ("error", "warning"):
        for message in audit[severity + "s"]:
            match = _PAGE.match(message)
            start = int(match[1]) if match else 1
            end = int(match[2]) if match and match[2] else start
            if not 1 <= start <= end <= len(frames):
                raise PreviewError("检查返回无效页码")
            kind = next((label for phrase, label in _KINDS if phrase in message), "slide-review")
            for frame in frames[start - 1 : end]:
                frame["issues"].append(
                    {
                        "kind": kind,
                        "target": frame["name"] if match else "document",
                        "severity": severity,
                        "message": message,
                    }
                )


def proof_slides(source: Path, output: Path) -> dict:
    """Render once in a private office profile, then inspect and rasterize the same PDF.

    Rendering failures raise. Defective yet renderable slides keep their evidence
    and carry blocking issues. Glyph boxes are in points from the top left.
    """
    if output.is_symlink() or not output.is_dir() or any(output.iterdir()):
        raise ValueError("请选择已创建的空输出目录")
    with TemporaryDirectory(dir=output) as temporary:
        folder = Path(temporary)
        # Always open a validated snapshot so Office creates no locks beside the source.
        snapshot = folder / "source.pptx"
        details = Package(source).save(snapshot)
        pdf = preview_native(snapshot, folder / "slides.pdf", details["pages"])
        with _RENDER:
            audit = critique(pdf, snapshot)
        pages = audit["pages"]
        if len(pages) != details["pages"]:
            raise PreviewError("；".join(audit["errors"]) or "逐页检查不完整")
        frames = []
        for page in pages:
            name = f"page-{page['page']:02d}"
            image = folder / f"{name}.png"
            _png(pdf, page["page"], image, 1440)
            with Image.open(image) as rendered:
                width, height = rendered.size
                rendered.verify()
            frames.append(
                {
                    "name": name,
                    "image": image.name,
                    "width": width,
                    "height": height,
                    "issues": [],
                    "issue_boxes_pt": page["issue_boxes_pt"],
                    **{key: page[key] for key in _COUNTS},
                }
            )
        _issues(audit, frames)
        summary = {
            "pdf": pdf.name,
            "pages": len(frames),
            "source_sha256": details["source_sha256"],
            **{key: sum(page[key] for page in pages) for key in _COUNTS},
        }
        # A simultaneous proof must not replace an existing result.
        for name in [pdf.name, *(frame["image"] for frame in frames)]:
            (output / name).hardlink_to(folder / name)
    return {"frames": frames, "summary": summary}
