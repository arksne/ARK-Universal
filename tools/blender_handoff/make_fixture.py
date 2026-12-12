"""Create ARK's original two-joint control in a fresh, headless Blender."""
import argparse
from math import radians
from pathlib import Path
import shutil
import sys
import tempfile

import bpy


def build_fixture():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, 13

    # Two connected +Y bones. Only Tip rotates, around its own local X.
    rig = bpy.data.objects.new("Rig", bpy.data.armatures.new("Rig"))
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = rig.data.edit_bones.new("Root")
    root.head, root.tail = (0, 0, 0), (0, 1, 0)
    tip = rig.data.edit_bones.new("Tip")
    tip.head, tip.tail = root.tail, (0, 2, 0)
    tip.parent, tip.use_connect = root, True
    bpy.ops.object.mode_set(mode="OBJECT")

    # Five rows, one UV island. The fourth row blends away from the hinge.
    mesh = bpy.data.meshes.new("Ribbon")
    points = [(x, i / 2, 0) for i in range(5) for x in (-0.125, 0.125)]
    mesh.from_pydata(points, [], [(i, i+1, i+3, i+2) for i in range(0, 8, 2)])
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        uv.data[loop.index].uv = (loop.vertex_index % 2, (loop.vertex_index // 2) / 4)
    material = bpy.data.materials.new("Ribbon")
    material.diffuse_color = (0.04, 0.55, 0.65, 1)
    mesh.materials.append(material)
    ribbon = bpy.data.objects.new("Ribbon", mesh)
    scene.collection.objects.link(ribbon)
    ribbon.parent = rig
    ribbon.modifiers.new("Skin", "ARMATURE").object = rig
    for name, indices in (("Root", [0, 1, 2, 3]), ("Tip", [8, 9])):
        group = ribbon.vertex_groups.new(name=name)
        group.add(indices, 1.0, "REPLACE")
        group.add([4, 5], 0.5, "REPLACE")
        group.add([6, 7], 0.75 if name == "Tip" else 0.25, "REPLACE")

    bone = rig.pose.bones["Tip"]
    bone.rotation_mode = "XYZ"
    for frame, degrees in ((1, 0), (7, 60), (13, -30)):
        bone.rotation_euler.x = radians(degrees)
        bone.keyframe_insert(data_path="rotation_euler", frame=frame)
    rig.animation_data.action.name = "Bend"
    scene.frame_set(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blend", type=Path, required=True)
    target = parser.parse_args(sys.argv[sys.argv.index("--") + 1:]).blend.absolute()
    if not bpy.app.background:
        raise RuntimeError("run in a clean background Blender process")
    if target.suffix.lower() != ".blend" or target.exists() or target.is_symlink():
        raise ValueError("expected a new .blend file")

    build_fixture()
    # Blender's save operator overwrites by default. Copy out exclusively.
    with tempfile.TemporaryDirectory() as scratch:
        staged = Path(scratch) / "control.blend"
        if bpy.ops.wm.save_as_mainfile(filepath=str(staged), copy=True) != {"FINISHED"}:
            raise RuntimeError("could not save control")
        with staged.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)


if __name__ == "__main__":
    main()
