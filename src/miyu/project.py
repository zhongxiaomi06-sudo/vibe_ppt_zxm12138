"""Single-file project history and validated, non-mutating deck operations."""

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Literal

from filelock import FileLock
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Deck, Slide, Source

HISTORY_LIMIT = 20


class ProjectConflictError(RuntimeError):
    """Another writer changed or removed this project's backing file."""


class _Archive(BaseModel):
    """One copy of the input materials shared by all retained versions."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)

    format: Literal["miyu/1"]
    revision: int = Field(ge=1)
    sources: list[Source]
    versions: list[dict[str, Any]] = Field(min_length=1, max_length=HISTORY_LIMIT + 1)
    cursor: int = Field(ge=0)

    @model_validator(mode="after")
    def check_history(self) -> "_Archive":
        if self.cursor >= len(self.versions) or self.revision < len(self.versions):
            raise ValueError("项目版本索引无效")
        # Reject invalid past/future revisions on open, before touching the file.
        for version in self.versions:
            if "sources" in version:
                raise ValueError("历史版本不能覆盖项目来源")
            Deck.model_validate({**version, "sources": self.sources})
        return self

    def snapshot(self) -> Deck:
        deck = Deck.model_validate({**self.versions[self.cursor], "sources": self.sources})
        return deck.model_copy(deep=True)


def _write(path: Path, archive: _Archive, expected: bytes | None) -> bytes:
    """Write a complete sibling first. A failed save never truncates the prior file."""
    data = archive.model_dump_json().encode("utf-8")
    with FileLock(f"{path}.lock", timeout=5):
        if expected is not None:
            if path.is_symlink() or not path.is_file():
                raise ProjectConflictError("项目已移走或被替换，无法写入")
            try:
                with path.open("rb") as handle:
                    current = hashlib.file_digest(handle, "sha256").digest()
            except FileNotFoundError as exc:
                raise ProjectConflictError("项目已移走，无法写入") from exc
            if expected != current:
                raise ProjectConflictError("项目已变更，请重新打开后再编辑")
        stream = NamedTemporaryFile(dir=path.parent, prefix=".miyu-", delete=False)  # noqa: SIM115 - cleanup also covers close failures
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if expected is None:
                # Exclusive creation. An existing file must never be replaced.
                try:
                    os.link(temp, path)
                except FileExistsError as exc:
                    raise FileExistsError(f"项目文件已存在，请更换路径或打开 {path}") from exc
            else:
                os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return hashlib.sha256(data).digest()


class Project:
    """Local project. Every successful mutation persists a new revision immediately."""

    def __init__(self, path: Path, archive: _Archive, digest: bytes):
        self._path = path
        self._archive = archive
        self._digest = digest

    @classmethod
    def create(cls, path: str | Path, deck: Deck) -> "Project":
        path = Path(path).expanduser().absolute()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Revalidate the full payload, including changes made through model_copy.
        checked = Deck.model_validate(deck.model_dump())
        archive = _Archive(
            format="miyu/1",
            revision=1,
            sources=checked.sources,
            versions=[checked.model_dump(exclude={"sources"})],
            cursor=0,
        )
        return cls(path, archive, _write(path, archive, None))

    @classmethod
    def open(cls, path: str | Path) -> "Project":
        path = Path(path).expanduser().absolute()
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(f"需要本地项目文件，无法打开 {path}")
        data = path.read_bytes()
        return cls(path, _Archive.model_validate_json(data), hashlib.sha256(data).digest())

    @property
    def deck(self) -> Deck:
        """Detached snapshot. To persist any edits use commit()."""
        return self._archive.snapshot()

    @property
    def revision(self) -> int:
        return self._archive.revision

    @property
    def can_undo(self) -> bool:
        return self._archive.cursor > 0

    @property
    def can_redo(self) -> bool:
        return self._archive.cursor + 1 < len(self._archive.versions)

    def _save(self, **changes: Any) -> Deck:
        updated = self._archive.model_copy(update={"revision": self.revision + 1, **changes})
        result = updated.snapshot()
        digest = _write(self._path, updated, self._digest)
        self._archive, self._digest = updated, digest
        return result

    def commit(self, deck: Deck) -> Deck:
        """Append a validated snapshot, dropping redo history and the oldest excess version."""
        checked = Deck.model_validate(deck.model_dump())
        if checked.sources != self._archive.sources:
            raise ValueError("资料来源已变化，请另建项目")
        versions = self._archive.versions[: self._archive.cursor + 1][-HISTORY_LIMIT:]
        versions.append(checked.model_dump(exclude={"sources"}))
        return self._save(versions=versions, cursor=len(versions) - 1)

    def undo(self) -> Deck:
        if not self.can_undo:
            raise ValueError("没有可撤销的版本")
        return self._save(cursor=self._archive.cursor - 1)

    def redo(self) -> Deck:
        if not self.can_redo:
            raise ValueError("没有可恢复的版本")
        return self._save(cursor=self._archive.cursor + 1)


def _index(deck: Deck, slide_id: str) -> int:
    for index, slide in enumerate(deck.slides):
        if slide.id == slide_id:
            return index
    raise ValueError(f"找不到页面 {slide_id}")


def edit(deck: Deck, slide_id: str, **fields: Any) -> Deck:
    """Replace fields of one page by ID, without changing its identity."""
    if not fields or "id" in fields or fields.keys() - Slide.model_fields.keys():
        raise ValueError("请提供有效的页面字段，不能修改 id")
    if deck.direction and {"refs", "visual", "layout"}.intersection(fields):
        raise ValueError("设计稿已锁定来源、图文绑定和内容类型，请用新资料重新设计。")
    data = deck.model_dump()
    data["slides"][_index(deck, slide_id)].update(fields)
    return Deck.model_validate(data)


def move(deck: Deck, slide_id: str, position: int) -> Deck:
    """Move an existing page to a one-based final position."""
    if type(position) is not int or not 1 <= position <= len(deck.slides):
        raise ValueError(f"目标位置必须为 1 至 {len(deck.slides)} 的整数")
    data = deck.model_dump()
    slide = data["slides"].pop(_index(deck, slide_id))
    data["slides"].insert(position - 1, slide)
    return Deck.model_validate(data)


def remove(deck: Deck, slide_id: str) -> Deck:
    if len(deck.slides) == 1:
        raise ValueError("文稿至少保留一页")
    data = deck.model_dump()
    data["slides"].pop(_index(deck, slide_id))
    return Deck.model_validate(data)


def retheme(deck: Deck, theme: str) -> Deck:
    return Deck.model_validate({**deck.model_dump(), "theme": theme})
