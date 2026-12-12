"""Bake a named mesh and rig from a trusted .blend; capture source evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure import measure, validate_frames


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def export(blend, mesh_name, rig_name, frames, glb, source):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise RuntimeError("use background Blender with --disable-autoexec")
    if blend.suffix.lower() != ".blend" or not blend.is_file():
        raise ValueError("expected a trusted .blend file")
    for path, suffix in ((glb, ".glb"), (source, ".json")):
        if not path.parent.is_dir() or path.suffix.lower() != suffix or path.exists() or path.is_symlink():
            raise ValueError(f"expected a new {suffix} file")
    validate_frames(frames)

    blend_hash = digest(blend)
    if bpy.ops.wm.open_mainfile(filepath=str(blend), load_ui=False, use_scripts=False) != {"FINISHED"}:
        raise RuntimeError("could not load source scene")
    scene = bpy.context.scene
    objects = bpy.context.view_layer.objects
    mesh, rig = objects.get(mesh_name), objects.get(rig_name)
    if mesh is None or rig is None or bpy.context.mode != "OBJECT":
        raise ValueError("save in Object Mode with mesh and rig in the active view layer")
    bpy.ops.object.select_all(action="DESELECT")
    mesh.select_set(True)
    rig.select_set(True)
    objects.active = rig
    if set(bpy.context.selected_objects) != {mesh, rig}:
        raise ValueError("mesh and rig must be selectable")
    scene.frame_start, scene.frame_end = frames[0], frames[-1]
    scene.frame_set(frames[0])
    evidence = measure(mesh, rig, frames)
    # Bake only this selection and range, not every action stored in the file.
    # Stage Blender's output: it does not provide exclusive creation itself.
    with tempfile.TemporaryDirectory() as scratch:
        staged = Path(scratch) / "handoff.glb"
        status = bpy.ops.export_scene.gltf(
            filepath=str(staged), export_format="GLB", use_selection=True, use_active_scene=True,
            export_animations=True, export_skins=True, export_animation_mode="SCENE",
            export_anim_scene_split_object=False, export_anim_slide_to_zero=True,
            export_force_sampling=True, export_frame_step=1,
            export_optimize_animation_size=False, export_frame_range=True,
        )
        if status != {"FINISHED"} or not staged.is_file() or not staged.stat().st_size:
            raise RuntimeError("GLB export did not finish")
        if digest(blend) != blend_hash:
            raise ValueError("source file changed during export")
        report = {"schema": "ark.skinned-glb.v1", "glb_sha256": digest(staged),
                  "blend_sha256": blend_hash, "frames": frames, "measurements": evidence}
        payload = json.dumps(report, sort_keys=True, allow_nan=False)
        with staged.open("rb") as src, glb.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        with source.open("x", encoding="utf-8", newline="\n") as stream:
            print(payload, file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blend", type=Path, required=True)
    parser.add_argument("--mesh", required=True)
    parser.add_argument("--armature", required=True)
    parser.add_argument("--frames", type=int, nargs="+", required=True)
    parser.add_argument("--glb", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    export(args.blend.absolute(), args.mesh, args.armature, args.frames,
           args.glb.absolute(), args.source.absolute())


if __name__ == "__main__":
    main()
