"""Local, explicit inputs. No directory walking, external links or execution."""

from __future__ import annotations

import base64
import csv
import io
import math
import re
import stat
import struct
import zlib
from collections.abc import Iterable, Iterator
from decimal import Decimal
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pypdf
from defusedxml.ElementTree import fromstring
from PIL import Image, ImageOps
from pypdf.errors import DependencyError, PyPdfError

from .models import Chart, Source

_MIB = 1024 * 1024
_CHUNK = 2000
_MAX_SOURCES = 64
_TEXT = {".md", ".markdown", ".txt", ".rst"}
_CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".c", ".h", ".cpp"}
_WEB = {".css", ".html", ".sql", ".json"}
_IMAGES = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
_ALLOWED = _TEXT | _CODE | _WEB | _IMAGES.keys() | {".csv", ".docx", ".pptx", ".pdf"}
_INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")


class SourceError(ValueError):
    """An input cannot be read completely within the supported contract."""


def _read(path: Path) -> bytes:
    if path.suffix.lower() not in _ALLOWED:
        raise SourceError("不支持此格式，请指定单个受支持的文件")
    if not stat.S_ISREG(path.lstat().st_mode):
        raise SourceError("只接受普通文件，不接受目录、符号链接或设备")
    with path.open("rb") as stream:
        data = stream.read(16 * _MIB + 1)
    if not data:
        raise SourceError("空文件")
    if len(data) > 16 * _MIB:
        raise SourceError("单文件超过 16 MiB，请拆分后再试")
    return data


def _chunks(text: str) -> Iterator[str]:
    """Prefer paragraph breaks, then sentence boundaries. Never truncate a long line."""
    if _INVALID.search(text):
        raise SourceError("文本含无法写入 PPTX 的控制字符")
    start = 0
    while start < len(text):
        end = min(start + _CHUNK, len(text))
        if end < len(text):
            lower = start + _CHUNK // 2
            split = text.rfind("\n", lower, end)
            if split < 0:
                split = max(text.rfind(c, lower, end) for c in "。！？ ")
            if split >= 0:
                end = split + 1
        if chunk := text[start:end].strip():
            yield chunk
        start = end


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        raise SourceError("请先另存为 UTF-8 文本") from None


_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _chart(data: bytes) -> Chart:
    text = _decode(data)
    if len(text) > 4096 or _INVALID.search(text):
        raise SourceError("CSV 超过 4096 字或含控制字符")
    rows: list[tuple[str, str]] = []
    for row in csv.reader(io.StringIO(text), strict=True):
        if not row:
            continue
        if len(row) != 2 or not all(cell.strip() for cell in row):
            raise SourceError("CSV 需要两列非空数据，第一行为表头")
        fields = [cell.strip() for cell in row]
        if any("\n" in cell or cell.startswith(("=", "{=")) for cell in fields):
            raise SourceError("CSV 不支持公式或跨行内容")
        rows.append((fields[0], fields[1]))
        if len(rows) > 11:
            raise SourceError("单个图表最多 10 个数据点")
    if len(rows) < 3:
        raise SourceError("CSV 需要表头和至少 2 个数据点")
    name = rows[0][1]
    if _NUMBER.fullmatch(name):
        raise SourceError("CSV 首行应包含文字表头，请标明第二列指标名称")
    if len(name) > 80 or len(rows[0][0]) > 80:
        raise SourceError("CSV 表头最多 80 字")
    labels, values = [], []
    for label, raw in rows[1:]:
        if len(label) > 20 or label in labels:
            raise SourceError("分类不能重复且最多 20 字")
        if len(raw) > 80 or not _NUMBER.fullmatch(raw):
            raise SourceError("CSV 第二列需填数值，请将单位写入表头")
        value = float(raw)
        if not math.isfinite(value) or Decimal(str(value)) != Decimal(raw):
            raise SourceError("CSV 数值超出范围或精度，请检查单位")
        labels.append(label)
        values.append(value)
    return Chart(name=name, labels=labels, values=values)


def _image(data: bytes, fmt: str) -> str:
    with Image.open(io.BytesIO(data), formats=[fmt]) as original:
        if original.width * original.height > 20_000_000:
            raise SourceError("图片超过 2000 万像素，请先压缩")
        if getattr(original, "is_animated", False):
            raise SourceError("只支持静态图片")
        image = ImageOps.exif_transpose(original)
        alpha = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if alpha and fmt == "PNG" else "RGB")
        image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        image.info.clear()
        output = io.BytesIO()
        image.save(output, format=fmt, quality=90)
        if output.tell() > 9_000_000:
            raise SourceError("图片重编码后过大，请降低分辨率")
        return base64.b64encode(output.getvalue()).decode("ascii")


def _xml(archive: ZipFile, name: str):
    item = archive.getinfo(name)
    if item.file_size > 4 * _MIB:
        raise SourceError("Office 单个 XML 部件超过 4 MiB")
    return fromstring(archive.read(item), forbid_dtd=True)


def _office(data: bytes, ext: str) -> Iterator[tuple[str, str]]:
    # Only read the document text or declared slides. Never extract archive entries to disk.
    with ZipFile(io.BytesIO(data)) as archive:
        files = archive.infolist()
        if (
            len(files) > 1500
            or len(set(archive.namelist())) != len(files)
            or sum(f.file_size for f in files) > 64 * _MIB
            or any(f.file_size > 500 * f.compress_size for f in files)
        ):
            raise SourceError("Office 包过大、压缩比异常或存在重名部件")
        if ext == ".docx":
            document = _xml(archive, "word/document.xml")
            yield "", _paragraphs(document)
            return
        presentation = _xml(archive, "ppt/presentation.xml")
        links = _xml(archive, "ppt/_rels/presentation.xml.rels")
        targets = {
            r.get("Id"): r.get("Target", "")
            for r in links
            if r.get("TargetMode", "Internal") == "Internal"
        }
        # Follow the presentation's display order, which need not match slide1.xml, slide2.xml...
        slides = presentation.findall("./{*}sldIdLst/{*}sldId")
        if len(slides) > 200:
            raise SourceError("PPTX 超过 200 页，请拆分")
        for n, slide in enumerate(slides, 1):
            rid = next((v for k, v in slide.items() if k.endswith("}id")), None)
            target = targets.get(rid, "")
            if not re.fullmatch(r"(?:/ppt/)?slides/slide[0-9]+\.xml", target):
                raise SourceError("幻灯片引用不受支持")
            xml = _xml(archive, "ppt/" + target.removeprefix("/ppt/"))
            yield f"第 {n} 页", _paragraphs(xml)


def _paragraphs(root) -> str:
    # Visit each node once, including text runs in nested tables and text boxes.
    parts = []
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "t":
            parts.append(node.text or "")
        elif tag in {"p", "br", "cr", "tab"}:
            parts.append(" " if tag == "tab" else "\n")
    return "".join(parts).strip()


def _pdf(data: bytes) -> Iterator[tuple[str, str]]:
    if not hasattr(pypdf, "apply_configuration"):
        raise SourceError("请更新 pypdf 至 6.21.4 或以上版本")
    # Scope stream limits to this read, including embedded forms. No external decoder.
    with pypdf.apply_configuration(
        array_based_stream_maximum_output_length=2 * _MIB,
        zlib_maximum_output_length=4 * _MIB,
        lzw_maximum_output_length=4 * _MIB,
        run_length_maximum_output_length=4 * _MIB,
        stream_decoding_work_maximum_length=32 * _MIB,
        jbig2dec_binary=None,
    ):
        reader = pypdf.PdfReader(io.BytesIO(data), strict=True)
        yield from _pdf_pages(reader)


def _pdf_pages(reader: pypdf.PdfReader) -> Iterator[tuple[str, str]]:
    if reader.is_encrypted:
        raise SourceError("不支持加密 PDF")
    if len(reader.pages) > 200:
        raise SourceError("PDF 超过 200 页，请拆分")
    total = 0
    for n, page in enumerate(reader.pages, 1):
        content = page.get_contents()
        if content is None:
            continue
        size = len(content.get_data())
        total += size
        if size > 2 * _MIB or total > 16 * _MIB:
            raise SourceError("PDF 解压后的页面内容过大，请拆分")
        yield f"第 {n} 页", page.extract_text()


def _parts(data: bytes, extension: str) -> Iterator[tuple[str, str]]:
    if extension == ".pdf":
        yield from _pdf(data)
    elif extension in {".docx", ".pptx"}:
        yield from _office(data, extension)
    else:
        yield "", _decode(data)


def read_sources(paths: Iterable[str | Path]) -> list[Source]:
    """Read named local files in order. The entire batch fails if a file cannot be used."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    sources: list[Source] = []
    size = 0
    encoded_size = 0

    def add(label: str, **fields) -> None:
        nonlocal encoded_size
        encoded_size += len(fields.get("image", ""))
        if encoded_size > 48 * _MIB:
            raise SourceError("图片编码合计超过 48 MiB，请减少图片")
        if len(sources) >= _MAX_SOURCES:
            raise SourceError("来源合计超过 64 片，请减少材料或拆分")
        sources.append(Source(id=f"s{len(sources) + 1}", label=label, **fields))

    for file in paths:
        if isinstance(file, str) and "://" in file:
            raise SourceError("不接受网址，请指定本地文件")
        path = Path(file)
        label = path.name
        if not label or len(label) > 150 or not label.isprintable():
            raise SourceError("请使用 150 字以内的可打印文件名")
        try:
            data = _read(path)
            size += len(data)
            if size > 48 * _MIB:
                raise SourceError("输入合计超过 48 MiB，请分批读取")
            ext = path.suffix.lower()
            if ext == ".csv":
                add(label, chart=_chart(data))
            elif ext in _IMAGES:
                add(label, image=_image(data, _IMAGES[ext]))
            else:
                before = len(sources)
                for page, text in _parts(data, ext):
                    for index, chunk in enumerate(_chunks(text), 1):
                        parts = [label, page, f"片段 {index}" if len(text) > _CHUNK else ""]
                        add(" · ".join(filter(None, parts)), text=chunk)
                if len(sources) == before:
                    raise SourceError("没有可提取的文字，扫描件请先做 OCR")
        except SourceError as exc:
            raise SourceError(f"{label}：{exc}") from None
        except (FileNotFoundError, PermissionError):
            raise SourceError(f"{label}：找不到文件或没有读取权限") from None
        except (
            OSError,
            EOFError,
            LookupError,
            ValueError,
            SyntaxError,
            ArithmeticError,
            RuntimeError,
            BadZipFile,
            struct.error,
            zlib.error,
            csv.Error,
            Image.DecompressionBombError,
            PyPdfError,
            DependencyError,
        ):
            # The parsers can embed private contents and full paths in their exceptions.
            raise SourceError(f"{label}：无法解析，请检查格式、编码或文件是否损坏") from None
    if not sources:
        raise SourceError("请提供至少一份材料")
    return sources
