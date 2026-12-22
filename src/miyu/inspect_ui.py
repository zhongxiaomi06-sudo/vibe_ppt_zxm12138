"""Explicit offline proof for trusted HTML. Not exposed through MCP."""

import json
import shutil
import subprocess
from pathlib import Path


def inspect_ui(site: Path, output: Path, *, extract: bool = False) -> dict:
    """Load a trusted package in a fresh Chromium context. Keep detailed measurements on disk."""
    here = Path(__file__).resolve().parent
    name = "extract_scene.cjs" if extract else "review_ui.cjs"
    script = here / "tools" / name
    if not script.exists():
        script = here.parents[1] / "scripts" / name
    node = shutil.which("node")
    if node is None or not script.is_file():
        raise RuntimeError("需要 Node.js 和本地检测脚本")
    site = Path(site).resolve(strict=True)
    output = Path(output)
    if not site.is_dir() or not (site / "index.html").is_file():
        raise ValueError("请输入包含 index.html 的目录")
    if output.is_symlink() or output.exists() or output.resolve().is_relative_to(site):
        raise ValueError("请使用站点外的新目录")
    output.parent.mkdir(exist_ok=True, parents=True)
    report = output / "report.json"
    try:
        run = subprocess.run(
            [node, str(script), str(site), str(output.resolve())],
            capture_output=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("浏览器复核超时") from exc
    if run.returncode:
        if report.exists():
            raise RuntimeError(f"部分未通过，请查看 {report}")
        if b"Cannot find module" in run.stderr or b"Executable doesn't exist" in run.stderr:
            raise RuntimeError("请安装 playwright、three@0.160.0 和 Chromium，见 docs/design.md")
        raise RuntimeError(f"复核失败。请检查站点和浏览器依赖，使用 node {name} 诊断")
    data = json.loads(report.read_bytes())
    if extract:
        return {
            "report": str(report),
            "scenes": len(data["scenes"]),
            "readable": sum(row["glb"]["readable"] for row in data["scenes"]),
        }
    return {
        "report": str(report),
        "views": {
            key: {
                "issues": len(row["surface"]["issues"]),
                "unknown": row["surface"]["checked"]["unknownContrast"],
                "errors": len(row["errors"]),
                "blocked": row["blocked"],
            }
            for key, row in data["targets"].items()
        },
    }
