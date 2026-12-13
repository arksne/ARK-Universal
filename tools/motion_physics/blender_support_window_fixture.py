"""Original locked long takes and a separate native meter for selected dates."""
import argparse
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_fixture import profile
from blender_smoke import digest, require
from blender_support_audit_fixture import _write
from blender_support_independent_fixture import SOLE, _build


def _long_take(path, kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.frame_start, scene.frame_end = 1, 120
    rig = bpy.data.objects.new("Balance Rig", bpy.data.armatures.new("Joints"))
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for name, z in (("Torso",1), ("Load",1.5), ("Foot",0)):
        bone = rig.data.edit_bones.new(name)
        bone.head, bone.tail = (0,0,z), (0,.125,z)
    bpy.ops.object.mode_set(mode="OBJECT")

    def keys(name, axis, pairs):
        pose = rig.pose.bones[name]
        for t, value in pairs:
            pose.location[axis] = value
            require(pose.keyframe_insert(data_path="location", index=axis, frame=t), "cannot set key")
        pose.lock_location[axis] = True

    # No Torso or Foot key lies inside [40,44]. The Torso is not static.
    keys("Torso", 0, [(30,0), (60,.0625)])
    keys("Load", 0, [(16,0), (41.25,.03125), (70,-.015625)])
    hold = {"stable":.003, "slip":.008, "returned":0}[kind]
    keys("Foot", 2, [(1,0), (20,0), (37,.008 if kind == "returned" else hold),
                     (38,hold), (60,hold), (120,0)])
    for curve in rig.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
        curve.update()
        curve.lock = True
    scene.frame_set(1)
    require(not bpy.data.meshes and len(scene.objects) == 1, "expected one original bare rig")
    require(bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True) == {"FINISHED"}, "cannot save control")


def generate(out):
    out.mkdir(exist_ok=False)
    sole = dict(id="Sole", bone="Foot", start=10, end=12, markers_local_m=SOLE)
    spec = dict(profile(), contacts=[sole], capsules=[], allowed_pairs=[], locked_bones=[], locked_frames=[],
                mass_segments=[dict(bone=n, kg=20, fraction=.5) for n in ("Torso","Load")])
    _write(out/"pair.json", spec)
    for name in ("outside","partial","sparse","chain","bezier","extend","precision"):
        _build(out/(name+".blend"), name)

    for name in ("stable", "slip", "returned"):
        _long_take(out/(name+".blend"), name)
    for name, intervals in (("take", [(20,80)]), ("replant", [(20,25),(38,80)]),
                            ("gap", [(20,41),(43,80)])):
        contacts = [dict(sole, start=a, end=b) for a,b in intervals]
        _write(out/(name+".json"), dict(spec, first=1, last=120, contacts=contacts))


def _meter(path):
    """Direct world-space vertices of the sole and midpoints of two equal masses."""
    before = digest(path)
    require(bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {"FINISHED"},
            "could not open saved control")
    scene = bpy.context.scene
    rig = scene.objects["Balance Rig"]
    require(all(c.lock for c in rig.animation_data.action.fcurves), "unlocked take")
    frames = []
    times = {20,37,38,41.25-1/16384,41.25+1/16384} | {40+i/64 for i in range(257)}
    for t in sorted(times):
        scene.frame_set(int(t), subframe=t%1)
        graph = bpy.context.evaluated_depsgraph_get()
        require(graph.scene_eval.frame_current_final == t and not bpy.app.autoexec_fail, "wrong meter time")
        obj = rig.evaluated_get(graph)
        world, bones = obj.matrix_world, obj.pose.bones
        points = [list(world @ p) for name in ("Torso","Load") for p in (bones[name].head,bones[name].tail)]
        com = [sum(axis)/4 for axis in zip(*points)]
        sole = [list(world @ bones["Foot"].matrix @ Vector(p)) for p in SOLE]
        if t == 20:
            anchors = sole
            require(all(math.dist(a,b) < 1e-7 for a,b in zip(anchors,SOLE)), "wrong original anchor")
        margin = min(anchors[-1][axis] - abs(com[axis]) for axis in (0,1))
        drift = max(math.dist(a,b) for a,b in zip(anchors,sole))
        frames.append(dict(frame=t, torso=points[0], margin_m=margin, drift_m=drift, sole=sole))
    require(before == digest(path), "meter changed input")
    return dict(blend_sha256=before, frames=frames)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--measure", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use isolated background Blender with autoexec disabled")
    if args.measure is None:
        generate(args.out.absolute())
    else:
        _write(args.out, {name: _meter(args.measure.absolute()/(name+".blend"))
                          for name in ("stable","slip","returned")})
