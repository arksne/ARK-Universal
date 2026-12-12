"""Create the original off-grid regression takes for blender_keyed_smoke.py."""
import argparse
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_repair_fixture import generate as make_original
from blender_smoke import require


def generate(out, case):
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use background mode with autoexec disabled")
    require(out.suffix.lower() == ".blend" and not out.exists() and not out.is_symlink(),
            "expected a new .blend")
    # At every ordinary 1/64 probe the cuff is either untwisted or at pi.
    # 3/256 survives Blender's close-key merging and fits inside that gap.
    extra = [11 - 3/256, 11 + 3/256]
    if case == "dense":
        extra = [10 + (4*i + 3)/128 for i in range(20)]
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        make_original(Path(folder) / "wide.blend")
        rig = bpy.data.objects["Balance Rig"]
        curves = rig.animation_data.action.fcurves
        twist = ('pose.bones["Forearm.L"].rotation_euler', 1)
        shift = ('pose.bones["Forearm.L"].location', 0)
        expected = {twist: [(10, 0), (11, math.pi), (12, 0)], shift: [(10, 0), (11, 0), (12, 0)]}
        if case in ("slip", "load", "near-load"):
            bone, offset = ("Foot.L", .03) if case == "slip" else ("Load", .177 if case == "near-load" else .4)
            key = (rig.pose.bones[bone].path_from_id("location"), 0)
            curves.new(key[0], index=key[1])
            expected[key] = [(10, 0), (10+11/256, 0), (10+14/256, offset), (10+17/256, 0), (12, 0)]
        else:
            expected[twist].extend((t, 0) for t in extra)
            if case != "unsynchronized":
                expected[shift].extend((t, 0) for t in extra)
        for curve in curves:
            points = curve.keyframe_points
            knots = expected[curve.data_path, curve.array_index]
            knots.sort()
            if len(knots) > len(points):
                points.add(len(knots) - len(points))
            for point, co in zip(points, knots):
                point.co = co
                point.interpolation = "LINEAR"
            curve.update()
        saved = Path(folder) / "control.blend"
        require(bpy.ops.wm.save_as_mainfile(filepath=str(saved), copy=True) == {"FINISHED"},
                "cannot save keyed control")
        require(bpy.ops.wm.open_mainfile(filepath=str(saved), load_ui=False, use_scripts=False) == {"FINISHED"},
                "cannot reopen keyed control")
        curves = bpy.data.objects["Balance Rig"].animation_data.action.fcurves
        require(len(curves) == len(expected), "unexpected channels")
        for curve in curves:
            knots = expected.pop((curve.data_path, curve.array_index))
            require(len(curve.keyframe_points) == len(knots) and all(
                (p.co.x, p.interpolation) == (t, "LINEAR") and abs(p.co.y - y) <= 1e-6
                for p, (t, y) in zip(curve.keyframe_points, knots)),
                "unexpected saved keys")
        os.link(saved, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case", default="hidden",
                        choices=("hidden", "unsynchronized", "slip", "load", "near-load", "dense"))
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    generate(args.out.absolute(), args.case)
