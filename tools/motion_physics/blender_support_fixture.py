"""Generate isolated, original subframe support controls for the native smoke."""
import argparse
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_keyed_fixture import generate as make_keyed
from blender_smoke import require


def _curve(rig, name, prop, axis, times, values):
    channel = rig.pose.bones[name].path_from_id(prop)
    curve = rig.animation_data.action.fcurves.new(channel, index=axis)
    curve.keyframe_points.add(len(times))
    for point, frame, value in zip(curve.keyframe_points, times, values, strict=True):
        point.co = (frame, value)
        point.interpolation = "LINEAR"
    curve.update()


def _arc(rig):
    # The sleeve can now swing around world Z while its tip carries a mass.
    # The other load briefly counterbalances the arm on each approach.
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bone = rig.data.edit_bones["Forearm.L"]
    bone.tail = (bone.head.x, bone.head.y - .28, bone.head.z)
    bone.roll = 0
    bpy.ops.object.mode_set(mode="OBJECT")
    require(rig.data.bones["Forearm.L"].matrix_local[2][2] == 1, "unexpected arm axis")
    rig.animation_data.action.fcurves.clear()
    times = [10, *(11 + 3*i/256 for i in range(-3, 4)), 12]
    _curve(rig, "Forearm.L", "rotation_euler", 2, times, [math.pi]*3 + [0, -math.pi, 0] + [math.pi]*3)
    _curve(rig, "Forearm.L", "location", 0, times, [0]*9)
    _curve(rig, "Load", "location", 0, times, [0, 0, -.896, -.896, 0, -.896, -.896, 0, 0])


def generate(out, case):
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use background mode with autoexec disabled")
    require(out.suffix.lower() == ".blend" and not out.exists() and not out.is_symlink(),
            "expected a new .blend")
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        make_keyed(Path(folder) / "keyed.blend", "hidden")
        rig = bpy.data.objects["Balance Rig"]
        if case == "arc":
            _arc(rig)
        elif case == "scaled":
            rig.pose.bones["Foot.R"].scale.y = 1.01
        elif case == "constrained":
            constraint = rig.pose.bones["Load"].constraints.new("STRETCH_TO")
            constraint.target, constraint.subtarget = rig, "Foot.R"
        elif case == "oblique":
            bpy.context.view_layer.objects.active = rig
            rig.select_set(True)
            bpy.ops.object.mode_set(mode="EDIT")
            rig.data.edit_bones["Load"].roll = .01
            bpy.ops.object.mode_set(mode="OBJECT")
        elif case == "unsynchronized":
            _curve(rig, "Load", "location", 0, [10, 11, 12], [0, 0, 0])
        else:
            # All ordinary probes, knots and midpoints miss the violation.
            # Returning to the same pose at frame 11 also fools a wrapped angle.
            name = "Foot.L" if case == "foot" else "Load"
            rig.pose.bones[name].rotation_mode = "XYZ"
            rig.pose.bones[name].location.x = .15 if case == "load" else 0
            neutral = math.tau if case == "foot" else 0
            _curve(rig, name, "rotation_euler", 2, [10, 11-3/256, 11, 11+3/256, 12],
                   [neutral, neutral, -math.tau, neutral, neutral])
        bpy.context.scene.frame_set(10)
        saved = Path(folder) / "support.blend"
        require(bpy.ops.wm.save_as_mainfile(filepath=str(saved), copy=True) == {"FINISHED"},
                "cannot save support control")
        os.link(saved, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", required=True,
                        choices=("load", "safe", "foot", "arc", "unsynchronized", "scaled", "constrained", "oblique"))
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    generate(args.out.absolute(), args.case)
