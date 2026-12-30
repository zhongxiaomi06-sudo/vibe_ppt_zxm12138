"""Durable single-user generation. The job holds a snapshot, never executable paths."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from filelock import FileLock
from pydantic import Field

from .agent import generate
from .models import Deck, Model, Source, Theme
from .render import preflight


class Job(Model):
    format: Literal["miyu-job/1"] = "miyu-job/1"
    brief: str = Field(min_length=1, max_length=14000)
    sources: list[Source] = Field(max_length=64)
    theme: Theme
    engine: Literal["classic", "studio"] = "classic"
    model: str | None
    status: Literal["pending", "running", "failed", "ready"] = "pending"
    attempts: int = 0
    result: Deck | None = None


def _persist(path: Path, job: Job):
    with NamedTemporaryFile(dir=path.parent, prefix=".miyu-job-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(job.model_dump_json().encode())
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def prepare(
    path: str | Path,
    brief: str,
    sources: list[Source],
    *,
    model: str | None = None,
    theme: Theme = "miyu",
    engine: Literal["classic", "studio"] = "classic",
) -> Path:
    """Create a private, resumable input snapshot without contacting a model."""
    path = Path(path)
    if not path.name.endswith(".job.json"):
        raise ValueError("任务文件名需以 .job.json 结尾")
    path.parent.mkdir(parents=True, exist_ok=True)
    job = Job(
        engine=engine,
        brief=brief,
        sources=sources,
        model=model or os.getenv("MIYU_MODEL"),
        theme=theme,
    )
    with FileLock(str(path) + ".lock", timeout=1):
        if path.exists() or path.is_symlink():
            raise FileExistsError("任务已存在，请用 retry 或换一个项目名")
        _persist(path, job)
    return path


def resume(path: str | Path, *, model: str | None = None) -> Deck:
    """Run once or resume an interrupted job. A ready job never repeats inference."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or not path.name.endswith(".job.json"):
        raise ValueError("请提供本地 .job.json 任务文件")
    with FileLock(str(path) + ".lock", timeout=1):
        job = Job.model_validate_json(path.read_bytes())
        if job.status == "ready":
            if job.result is None:
                raise ValueError("已完成任务缺少结果")
            preflight(job.result)
            return job.result
        job.model = model or job.model or os.getenv("MIYU_MODEL")
        job.attempts += 1
        job.status = "running"
        _persist(path, job)
        try:
            from .studio import design

            planner = design if job.engine == "studio" else generate
            deck = planner(job.brief, job.sources, model=job.model, theme=job.theme)
            preflight(deck)
        except Exception:
            job.status = "failed"
            _persist(path, job)
            raise
        job.result = deck
        job.sources = []  # The result already owns a snapshot of every input.
        job.status = "ready"
        _persist(path, job)
        return deck
