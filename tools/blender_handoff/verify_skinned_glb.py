"""Reimport a trusted local GLB in a separate empty Blender and compare the samples."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure import measure
from skinned_compare import compare, verify_source


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_inventory(path):
    # One clip in the GLB may map to several Blender actions. Count it in the file.
    with path.open("rb") as stream:
        magic, version, total, size, kind = struct.unpack("<4sIII4s", stream.read(20))
        if (magic, version, kind) != (b"glTF", 2, b"JSON") or total != path.stat().st_size:
            raise ValueError("expected a GLB 2.0 file")
        doc = json.loads(stream.read(size))
    for name in ("meshes", "skins", "animations"):
        if len(doc.get(name, [])) != 1:
            raise ValueError(f"expected one GLB entry in {name}")
    for entry in doc.get("buffers", []) + doc.get("images", []):
        if "uri" in entry:
            raise ValueError("expected embedded binary resources")


def reimport(glb, frames, fps):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(fps)
    scene.render.fps_base = 1.0
    # Otherwise Blender creates an extra mesh for its custom bone display shape.
    status = bpy.ops.import_scene.gltf(filepath=str(glb), merge_vertices=False,
                                       disable_bone_shape=True)
    if status != {"FINISHED"}:
        raise RuntimeError("GLB import failed")
    meshes = [o for o in scene.objects if o.type == "MESH"]
    rigs = [o for o in scene.objects if o.type == "ARMATURE"]
    if len(meshes) != 1 or len(rigs) != 1:
        raise ValueError("expected one imported mesh and one armature")
    rig = rigs[0]
    if not rig.animation_data or not rig.animation_data.action:
        raise ValueError("missing imported armature action")
    start, end = rig.animation_data.action.frame_range
    # glTF stores time, not Blender's original frame numbering.
    mapped = [round(start) + f - frames[0] for f in frames]
    if abs(start - mapped[0]) > 0.001 or abs(end - mapped[-1]) > 0.001:
        raise ValueError("imported clip duration differs from the source sample span")
    return mapped, measure(meshes[0], rig, mapped)


def verify(glb, source, report):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise RuntimeError("use background Blender with --disable-autoexec")
    if report.suffix.lower() != ".json" or report.exists() or report.is_symlink():
        raise ValueError("expected a new .json report")
    result = {"schema": "ark.skinned-glb.verification.v1", "pass": False,
              "blender": bpy.app.version_string}
    try:
        raw = source.read_bytes()
        result["source_sha256"] = hashlib.sha256(raw).hexdigest()
        result["glb_sha256"] = digest(glb)
        data = json.loads(raw)
        verify_source(data, result["glb_sha256"])
        result["blend_sha256"] = data["blend_sha256"]
        result["frames"] = frames = data["frames"]
        check_inventory(glb)
        expected = data["measurements"]
        mapped, measured = reimport(glb, frames, expected["fps"])
        result["import_frames"] = mapped
        result["measurements"] = compare(expected, measured, len(frames))
        if digest(glb) != result["glb_sha256"] or digest(source) != result["source_sha256"]:
            raise ValueError("inputs changed during reimport")
        result["pass"] = True
    except Exception as error:
        result["error"] = str(error)
        raise
    finally:
        payload = json.dumps(result, sort_keys=True, allow_nan=False)
        with report.open("x", encoding="utf-8", newline="\n") as stream:
            print(payload, file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--glb", "--source", "--report"):
        parser.add_argument(flag, required=True, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    verify(args.glb.absolute(), args.source.absolute(), args.report.absolute())


if __name__ == "__main__":
    main()
