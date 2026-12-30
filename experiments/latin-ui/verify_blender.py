"""Check imported GLB in an empty, background Blender process, without saving changes."""

import json
import sys
from pathlib import Path

import bpy

source = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
result = bpy.ops.import_scene.gltf(filepath=str(source))
objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
faces = sum(len(o.data.polygons) for o in objects)
if "FINISHED" not in result or not faces:
    raise RuntimeError("no mesh faces imported")
print(
    "BLENDER_VERIFIED",
    json.dumps(
        {
            "version": bpy.app.version_string,
            "meshes": len(objects),
            "faces": faces,
            "materials": len(bpy.data.materials),
            "images": sum(1 for im in bpy.data.images if im.has_data and im.source != "VIEWER"),
        }
    ),
)
