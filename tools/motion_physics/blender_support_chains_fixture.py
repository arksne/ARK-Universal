"""Build original locked chain controls or remeasure them without the audit model."""
import argparse
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_fixture import profile
from blender_smoke import close, digest, require
from blender_support_audit_fixture import _write


CUTS = (10, 11-3/256, 11, 11+3/256, 12)
SOLE = [[x, y, 0] for x in (-.1, .1) for y in (-.1, .1)]


def _scene(path, kind):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.frame_start, scene.frame_end = 10, 12
    rig = bpy.data.objects.new("Balance Rig", bpy.data.armatures.new("Links"))
    rig.location.x = .125
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    def link(name, head, tail, parent=None, *, connect=True, roll=0):
        b = rig.data.edit_bones.new(name)
        b.head, b.tail = Vector(head) - rig.location, Vector(tail) - rig.location
        b.roll = roll
        if parent:
            b.parent, b.use_connect = parent, connect
        return b

    link("Torso", (0, -.25, 1), (0, .25, 1))
    oblique = kind in ("oblique", "slip")
    if oblique:
        # Noncommuting rotations, rolled bases, an offset grandchild and
        # separate translating root ancestors for the mass and the sole.
        shoulder = link("Shoulder", (-.15, 0, 1), (-.025, 0, 1), roll=.42)
        bend = link("Bend", (-.025, 0, 1), (-.025, 0, 1.125), shoulder)
        link("Load", (-.05, .025, 1.2), (-.05, .15, 1.2), bend, connect=False, roll=.35)
        heel = link("Heel", (0, -.125, 0), (0, 0, 0))
        link("Foot", (0, 0, 0), (0, .125, 0), heel)
    else:
        shoulder = link("Shoulder", (.114, 0, 1.5), (.114, .125, 1.5))
        link("Load", (.114, .125, 1.5), (.114, .25, 1.5), shoulder)
        link("Foot", (0, 0, 0), (0, .125, 0))
    bpy.ops.object.mode_set(mode="OBJECT")
    poses = rig.pose.bones

    def key(name, axis, value, *, translation=False):
        pose = poses[name]
        if translation:
            prop, locks = "location", pose.lock_location
        else:
            pose.rotation_mode = "XYZ"
            prop, locks = "rotation_euler", pose.lock_rotation
        getattr(pose, prop)[axis] = value
        require(pose.keyframe_insert(data_path=prop, index=axis, frame=t), "cannot key chain control")
        locks[axis] = True

    for t in CUTS:
        peak = int(t == 11)
        if oblique:
            key("Shoulder", 0, .40*peak)
            key("Shoulder", 0, .05*peak, translation=True)
            key("Bend", 1, -.30*peak)
            key("Load", 2, .60*peak)
            key("Load", 1, 0, translation=True)
            key("Heel", 2, (.008 if kind == "slip" else .003)*peak, translation=True)
        else:
            delta = (3-4*peak)*math.pi/8
            if kind != "unsynced" or not peak:
                key("Shoulder", 2, -math.pi/2 + delta)
            key("Load", 2, -delta/2)
    for curve in rig.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"
        curve.update()
        curve.lock = True
    if kind == "no-inherit":
        poses["Shoulder"].bone.inherit_scale = "NONE"
    scene.frame_set(10)
    require(len(bpy.data.objects) == 1 and not bpy.data.meshes, "expected bare armature")
    require(bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True) == {"FINISHED"}, "cannot save fixture")


def generate(out):
    out.mkdir(exist_ok=False)
    base = dict(profile(), contacts=[dict(id="Sole", bone="Foot", start=10, end=12, markers_local_m=SOLE)],
                capsules=[], allowed_pairs=[], locked_bones=[], locked_frames=[])
    body, load = base["mass_segments"]
    for label, kg in (("heavy", 20), ("light", 12)):
        _write(out / (label+".json"), dict(base, mass_segments=[body, dict(load, kg=kg, fraction=1)]))
    for name in ("elbow", "oblique", "slip", "unsynced", "no-inherit"):
        _scene(out / (name+".blend"), name)


def _measure(path):
    """Known rectangular sole. Compare native poses to a separate planar oracle."""
    before = digest(path)
    require(bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {"FINISHED"},
            "cannot reopen chain")
    scene = bpy.context.scene
    rig = scene.objects["Balance Rig"]
    require(all(c.lock for c in rig.animation_data.action.fcurves) and not bpy.data.meshes
            and rig.data.bones["Load"].use_connect == (path.stem == "elbow"), "unexpected take")
    times = {10+i/64 for i in range(129)} | {11+i/4096 for i in range(-48, 49)}
    times.update((a+b)/2 for a, b in zip(CUTS, CUTS[1:]))
    rows = []
    error = 0. if path.stem == "elbow" else None
    for t in sorted(times):
        scene.frame_set(int(t), subframe=t % 1)
        graph = bpy.context.evaluated_depsgraph_get()
        require(graph.scene_eval.frame_current_final == t and not bpy.app.autoexec_fail,
                "mistimed observation")
        obj = rig.evaluated_get(graph)
        world, bones = obj.matrix_world, obj.pose.bones
        mid = world @ ((bones["Torso"].head + bones["Torso"].tail)/2)
        close(math.dist(mid, (0, 0, 1)), 0)
        tip = list(world @ bones["Load"].tail)
        marks = [list(world @ bones["Foot"].matrix @ Vector(p)) for p in SOLE]
        if t == 10:
            anchors = marks
            for p, a in zip(SOLE, anchors):
                close(math.dist(p, a), 0)
        drift = max(math.dist(a, b) for a, b in zip(anchors, marks))
        peak = max(0, 1-abs(t-11)*256/3)
        if path.stem == "elbow":
            delta = (3-4*peak)*math.pi/8
            expected = (.114+.125*(math.cos(delta)+math.cos(delta/2)),
                        .125*(math.sin(delta)+math.sin(delta/2)), 1.5)
            error = max(error, math.dist(tip, expected))
            close(drift, 0)
        else:
            close(drift, .003*peak)
        margin = {str(k): anchors[-1][0] - max(map(abs, tip[:2]))*k/(60+k) for k in (12, 20)}
        rows.append(dict(frame=t, tip=tip, margin_m=margin, drift_m=drift))
    require(digest(path) == before and (error is None or error < 2e-7),
            "changed take or wrong planar trajectory")
    return dict(blend_sha256=before, frames=rows, max_tip_error_m=error)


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
        _write(args.out, {name: _measure(args.measure.absolute() / (name+".blend"))
                          for name in ("elbow", "oblique")})
