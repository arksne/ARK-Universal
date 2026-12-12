"""Author original, isolated skin controls; never import an existing user scene."""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_fixture import build, profile


def skin(scene, rig, name, parts, offset):
    # Explicit triangles, outward winding; each disconnected island follows one bone.
    vertices, faces = [], []
    for _, _, (xmin, xmax), (ymin, ymax), (zmin, zmax) in parts:
        base = len(vertices)
        for z in (zmin, zmax):
            for x, y in ((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)):
                vertices.append(tuple(v - d for v, d in zip((x, y, z), offset)))
        for a, b, c, d in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
                           (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            faces.extend(tuple(base + v for v in tri) for tri in ((a, b, c), (a, c, d)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.location = offset
    for i, (material, bone, *_) in enumerate(parts):
        mesh.materials.append(bpy.data.materials.new(material))
        for index in range(12 * i, 12 * (i + 1)):
            mesh.polygons[index].material_index = i
        group = obj.vertex_groups.new(name=bone)
        group.add(list(range(i * 8, i * 8 + 8)), 1., "REPLACE")
    mesh.update()
    obj.modifiers.new("Skin", "ARMATURE").object = rig
    return obj


def make_case(path, case):
    scene, rig = build()
    torso = ("Torso", "Torso", (-.085, .085), (-.085, .085), (.93, 1.42))
    hem = -.035 if case in {"narrow", "nested"} else -.24
    sleeve = ("Sleeve", "Forearm.L", (.262, .338), (hem, .035), (1.02, 1.24))
    if case == "separate":
        skin(scene, rig, "Torso", [torso], (.17, .02, .05))
        skin(scene, rig, "Sleeve", [sleeve], (-.17, .02, .05))
    else:
        obj = skin(scene, rig, "Suit", [torso, sleeve], (.17, .02, .05))
        if case == "adjacent":
            obj.data.polygons[0].material_index = 1  # invalid: shared seam
        elif case == "generated":
            obj.modifiers.new("Extra geometry", "ARRAY")
    arm = rig.pose.bones["Forearm.L"]
    arm.rotation_mode = "XYZ"
    # The bone's own Y axis is vertical. A twist cannot move its head or tail.
    direction = -1 if case == "detour" else 1
    for frame, amount in ((10, 0.), (11, 1.), (12, 0.)):
        if case == "nested":
            arm.location.x = -.6 * amount
            arm.keyframe_insert(data_path="location", index=0, frame=frame)
        else:
            arm.rotation_euler.y = direction * math.pi * amount
            arm.keyframe_insert(data_path="rotation_euler", index=1, frame=frame)
    for curve in rig.animation_data.action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    scene.frame_set(10)
    if bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True) != {"FINISHED"}:
        raise ValueError("cannot save fixture")


def generate(out):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("use background mode with autoexec disabled")
    out.mkdir(exist_ok=False)
    frames = [10 + i / 4 for i in range(9)]
    for layout in ("joined", "separate"):
        regions = [{"object": part} if layout == "separate" else {"object": "Suit", "material": part}
                   for part in ("Torso", "Sleeve")]
        spec = {"schema": "ark.surface.profile.v1", "regions": regions, "frames": frames}
        with (out / (layout + ".json")).open("x", encoding="utf-8") as stream:
            json.dump(spec, stream, indent=2)
    with (out / "profile.json").open("x", encoding="utf-8") as stream:
        json.dump(profile(), stream, indent=2)
    for case in ("wide", "narrow", "detour", "separate", "nested", "adjacent", "generated"):
        make_case(out / (case + ".blend"), case)

    # Verify the saved key data, not just the values requested above.
    for case in ("wide", "narrow", "detour", "separate"):
        path = out / (case + ".blend")
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        action = bpy.data.objects["Balance Rig"].animation_data.action
        curve, = action.fcurves
        keys = [(p.co.x, p.co.y, p.interpolation) for p in curve.keyframe_points]
        middle = -math.pi if case == "detour" else math.pi
        if (curve.data_path != 'pose.bones["Forearm.L"].rotation_euler' or curve.array_index != 1 or
                len(keys) != 3 or any(frame != t or abs(value - expected) > 1e-6 or style != "LINEAR"
                                      for (frame, value, style), t, expected in
                                      zip(keys, (10, 11, 12), (0., middle, 0.)))):
            raise ValueError("expected only the middle forearm twist to vary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, required=True)
    generate(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]).out.absolute())
