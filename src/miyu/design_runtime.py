"""Publish only the local browser primitives the author wants, never the author's design."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

BASE = Path(__file__).parent
THREE_HELP = (
    '用普通脚本 <script src="three.min.js"></script> 加载同目录 THREE r160 核心，无 addons。'
)
SURFACE_HELP = (
    "加载同目录普通脚本 miyu.js。Miyu.audit()/repair()/undo() 检查、修复和撤销 UI，"
    '文本加 data-fit="12" 允许缩字至 12px，控件加 data-hit="32" 允许扩大热区。'
    "Miyu.texture(w,h,(ctx,w,h)=>{}) 返回可 toDataURL 的 Canvas。"
)
SPACE_HELP = (
    "const s=Miyu.space({mount:'#view',eye:[1,.7,1],fov:42,lights:true,shadows:true})，"
    "挂载到有尺寸的容器，透明背景，Y朝上，自动灯光、阴影、适配尺寸、拖旋滚轮捏合缩放、双击复位。"
    "s.group(x,y,z,parent)，s.box(w,h,d,材质,x,y,z,parent)，"
    "s.cyl(上半径,下半径,高,材质,x,y,z,parent)，s.ball(半径,材质,x,y,z,parent)，"
    "位置默认0，parent默认s.scene，均返回原生THREE对象，材质可颜色/THREE材质/s.mat({color,map,...})。"
    "s.texture(w,h,(ctx,w,h)=>{})返回CanvasTexture，s.png(texture)返回PNG数据URL。"
    "搭完调用s.fit(对象=s.scene,余量=1.12)自动取景，s.reset()复位，s.render()重绘，"
    "s.report()检查。可直接用s.scene/camera/renderer。"
)


def runtime_help(target: str = "space") -> str:
    if target == "space":
        return THREE_HELP + SURFACE_HELP + SPACE_HELP
    if target == "surface":
        return SURFACE_HELP
    raise ValueError("target 应为 surface 或 space")


def runtime_files(target: str) -> dict[str, bytes]:
    runtime_help(target)
    scripts = [BASE / "runtime/surface.js"]
    files = {}
    if target == "space":
        scripts.append(BASE / "runtime/space.js")
        for name in ("three.min.js", "THREE-LICENSE.txt"):
            files[name] = (BASE / "vendor/three" / name).read_bytes()
    files["miyu.js"] = b"\n;\n".join(p.read_bytes() for p in scripts)
    return files


def export_runtime(output: Path, target: str = "space") -> dict:
    """Publish a new local directory. A pre-existing file or directory is never replaced."""
    files = runtime_files(target)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp)
        for name, data in files.items():
            (staged / name).write_bytes(data)
        output.mkdir()
        for name in files:
            os.link(staged / name, output / name)
    return {
        "folder": str(output),
        "target": target,
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
    }
