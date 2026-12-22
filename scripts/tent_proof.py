"""Render a folded 180 × 90 × 78 mm tent card locally from a 2:1 PDF page.

    .venv/bin/python scripts/tent_proof.py source.pdf dest.png --page 1

Requires Blender 4.2+ on PATH or in the standard macOS application directory.
The selected page is used as-is for the two identical printed faces.
"""

from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def _render(texture: str, output: str, width: int, samples: int):
    """Executed only by Blender's bundled Python in a disposable factory scene."""
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.cycles.diffuse_bounces = 3
    scene.cycles.seed = 42
    scene.render.resolution_x = width
    scene.render.resolution_y = round(width * 0.625)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = output
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("Diffuse studio fill")
    if bpy.app.version < (5, 0, 0):
        scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes["Background"]
    sky.inputs["Color"].default_value = (1, 1, 1, 1)
    sky.inputs["Strength"].default_value = 0.36

    def paper(name, color, printed=False):
        mat = bpy.data.materials.new(name)
        if bpy.app.version < (5, 0, 0):
            mat.use_nodes = True
        graph = mat.node_tree
        shader = graph.nodes["Principled BSDF"]
        shader.inputs["Base Color"].default_value = (*color, 1)
        shader.inputs["Roughness"].default_value = 0.76
        shader.inputs["Specular IOR Level"].default_value = 0.085 if printed else 0.16
        if printed:
            tex = graph.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(texture)
            tex.extension = "EXTEND"
            graph.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
        return mat

    # One Blender unit is 100 mm. Offset each crease about the incenter
    # to get uniform stock thickness, including the exposed cut edges.
    span, side, base, stock = 1.8, 0.90, 0.78, 0.006
    h = math.sqrt(side**2 - (base / 2) ** 2)
    radius = base * h / (base + 2 * side)
    outer = [(-base / 2, 0), (0, h), (base / 2, 0)]
    factor = 1 - stock / radius
    inner = [(y * factor, radius + (z - radius) * factor) for y, z in outer]
    # Each section stores three outer points, then three inner points.
    vertices = [(x, y, z) for x in (-span / 2, span / 2) for y, z in outer + inner]
    faces, materials, uvs = [], [], []
    front = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for i in range(3):
        j = (i + 1) % 3
        faces.extend(
            [
                (i, i + 6, j + 6, j),  # outside
                (j + 3, j + 9, i + 9, i + 3),  # inner sheet
                (i, j, j + 3, i + 3),  # left edge
                (i + 6, i + 9, j + 9, j + 6),  # right edge
            ]
        )
        materials.extend([0 if i != 2 else 1, 1, 2, 2])
        # The rear face runs from crest to table and is read from the other side.
        uvs.extend([front[2:] + front[:2] if i == 1 else front, front, front, front])

    mesh = bpy.data.meshes.new("Folded stock")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    mesh.materials.append(paper("Printed faces", (0, 0, 0), printed=True))
    mesh.materials.append(paper("Uncoated inner paper", (0.83, 0.81, 0.76)))
    mesh.materials.append(paper("Cut edge", (0.68, 0.66, 0.6)))
    uv = mesh.uv_layers.new(name="Actual artwork")
    for face, material, coords in zip(mesh.polygons, materials, uvs, strict=True):
        face.material_index = material
        for index, pair in zip(face.loop_indices, coords, strict=True):
            uv.data[index].uv = pair
    card = bpy.data.objects.new("Folded card", mesh)
    scene.collection.objects.link(card)
    bevel = card.modifiers.new("Crease radius", "BEVEL")
    bevel.width = 0.0014
    bevel.segments = 3

    bpy.ops.mesh.primitive_plane_add(size=120, location=(0, 0, -0.0001))
    bpy.context.object.data.materials.append(paper("Warm sweep", (0.80, 0.77, 0.72)))

    def aim(obj, position, target):
        scene.collection.objects.link(obj)
        obj.location = position
        obj.rotation_euler = (Vector(target) - Vector(position)).to_track_quat("-Z", "Y").to_euler()

    for name, position, power, size in (
        ("Softbox", (-2.8, -4.7, 4.8), 285, 4.6),
        ("Rim", (2.6, 0.9, 3.0), 36, 2.6),
        ("Back light", (-1.0, 2.9, 3.8), 105, 2.3),
    ):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "DISK"
        lamp.energy = power
        lamp.size = size
        aim(bpy.data.objects.new(name, lamp), position, (0, 0, 0.34))

    camera = bpy.data.cameras.new("Camera")
    camera.lens = 97
    camera.sensor_width = 36
    scene.camera = bpy.data.objects.new("Camera", camera)
    aim(scene.camera, (2.8, -5.8, 2.0), (0, -0.06, 0.355))
    bpy.ops.render.render(write_still=True)


def main():
    import pypdfium2 as pdfium

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--page", type=int, default=1, help="1-based face index")
    parser.add_argument("--width", type=int, default=2200)
    parser.add_argument("--samples", type=int, default=24)
    args = parser.parse_args()
    blender = shutil.which("blender") or "/Applications/Blender.app/Contents/MacOS/Blender"
    if not Path(blender).is_file():
        parser.error("Blender 4.2+ is required for the offline studio render.")
    if not 640 <= args.width <= 4096 or not 1 <= args.samples <= 256:
        parser.error("Width must be 640–4096 and samples must be 1–256.")
    dest = args.destination
    if dest.suffix.lower() != ".png" or dest.exists() or dest.is_symlink():
        parser.error("Choose a new .png path.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        texture = Path(temp).resolve() / "artwork.png"
        result = texture.with_name("proof.png")
        with pdfium.PdfDocument(args.source) as doc:
            if not 1 <= args.page <= len(doc):
                parser.error(f"Page must be in 1–{len(doc)}.")
            page = doc[args.page - 1]
            w, h = page.get_size()
            if h <= 0 or abs(w / h - 2) > 0.005:
                parser.error("Use the 2:1 face PDF, not a full print sheet.")
            page.render(scale=max(3200, args.width * 2) / w).to_pil().convert("RGB").save(texture)
        subprocess.run(
            [
                blender,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--offline-mode",
                "--python-exit-code",
                "1",
                "--python",
                str(Path(__file__).resolve()),
                "--",
                str(texture),
                str(result),
                str(args.width),
                str(args.samples),
            ],
            check=True,
        )
        os.link(result, dest)
    print(dest)


if __name__ == "__main__":
    if "bpy" in sys.modules:
        tex, out, pixels, spp = sys.argv[sys.argv.index("--") + 1 :]
        _render(tex, out, int(pixels), int(spp))
    else:
        main()
