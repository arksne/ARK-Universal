"""Original wide-sleeve control with one extra, editable local translation track."""
import argparse
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_surface_fixture import make_case


def generate(out, linear_extrapolation=False, locked_cuff=False, preserve_volume=False, spike=False):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("use background mode with autoexec disabled")
    if out.suffix.lower() != ".blend" or out.exists() or out.is_symlink():
        raise ValueError("expected a new .blend file")
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        make_case(Path(folder) / "wide.blend", "wide")
        if preserve_volume:
            bpy.data.objects["Suit"].modifiers["Skin"].use_deform_preserve_volume = True
        rig = bpy.data.objects["Balance Rig"]
        if locked_cuff:
            bpy.context.view_layer.objects.active = rig
            rig.select_set(True)
            bpy.ops.object.mode_set(mode="EDIT")
            parent = rig.data.edit_bones["Forearm.L"]
            cuff = rig.data.edit_bones.new("LockedCuff")
            cuff.head, cuff.tail, cuff.parent = parent.head, parent.tail, parent
            bpy.ops.object.mode_set(mode="OBJECT")
        bone = rig.pose.bones["Forearm.L"]
        for frame in (10, 11, 12):
            if not bone.keyframe_insert(data_path="location", index=0, frame=frame):
                raise ValueError("cannot add the translation track")
        curves = rig.animation_data.action.fcurves
        translation = curves.find(bone.path_from_id("location"), index=0)
        knots = []
        if spike:
            # Three subframe twist keys: quick excursion between neighbouring
            # 1/64 probes. The X location keys remain on the ordinary grid.
            twist = curves.find(bone.path_from_id("rotation_euler"), index=1)
            knots = [(10 + i/256, math.pi/2 if i == 14 else twist.evaluate(10 + i/256))
                     for i in (11, 14, 17)]
            twist.keyframe_points.add(len(knots))
            for point, co in zip(twist.keyframe_points[-len(knots):], knots):
                point.co = co
                point.interpolation = "LINEAR"
            twist.update()
        if linear_extrapolation:
            bpy.context.scene.frame_start, bpy.context.scene.frame_end = 9, 13
            translation.extrapolation = "LINEAR"
        for point in translation.keyframe_points:
            point.interpolation = "LINEAR"
        bpy.context.scene.frame_set(10)
        saved = Path(folder) / "original.blend"
        if bpy.ops.wm.save_as_mainfile(filepath=str(saved), copy=True) != {"FINISHED"}:
            raise ValueError("cannot save the control")
        if bpy.ops.wm.open_mainfile(filepath=str(saved), load_ui=False, use_scripts=False) != {"FINISHED"}:
            raise ValueError("cannot reopen the control")
        curves = bpy.data.objects["Balance Rig"].animation_data.action.fcurves
        expected = {('pose.bones["Forearm.L"].rotation_euler', 1): math.pi,
                    ('pose.bones["Forearm.L"].location', 0): 0.}
        if linear_extrapolation and (
            bpy.context.scene.frame_start != 9 or bpy.context.scene.frame_end != 13
            or curves.find('pose.bones["Forearm.L"].location', index=0).extrapolation != "LINEAR"
        ):
            raise ValueError("unexpected extrapolation control")
        if len(curves) != len(expected):
            raise ValueError("expected only translation and twist")
        for curve in curves:
            middle = expected.pop((curve.data_path, curve.array_index))
            points = [(10, 0.), *(knots if middle else []), (11, middle), (12, 0.)]
            if len(curve.keyframe_points) != len(points) or any(
                point.interpolation != "LINEAR" or point.co.x != frame or abs(point.co.y - value) > 1e-6
                for point, (frame, value) in zip(curve.keyframe_points, points)
            ):
                raise ValueError("unexpected saved control keys")
        os.link(saved, out)  # Exclusive even if the destination is created during verification.


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--linear-extrapolation", action="store_true", help="unsafe extrapolation control")
    parser.add_argument("--locked-cuff", action="store_true", help="coaxial child bone lock control")
    parser.add_argument("--preserve-volume", action="store_true", help="unsupported rigid sweep control")
    parser.add_argument("--spike", action="store_true", help="brief unsynchronized twist between probes")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    generate(args.out.absolute(), args.linear_extrapolation, args.locked_cuff, args.preserve_volume, args.spike)
