"""Use the delivered file as the single source for an office-rendered preview."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from pptx import Presentation
from pypdf import PdfReader


class PreviewError(RuntimeError):
    pass


def _environment(folder: Path) -> dict[str, str]:
    env = os.environ.copy()
    # Some headless macOS builds ship with only a private fontconfig directory.
    if sys.platform == "darwin" and not env.get("FONTCONFIG_FILE"):
        fonts = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library/Fonts",
        ]
        conf = folder / "fonts.conf"
        entries = "".join(f"<dir>{escape(str(p))}</dir>" for p in fonts if p.exists())
        conf.write_text(
            f"<fontconfig>{entries}<cachedir>{escape(str(folder))}</cachedir></fontconfig>"
        )
        env["FONTCONFIG_FILE"] = str(conf)
        env["FONTCONFIG_PATH"] = str(folder)
    return env


def _check(pptx: Path, pdf: Path):
    original = Presentation(str(pptx))
    pages = PdfReader(pdf).pages
    if len(original.slides) != len(pages):
        raise PreviewError("PDF 页数和 PPTX 不一致")
    for i, (slide, page) in enumerate(zip(original.slides, pages), 1):
        text = "".join(page.extract_text().split())
        for obj in slide.shapes:
            if obj.has_text_frame and "".join(obj.text.split()) not in text:
                raise PreviewError(f"第 {i} 页 {obj.name} 预览文字不完整，请检查字体及排版")


def preview(pptx: str | Path, path: str | Path | None = None, *, timeout: int = 100) -> Path:
    """Convert a trusted, locally authored PPTX to PDF. Never execute untrusted Office files."""
    source = Path(pptx).resolve(strict=True)
    target = Path(path) if path else source.with_suffix(".pdf")
    return _convert(source, target, timeout, None)


def _office() -> str:
    if executable := shutil.which("soffice") or shutil.which("libreoffice"):
        return executable
    if sys.platform == "darwin":
        app = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
        if app.is_file() and os.access(app, os.X_OK):
            return str(app)
        # Last resort for hosts launched without the Codex runtime on PATH.
        runtime = Path.home() / ".cache/codex-runtimes/codex-primary-runtime"
        bundled = runtime / "dependencies/bin/override/soffice"
        if bundled.is_file() and os.access(bundled, os.X_OK) and not bundled.is_symlink():
            info = bundled.stat()
            if info.st_uid == os.getuid() and not info.st_mode & 0o022:
                return str(bundled)
    raise PreviewError("未找到 LibreOffice，请安装并将 soffice 加入 PATH。PPTX 可独立打开。")


def preview_native(source: Path, target: Path, pages: int) -> Path:
    """Render an already validated native package. Arbitrary layouts may reorder PDF runs."""
    return _convert(source.resolve(strict=True), target, 100, pages)


def _convert(source: Path, target: Path, timeout: int, pages: int | None) -> Path:
    if source.suffix.lower() != ".pptx" or target.suffix.lower() != ".pdf":
        raise ValueError("需要 .pptx 输入和 .pdf 输出")
    executable = _office()
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        folder = Path(temp).resolve()
        try:
            result = subprocess.run(
                [
                    executable,
                    "-env:UserInstallation=" + (folder / "profile").as_uri(),
                    "--headless",
                    "--convert-to",
                    "pdf:impress_pdf_Export",
                    "--outdir",
                    str(folder),
                    str(source),
                ],
                check=False,
                capture_output=True,
                timeout=timeout,
                env=_environment(folder),
            )
        except subprocess.TimeoutExpired:
            raise PreviewError("LibreOffice 渲染超时，原文件未改动") from None
        produced = folder / source.with_suffix(".pdf").name
        if result.returncode or not produced.exists():
            raise PreviewError("LibreOffice 无法生成 PDF，请检查源文件和字体")
        if pages is None:
            _check(source, produced)
        elif len(PdfReader(produced).pages) != pages:
            raise PreviewError("渲染页数和原稿不一致，请检查隐藏页及演示软件兼容性")
        os.replace(produced, target)
    return target
