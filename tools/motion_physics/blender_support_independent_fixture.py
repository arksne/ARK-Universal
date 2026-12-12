"""Build locked independent-scalar controls or meter the saved poses directly."""
import argparse
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_fixture import profile
from blender_smoke import digest, require
from blender_support_audit_fixture import _write


SOLE = [[x, y, 0] for x in (-.1, .1) for y in (-.1, .1)]
KNOTS = [10, 11-3/256, 11, 11+3/256, 12]


def _build(path, kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.frame_start, scene.frame_end = 10, 12
    rig = bpy.data.objects.new("Balance Rig", bpy.data.armatures.new("Joints"))
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, x, y, z, length, parent=None):
        b = rig.data.edit_bones.new(name)
        b.head, b.tail = (x,y,z), (x,y+length,z)
        if parent:
            b.parent, b.use_connect = parent, True
        return b

    reach = kind in ("chain", "slip")
    if reach:
        bone("Torso", 0, -.05, 1, .1)
        joint = None
        for i in range(8):
            joint = bone("Load" if i == 7 else "Link"+str(i), 0, (i-4)/32, 1.25, 1/32, joint)
            joint.roll = .125*(i%3)
        heel = bone("Heel", 0, -.125, 0, .125)
        bone("Foot", 0, 0, 0, .125, heel)
    else:
        x = {"sparse": .0895, "sync": .0895, "tight": .087}.get(kind, .05)
        bone("Torso", x, -.05, 1, .1)
        bone("Load", x, -.05, 1.5, .1)
        bone("Foot", 0, 0, 0, .125)
    bpy.ops.object.mode_set(mode="OBJECT")

    def keys(name, axis, times, values, turn=False):
        pose = rig.pose.bones[name]
        prop = "rotation_euler" if turn else "location"
        if turn:
            pose.rotation_mode = "XYZ"
        for t, v in zip(times, values, strict=True):
            getattr(pose, prop)[axis] = v
            require(pose.keyframe_insert(data_path=prop, index=axis, frame=t), "cannot key scalar")
        (pose.lock_rotation if turn else pose.lock_location)[axis] = True

    if reach:
        # Both 1/3 phases and noncommuting rotations; no fully keyed union track.
        keys("Torso", 0, [10,11.5,12], [0,.03125,0])
        keys("Torso", 1, [10,10.5,12], [0,.015625,0])
        keys("Link0", 0, [10,11,12], [0,.65,0], True)
        keys("Link1", 1, [10,11.25,12], [0,-.4,0], True)
        keys("Link4", 0, [10,10.5,12], [0,.015625,0], True)
        keys("Load", 2, [10,11.5,12], [-3,3,-3], True)
        keys("Heel", 2, [10,10.5,10.75,12], [0,0,.008 if kind == "slip" else .003,0])
    elif kind == "precision":
        keys("Torso", 0, [10,10.5+2**-20,12], [0,.02,0])
    else:
        keys("Torso", 0, KNOTS, [-.375,-.375,0,.375,.375])
        # Identical continuous slopes. Only Torso has a key at 11 in sparse.
        if kind == "sync":
            keys("Load", 0, KNOTS, [.375,.375,0,-.375,-.375])
        else:
            keys("Load", 0, KNOTS[:2]+KNOTS[3:], [.375,.375,-.375,-.375])
        if kind == "outside":
            keys("Torso", 2, [9,13], [0,.02])
        if kind == "partial":
            keys("Load", 1, [11,12], [0,.01])
    for curve in rig.animation_data.action.fcurves:
        for p in curve.keyframe_points:
            p.interpolation = "BEZIER" if kind == "bezier" else "LINEAR"
        curve.update()
        curve.lock = True
        if kind == "extend":
            curve.extrapolation = "LINEAR"
        elif kind == "muted":
            curve.mute = True
        elif kind == "modifier":
            curve.modifiers.new(type="CYCLES")
    if kind == "remap":
        scene.render.frame_map_new = scene.render.frame_map_old + 1
    scene.frame_set(10)
    require(not bpy.data.meshes and len(scene.objects) == 1, "expected a bare rig")
    require(bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True) == {"FINISHED"}, "cannot save control")


def generate(out):
    out.mkdir(exist_ok=False)
    spec = dict(profile(), contacts=[dict(id="Sole", bone="Foot", start=10, end=12, markers_local_m=SOLE)],
                capsules=[], allowed_pairs=[], locked_bones=[], locked_frames=[])
    spec["mass_segments"] = [dict(bone=name, kg=20, fraction=.5) for name in ("Torso","Load")]
    _write(out / "pair.json", spec)
    for name in ("sparse", "sync", "tight", "chain", "slip", "outside", "partial", "extend",
                 "bezier", "muted", "modifier", "precision", "remap"):
        _build(out / (name+".blend"), name)


def _meter(path):
    """Independent native head/tail readings, rectangular anchors, equal masses."""
    before = digest(path)
    require(bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {"FINISHED"},
            "cannot reload control")
    scene = bpy.context.scene
    rig = scene.objects["Balance Rig"]
    require(all(c.lock for c in rig.animation_data.action.fcurves), "unlocked channel")
    grid = {10+i/64 for i in range(129)} | {11+i/4096 for i in range(-16,17)}
    grid |= set(KNOTS) | {(a+b)/2 for a,b in zip(KNOTS, KNOTS[1:])}
    micro = {11+i/2**20 for i in range(-145,146)}
    extra = {p+d/16384 for p in (10.5,10.75,11.25,11.5,*KNOTS[1:-1]) for d in (-1,1)}
    frames = []
    for t in sorted(grid | micro | extra):
        scene.frame_set(int(t), subframe=t%1)
        graph = bpy.context.evaluated_depsgraph_get()
        require(graph.scene_eval.frame_current_final == t and not bpy.app.autoexec_fail, "mistimed observation")
        obj = rig.evaluated_get(graph)
        world, bones = obj.matrix_world, obj.pose.bones
        points = [list(world @ p) for name in ("Torso","Load") for p in (bones[name].head, bones[name].tail)]
        com = [sum(axis)/4 for axis in zip(*points)]
        sole = [list(world @ bones["Foot"].matrix @ Vector(p)) for p in SOLE]
        if t == 10:
            anchors = sole
            require(all(abs(x-y) < 1e-7 for p,q in zip(sole, SOLE) for x,y in zip(p,q)),
                    "unexpected sole at frame 10")
        margin = min(anchors[-1][j]-abs(com[j]) for j in (0,1))
        lift = max(abs(p[2]-q[2]) for p,q in zip(sole,anchors))
        require(all(p[:2] == q[:2] for p,q in zip(sole,anchors)), "expected purely vertical sole motion")
        frames.append(dict(frame=t, regular=t in grid, micro=t in micro, margin_m=margin,
                           drift_m=lift, tip=points[-1]))
    require(before == digest(path), "meter changed saved bytes")
    return dict(blend_sha256=before, frames=frames)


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
        _write(args.out, {name: _meter(args.measure.absolute() / (name+".blend"))
                          for name in ("sparse", "sync", "tight", "chain", "slip")})
