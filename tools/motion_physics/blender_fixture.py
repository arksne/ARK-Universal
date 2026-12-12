"""Build isolated, original articulation controls for blender_smoke.py."""
import argparse
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector


def profile():
    sole = [[-.04, 0, 0], [.04, 0, 0], [.04, .2, 0], [-.04, .2, 0]]
    return {
        "schema": "ark.motion-physics-blender.v1", "armature": "Balance Rig", "first": 10, "last": 12,
        "interpolation": "linear_world_endpoints",
        "mass_segments": [{"bone": "Torso", "kg": 60, "fraction": .5},
                          {"bone": "Load", "kg": 20, "fraction": .5}],
        "contacts": [{"id": foot, "start": 10, "end": 12, "bone": foot, "markers_local_m": sole}
                     for foot in ("Foot.L", "Foot.R")],
        "support_options": {"min_margin_m": .01, "max_drift_m": .005},
        "capsules": [{"bone": "Forearm.L", "radius_m": .05}, {"bone": "Torso", "radius_m": .1}],
        "allowed_pairs": [], "clearance_m": .01,
        "locked_frames": [10, 12], "locked_bones": ["Torso", "Foot.L", "Foot.R", "Load"],
    }


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.frame_start, scene.frame_end = 10, 12
    scene.render.fps, scene.render.fps_base = 24, 1
    data = bpy.data.armatures.new("Mannequin")
    rig = bpy.data.objects.new("Balance Rig", data)
    # Nonzero object transform catches sampling in armature rather than world space.
    rig.location.x = .125
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, head, tail, parent=None):
        b = data.edit_bones.new(name)
        b.head, b.tail = Vector(head) - rig.location, Vector(tail) - rig.location
        if parent:
            b.parent = data.edit_bones[parent]

    bone("Torso", (0, 0, .9), (0, 0, 1.5))
    bone("Head", (0, 0, 1.5), (0, 0, 1.78), "Torso")
    bone("Load", (0, -.08, 1.95), (0, .08, 1.95))
    for side, sign in ((".L", 1), (".R", -1)):
        x, arm = sign * .06, sign * .3
        bone("Thigh" + side, (x, 0, .9), (x, 0, .45), "Torso")
        bone("Shin" + side, (x, 0, .45), (x, -.1, 0), "Thigh" + side)
        bone("Foot" + side, (x, -.1, 0), (x, .1, 0))
        bone("UpperArm" + side, (0, 0, 1.5), (arm, 0, 1.26), "Torso")
        bone("Forearm" + side, (arm, 0, 1.26), (arm, 0, .98))
    bpy.ops.object.mode_set(mode="OBJECT")
    for owner, target in (("UpperArm.L", "Forearm.L"), ("Shin.L", "Foot.L")):
        stretch = rig.pose.bones[owner].constraints.new("STRETCH_TO")
        stretch.target, stretch.subtarget = rig, target
    return scene, rig


def generate(out):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("use factory-startup background mode with autoexec disabled")
    out.mkdir(exist_ok=False)
    with (out / "profile.json").open("x", encoding="utf-8") as stream:
        json.dump(profile(), stream, indent=2)
    scene, rig = build()
    arm, load, foot = (rig.pose.bones[k] for k in ("Forearm.L", "Load", "Foot.L"))
    # The -Z arm's local Z axis is world Y. Only this scalar varies across detours.
    for frame in (10, 11, 12):
        for b in (arm, load, foot):
            b.keyframe_insert(data_path="location", frame=frame)

    def replace(b, axis, value):
        b.location[axis] = value
        if not b.keyframe_insert(data_path="location", index=axis, frame=11,
                                 options={"INSERTKEY_REPLACE"}):
            raise ValueError("expected an existing middle key")

    def save(label):
        for curve in rig.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "CONSTANT" if label == "stepped" else "LINEAR"
                if label == "ease":
                    point.interpolation = "BEZIER"
                    point.handle_left_type = point.handle_right_type = "FREE"
                    x, y = point.co
                    point.handle_left, point.handle_right = (x - 1/3, y), (x + 1/3, y)
        scene.frame_set(10)
        if bpy.ops.wm.save_as_mainfile(filepath=str(out / (label + ".blend")), copy=True) != {"FINISHED"}:
            raise ValueError(f"could not save {label}")

    replace(arm, 2, .06)
    save("steady")
    replace(load, 0, .8)
    save("loaded")
    replace(load, 0, 0)
    replace(foot, 0, .03)
    save("slip")
    replace(foot, 0, 0)
    replace(arm, 0, -.6)
    for label, detour in (("crossing", 0), ("short", .2), ("corrected", .5)):
        replace(arm, 2, detour)
        save(label)
    save("stepped")
    save("ease")

    def keys(label):
        bpy.ops.wm.open_mainfile(filepath=str(out / (label + ".blend")), load_ui=False, use_scripts=False)
        action = bpy.data.objects["Balance Rig"].animation_data.action
        return {(c.data_path, c.array_index, k.co.x): (k.co.y, k.interpolation)
                for c in action.fcurves for k in c.keyframe_points}

    original = keys("crossing")
    changed = ('pose.bones["Forearm.L"].location', 2, 11)
    for label, expected in (("short", .2), ("corrected", .5)):
        candidate = keys(label)
        value, interpolation = candidate.pop(changed)
        if (abs(value - expected) > 1e-6 or interpolation != "LINEAR"
                or {**candidate, changed: (0., "LINEAR")} != original):
            raise ValueError("expected exactly one changed channel/key")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]).out.absolute())
