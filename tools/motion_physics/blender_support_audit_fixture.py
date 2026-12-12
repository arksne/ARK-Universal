"""Generate bare-armature controls or independently remeasure their saved motion."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_smoke import close, digest, require


def _write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, allow_nan=False, sort_keys=True, indent=2)


def _scene(path, times, values, *, bone="Foot.L", turn=False, eased=False):
    from blender_fixture import build

    scene, rig = build()
    scene.frame_end = times[-1]
    pose = rig.pose.bones[bone]
    prop, index = ("rotation_euler", 2) if turn else ("location", 0)
    if turn:
        pose.rotation_mode = "XYZ"
        pose.location.x = .204
    for t, value in zip(times, values, strict=True):
        getattr(pose, prop)[index] = value
        require(pose.keyframe_insert(data_path=prop, index=index, frame=t), "cannot key fixture")
    curve, = rig.animation_data.action.fcurves
    for key in curve.keyframe_points:
        key.interpolation = "BEZIER" if eased else "LINEAR"
    curve.update()
    # A read-only audit should work even without a single editable channel.
    curve.lock = True
    (pose.lock_rotation if turn else pose.lock_location)[index] = True
    scene.frame_set(10)
    require(len(bpy.data.objects) == 1 and not bpy.data.meshes, "expected only an armature")
    require(bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True) == {"FINISHED"}, "cannot save fixture")


def generate(out):
    from blender_fixture import profile

    out.mkdir(exist_ok=False)
    base = dict(profile(), capsules=[], allowed_pairs=[])
    body, load = base["mass_segments"]
    left, right = base["contacts"]
    partial = json.loads((Path(__file__).with_name("examples") / "partial_sole.json").read_bytes())
    heavy = dict(base, contacts=partial["contacts"] + [right])
    _write(out / "heavy.json", heavy)
    _write(out / "light.json", dict(heavy, mass_segments=[body, dict(load, kg=12)]))
    _write(out / "tip.json", dict(base, mass_segments=[body, dict(load, fraction=1)]))
    _write(out / "fixed.json", base)
    for name, x in (("reach", .3456), ("short", .336)):
        _scene(out / (name + ".blend"), [10, 11, 12], [0, x, 0], bone="Load")
    # The loaded tip passes its furthest point between a key and a midpoint.
    delta = 3/256
    _scene(out / "turn.blend", [10, 11-delta, 11, 11+delta, 12],
           [-math.pi/8*i for i in (1, 1, 5, 1, 1)], bone="Load", turn=True)
    for name, peak in (("ease", .003), ("ease-slip", .008)):
        _scene(out / (name + ".blend"), [10, 10.25, 11, 12], [0, peak, 0, 0], eased=True)

    # 12 mm total translation, but only 4 mm from each plant's own anchor.
    # The first and last plant reuse an ID after a separate transfer patch.
    for last in (73, 74):
        first = dict(left, end=24)
        transfer = dict(left, id="Transfer", start=24, end=26)
        final = dict(left, start=26, end=last)
        full = dict(right, end=last)
        motion = dict(base, last=last, locked_frames=[10, last], contacts=[first, transfer, final, full])
        _write(out / f"plants{last-9}.json", motion)
        times = list(range(10, last+1))
        values = [.004*(t-10)/14 if t <= 24 else .004 + .002*(t-24) if t <= 26
                  else .008 + .004*(t-26)/(last-26) for t in times]
        _scene(out / f"walk{last-9}.blend", times, values)
        if last == 73:
            gap = [first, dict(transfer, start=25), final,
                   dict(full, end=24), dict(full, id="Replant", start=25)]
            _write(out / "gap.json", dict(motion, contacts=gap))
            values[times.index(70)] = .020
            _scene(out / "slip.blend", times, values)


def _measure(path, *, turn):
    """Independent meter for these axis-aligned, stationary rectangular soles."""
    before = digest(path)
    require(bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {"FINISHED"},
            "cannot reload fixture")
    rig = bpy.context.view_layer.objects["Balance Rig"]
    curve, = rig.animation_data.action.fcurves
    require(curve.lock and len(bpy.data.objects) == 1 and not bpy.data.meshes, "unexpected saved scene")
    rows = []
    # Every other sample is a 1/64-grid control; odd ticks are extra checks.
    # The rotating load also needs a probe inside its very brief excursion.
    times = {10+i/128 for i in range(257)}
    if turn:
        times.add(11-3/1024)
    for t in sorted(times):
        bpy.context.scene.frame_set(math.floor(t), subframe=t % 1)
        graph = bpy.context.evaluated_depsgraph_get()
        require(graph.scene_eval.frame_current_final == t and not bpy.app.autoexec_fail, "mistimed sample")
        obj = rig.evaluated_get(graph)
        world, bones = obj.matrix_world, obj.pose.bones
        # This is not a second call into the audit. Use the known dimensions
        # and stationary feet; check those assumptions at every sampled time.
        right_edge = .04 if turn or t >= 11 else .0353
        for name, centre in (("Foot.L", .06), ("Foot.R", -.06)):
            frame = world @ bones[name].matrix
            for x in (-.04, right_edge if name == "Foot.L" else .04):
                for y in (0, .2):
                    close(math.dist(frame @ Vector((x, y, 0)), (centre+x, y-.1, 0)), 0)
        edge = (world @ bones["Foot.L"].matrix @ Vector((right_edge, 0, 0))).x
        body, load = bones["Torso"], bones["Load"]
        for kg in ([20] if turn else [12, 20]):
            # Blender world points, then double-precision mass arithmetic.
            a, b = world @ body.head, world @ body.tail
            c, d = world @ load.head, world @ load.tail
            com = [(30*(a[i]+b[i]) + kg*(d[i] if turn else (c[i]+d[i])/2))/(60+kg) for i in range(3)]
            x, y, _ = com
            margin = min(x + .1, edge - x, .1 - abs(y))
            rows.append(dict(frame=t, kg=kg, com_m=com, margin_m=margin))
    require(digest(path) == before, "remeasurement altered input")
    return dict(blend_sha256=before, frames=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--measure", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use background mode with autoexec disabled")
    if args.measure is None:
        generate(args.out.absolute())
    else:
        _write(args.out, {name: _measure(args.measure.absolute() / (name + ".blend"), turn=name == "turn")
                          for name in ("reach", "short", "turn")})
