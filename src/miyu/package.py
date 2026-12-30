"""Read a restricted PresentationML profile and patch only the selected slide parts.

No Office process, filesystem extraction or remote resource access. Structural checks
are for preservation, not an assurance that a third-party file is safe to execute.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import stat
import tempfile
import unicodedata
import zlib
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from lxml import etree as ET

from .sources import SourceError

_MIB = 1024 * 1024
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_REL_TYPES = {
    "officeDocument",
    "extended-properties",
    "custom-properties",
    "slide",
    "slideLayout",
    "slideMaster",
    "notesSlide",
    "notesMaster",
    "handoutMaster",
    "theme",
    "themeOverride",
    "presProps",
    "viewProps",
    "tableStyles",
    "printerSettings",
    "chart",
    "image",
    "package",
    "worksheet",
    "sharedStrings",
    "styles",
    "table",
    "comments",
    "commentAuthors",
    "customXml",
    "customXmlProps",
}
_ANIM = {_P + n for n in ["anim", "animEffect", "animMotion", "animRot", "animScale", "animClr"]}
_SLIDE = re.compile(r"ppt/slides/slide[0-9]+\.xml")
_BOOK = re.compile(r"ppt/embeddings/[^/]+\.xlsx")
_BLOCKED = re.compile(
    r"macroenabled|vbaproject|activex|oleobject|signature|webextension", re.IGNORECASE
)


def _read(path: Path) -> bytes:
    if path.suffix.lower() != ".pptx" or not stat.S_ISREG(path.lstat().st_mode):
        raise SourceError("请选择普通 .pptx 文件，不支持符号链接")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise SourceError("仅接受普通文件")
        data = f.read(16 * _MIB + 1)
    if not 0 < len(data) <= 16 * _MIB:
        raise SourceError("PPTX 为空或超过 16 MiB")
    return data


def _xml(data: bytes):
    if len(data) > 4 * _MIB:
        raise SourceError("Office 单个 XML 部件超过 4 MiB")
    parser = ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    root = ET.fromstring(data, parser)
    if root.getroottree().docinfo.doctype or root.getroottree().xpath("//processing-instruction()"):
        raise SourceError("不支持文档类型声明或 XML 处理指令")
    return root


def _target(relfile: str, value: str) -> str:
    # Relationship targets are OPC part URIs relative to the owning part's directory.
    if not value or any(c in value for c in "\\:%?#") or not value.isprintable():
        raise SourceError("不支持外部或含歧义的引用")
    path = [] if value.startswith("/") else list(PurePosixPath(relfile).parent.parent.parts)
    for part in value.removeprefix("/").split("/"):
        if part == ".." and path:
            path.pop()
        elif part in {"", ".", ".."}:
            raise SourceError("引用越过文稿内部边界")
        else:
            path.append(part)
    return "/".join(path)


def _relationships(root, name, files):
    if root.tag != _RELS + "Relationships" or PurePosixPath(name).parent.name != "_rels":
        raise SourceError("关系部件无效")
    links = {}
    for node in root:
        if node.tag != _RELS + "Relationship" or len(node):
            raise SourceError("不支持的关系结构")
        key = node.get("Id")
        base, _, kind = node.get("Type", "").rpartition("/")
        standard = base == _R and kind in _REL_TYPES
        meta = base == _RELS[1:-1] + "/metadata" and kind in {"core-properties", "thumbnail"}
        if not key or key in links or not (standard or meta):
            raise SourceError("不支持的部件关系或重复关系 ID")
        if node.get("TargetMode", "Internal") != "Internal":
            raise SourceError("不支持外部引用，请先另存为不含外链的演示文稿")
        dest = _target(name, node.get("Target", ""))
        if dest not in files or (kind == "package" and not _BOOK.fullmatch(dest)):
            raise SourceError("关系部件缺失或嵌入类型不受支持")
        links[key] = (kind, dest)
    return links


def _validate_xml(root, *, workbook=False):
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        tag = ET.QName(node).localname
        if tag in {"oleObj", "control", "script", "externalLink", "webExtension"}:
            raise SourceError("不支持活动内容")
        if node.get("action") or (workbook and tag in {"f", "connection"}):
            raise SourceError("不支持动作链接或含公式与连接的嵌入工作簿")


def _parts(data, budget, *, workbook=False):
    """Validate the outer ZIP and embedded workbooks under one expansion budget."""
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        budget[0] -= len(entries)
        budget[1] -= sum(f.file_size for f in entries)
        if min(budget) < 0:
            raise SourceError("Office 包含过多部件或解压体积过大")
        seen, files = set(), {}
        for f in entries:
            name = f.filename
            key = unicodedata.normalize("NFC", name.removesuffix("/")).casefold()
            if (
                key in seen
                or name != f.orig_filename
                or not name.isprintable()
                or any(c in name for c in "\\:%?#")
                or any(c in {"", ".", ".."} for c in key.split("/"))
                or stat.S_ISLNK(f.external_attr >> 16)
                or f.flag_bits & 1
                or f.compress_type not in {ZIP_STORED, ZIP_DEFLATED}
                or f.file_size > 500 * f.compress_size
            ):
                raise SourceError("Office 包部件有歧义、重名、加密或压缩异常")
            seen.add(key)
            if f.is_dir():
                if f.file_size:
                    raise SourceError("目录部件异常")
                continue
            if _BLOCKED.search(key):
                raise SourceError("不支持宏、控件或签名文稿")
            files[name] = archive.read(f)
    main = "xl/workbook.xml" if workbook else "ppt/presentation.xml"
    ct = _xml(files["[Content_Types].xml"])
    if ct.tag != _CT + "Types" or any(_BLOCKED.search(n.get("ContentType", "")) for n in ct):
        raise SourceError("包类型无效或含宏、控件或签名")
    expected = "spreadsheetml.sheet" if workbook else "presentationml.presentation"
    main_type = f"application/vnd.openxmlformats-officedocument.{expected}.main+xml"
    matches = [
        n.get("ContentType")
        for n in ct.findall(_CT + "Override")
        if n.get("PartName") == "/" + main
    ]
    if matches != [main_type]:
        raise SourceError("缺少文稿或工作簿主部件声明")
    links = {}
    for name, payload in files.items():
        if name.endswith(".rels"):
            links[name] = _relationships(_xml(payload), name, files)
        elif name.endswith(".xml"):
            _validate_xml(_xml(payload), workbook=workbook)
        elif not workbook and _BOOK.fullmatch(name):
            _parts(payload, budget, workbook=True)
        elif not re.fullmatch(
            r"(?:ppt/media/[^/]+|docProps/thumbnail)\.(?:png|jpe?g|gif)"
            r"|ppt/printerSettings/printerSettings\d+\.bin",
            name,
            flags=re.IGNORECASE,
        ):
            raise SourceError("不支持此类嵌入部件")
    entry = [part for kind, part in links["_rels/.rels"].values() if kind == "officeDocument"]
    if entry != [main] or main not in files:
        raise SourceError("Office 包入口无效")
    return files, links


def _slide_order(files, links):
    doc = _xml(files["ppt/presentation.xml"])
    size = doc.find(_P + "sldSz")
    if doc.tag != _P + "presentation" or size is None:
        raise SourceError("缺少演示文稿页面尺寸")
    dims = (int(size.get("cx", "0")), int(size.get("cy", "0")))
    if min(dims) < 1 or max(dims) > 56 * 914400:
        raise SourceError("页面尺寸超出支持范围")
    ids = doc.findall(_P + "sldIdLst/" + _P + "sldId")
    if not 1 <= len(ids) <= 200 or len({s.get("id") for s in ids}) != len(ids):
        raise SourceError("需要 1 至 200 页且每页有独立 ID")
    names = []
    targets = links["ppt/_rels/presentation.xml.rels"]
    for node in ids:
        kind, part = targets[node.get(f"{{{_R}}}id")]
        if not node.get("id") or kind != "slide" or not _SLIDE.fullmatch(part) or part in names:
            raise SourceError("幻灯片顺序或引用无效")
        names.append(part)
    return dims, names


def _content(slide):
    # Line wrapping may split runs or insert soft breaks. Keep paragraph text
    # anchored to its original object, and never reindex animation targets.
    if slide.tag != _P + "sld" or slide.find(_P + "cSld/" + _P + "spTree") is None:
        raise SourceError("幻灯片内容不完整")
    animated = {n.get("spid") for n in slide.iter(_P + "spTgt")}
    objects, ids = [], set()
    for meta in slide.iter(_P + "cNvPr"):
        key = meta.get("id")
        if not key or key in ids:
            raise SourceError("原有形状缺少 ID 或形状 ID 冲突")
        ids.add(key)
        shape = meta.getparent().getparent()
        if shape is None:
            raise SourceError("形状属性不在有效的形状内")
        if (
            shape.tag == _P + "sp"
            and meta.get("name", "").startswith("Miyu Print • ")
            and key not in animated
            and shape.find(_P + "spPr/" + _A + "custGeom") is not None
            and shape.find(_P + "txBody") is None
            and shape.find(".//" + _A + "t") is None
        ):
            continue
        text = []
        if shape.tag not in {_P + "spTree", _P + "grpSp"}:
            text = ["".join(t.text or "" for t in p.iter(_A + "t")) for p in shape.iter(_A + "p")]
        objects.append((shape.tag, key, text))
    fields = [(n.get("id"), n.get("type")) for n in slide.iter(_A + "fld")]
    full_text = "".join(t.text or "" for t in slide.iter(_A + "t"))
    refs = [
        (n.tag, key, value)
        for n in slide.iter()
        for key, value in n.attrib.items()
        if key.startswith(f"{{{_R}}}")
    ]
    effects = [
        ET.tostring(n, method="c14n", exclusive=True)
        for n in slide.iter(_P + "timing", _P + "transition")
    ]
    return objects, fields, full_text, refs, effects


class Package:
    """Editable XML pages in presentation order. All other package parts are read-only."""

    def __init__(self, source: Path):
        self._source = Path(source).absolute()
        self._raw = _read(self._source)
        self.digest = hashlib.sha256(self._raw).hexdigest()
        try:
            self._files, links = _parts(self._raw, [1500, 64 * _MIB])
            (self.width, self.height), self._names = _slide_order(self._files, links)
            self.slides: list[ET._Element] = [_xml(self._files[name]) for name in self._names]
            self._order = tuple(self.slides)
            self._initial = [ET.tostring(s) for s in self.slides]
            self._protected = [_content(s) for s in self.slides]
        except SourceError:
            raise
        except (BadZipFile, OSError, EOFError, ET.Error, LookupError, ValueError, zlib.error):
            raise SourceError("PPTX 包格式错误或部件缺失") from None

    def _serialize(self, name: str, index: int, slide: ET._Element) -> bytes:
        if ET.tostring(slide) == self._initial[index]:
            return self._files[name]
        _validate_xml(slide)
        if _content(slide) != self._protected[index]:
            raise SourceError("修改影响了原始形状、文字、引用、转场或动画")
        return ET.tostring(slide.getroottree(), encoding="UTF-8", xml_declaration=True)

    def save(self, output: Path) -> dict:
        """Publish a verified copy atomically; never replace an existing destination."""
        output = Path(output)
        if output.suffix.lower() != ".pptx":
            raise ValueError("请指定新的 .pptx 文件名")
        if tuple(self.slides) != self._order:
            raise SourceError("不能增删、替换或移动原稿页面")
        changed, patches = [], {}
        for i, (name, slide) in enumerate(zip(self._names, self.slides)):
            data = self._serialize(name, i, slide)
            if data != self._files[name]:
                patches[name] = data
                changed.append(i + 1)
        output.parent.mkdir(parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(  # noqa: SIM115 - cleanup includes I/O failures
            dir=output.parent, suffix=".pptx", delete=False
        )
        path = Path(stream.name)
        try:
            with stream:
                if patches:
                    with ZipFile(io.BytesIO(self._raw)) as src, ZipFile(stream, "w") as dst:
                        dst.comment = src.comment
                        for item in src.infolist():
                            name = item.filename
                            dst.writestr(item, patches.get(name, self._files.get(name, b"")))
                else:
                    stream.write(self._raw)
                stream.flush()
                os.fsync(stream.fileno())
            # Reopen under the same restrictions as a second edit. Compare the
            # actual saved content, including unreferenced and unknown XML parts.
            copy = Package(path)
            if copy._names != self._names or copy._protected != self._protected:
                raise SourceError("成品页面顺序或内容校验失败")
            if copy._files != self._files | patches:
                raise SourceError("成品部件校验失败")
            if _read(self._source) != self._raw:
                raise SourceError("原文件已变化，请重新打开")
            os.link(path, output)
        finally:
            path.unlink(missing_ok=True)
        return {
            "pages": len(self.slides),
            "changed": changed,
            "charts": sum(bool(re.fullmatch(r"ppt/charts/chart\d+\.xml", k)) for k in self._files),
            "workbooks": sum(bool(_BOOK.fullmatch(k)) for k in self._files),
            "animations": sum(1 for s in self.slides for _ in s.iter(*_ANIM)),
            "animated_pages": sum(s.find(_P + "timing") is not None for s in self.slides),
            "notes": sum(
                bool(re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", k)) for k in self._files
            ),
            "preserved_parts": len(self._files) - len(changed),
            "source_sha256": self.digest,
            "output_sha256": copy.digest,
        }
