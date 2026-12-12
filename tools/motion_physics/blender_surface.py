"""Read two explicit evaluated skin regions from a trusted saved Blender scene."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

if __package__:
    from .run import read_input
    from .surface import MAX_TRIANGLES, audit_sample
else:
    from run import read_input
    from surface import MAX_TRIANGLES, audit_sample


SCOPE = ("Only the two selected evaluated triangle regions at the reported Blender times, "
         "in world metres. No continuous, full-volume, other-pair or render guarantee.")
FRAME_TOLERANCE = 1e-6
MAX_MESH_TRIANGLES = 16384


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _hash(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def validate_profile(spec):
    if (not isinstance(spec, dict) or spec.keys() != {"schema", "regions", "frames"}
            or spec["schema"] != "ark.surface.profile.v1"):
        raise ValueError("expected an ark.surface.profile.v1 profile with regions and frames")
    times = spec["frames"]
    if (not isinstance(times, list) or not 1 <= len(times) <= 64 or
            any(type(t) not in (int, float) or not -1_000_000 <= t <= 1_000_000 for t in times) or
            any(a >= b for a, b in zip(times, times[1:]))):
        raise ValueError("expected 1–64 strictly increasing sample times in ±1000000 frames")
    pair = spec["regions"]
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError("declare exactly two regions")
    for item in pair:
        if (not isinstance(item, dict) or item.keys() not in ({"object"}, {"object", "material"}) or
                any(not isinstance(v, str) or not v.strip() or "\0" in v or len(v.encode("utf-8")) > 128
                    for v in item.values())):
            raise ValueError("expected an object and optional material name (1–128 UTF-8 bytes)")
    if pair[0]["object"] == pair[1]["object"] and (
            pair[0] == pair[1] or not all("material" in item for item in pair)):
        raise ValueError("same-object regions require two distinct named materials")


def _layout(mesh):
    # Material membership is by original face ID, never by proximity or weights.
    if not 1 <= len(mesh.vertices) <= 32768 or not 1 <= len(mesh.loops) <= 3 * MAX_MESH_TRIANGLES:
        raise ValueError("empty or over-budget mesh")
    faces = [(p.material_index, tuple(p.vertices)) for p in mesh.polygons]
    if not faces or sum(len(vs) - 2 for _, vs in faces) > MAX_MESH_TRIANGLES:
        raise ValueError("empty mesh or more than 16384 triangles on one object")
    return len(mesh.vertices), faces


def _binding(obj, region, layout):
    index = None
    if "material" in region:
        slots = [i for i, s in enumerate(obj.material_slots)
                 if s.material and s.material.name == region["material"]]
        if len(slots) != 1 or obj.material_slots[slots[0]].link != "DATA":
            raise ValueError("expected one matching mesh-data material slot")
        index = slots[0]
    faces = {i for i, (slot, _) in enumerate(layout[1]) if index is None or slot == index}
    count = sum(len(layout[1][i][1]) - 2 for i in faces)
    if not 1 <= count <= MAX_TRIANGLES:
        raise ValueError(f"expected 1–{MAX_TRIANGLES} triangles in the region")
    vertices = {v for i in faces for v in layout[1][i][1]}
    return index, faces, count, vertices


def _check_faces(layout):
    seen, uses = set(), {}
    for _, face in layout[1]:
        key = frozenset(face)
        if len(key) != len(face) or len(face) < 3 or key in seen:
            raise ValueError("repeated vertex or duplicate face")
        seen.add(key)
        for a, b in zip(face, face[1:] + face[:1]):
            edge = (min(a, b), max(a, b))
            uses[edge] = uses.get(edge, 0) + 1
            if uses[edge] > 2:
                raise ValueError("edge incident on more than two faces")


def _check_object(obj):
    if (not obj or obj.type != "MESH" or obj.mode != "OBJECT" or obj.is_instancer or
            obj.instance_type != "NONE" or obj.hide_render):
        raise ValueError("expected a visible, non-instancing mesh in Object Mode")
    for mod in obj.modifiers:
        if (mod.type != "ARMATURE" or not mod.show_viewport or not mod.show_render or
                not mod.object or mod.object.data.pose_position != "POSE"):
            raise ValueError("only enabled Armature modifiers in Pose Position are supported")


def _region(obj, graph, region, layout, binding):
    if not obj.visible_get():
        raise ValueError("selected mesh is hidden")
    evaluated = obj.evaluated_get(graph)
    _check_object(evaluated)
    if not evaluated.is_evaluated or evaluated.original != obj or _binding(evaluated, region, layout) != binding:
        raise ValueError("unexpected evaluated object or material binding")
    mesh = evaluated.to_mesh()
    try:
        if not mesh or _layout(mesh) != layout:
            raise ValueError("evaluated topology or face assignments differ from the saved mesh")
        mesh.calc_loop_triangles()
        index, faces, count, vertices = binding
        ids = [(t.polygon_index, tuple(t.vertices)) for t in mesh.loop_triangles if t.polygon_index in faces]
        if len(ids) != count or {p for p, _ in ids} != faces:
            raise ValueError("incomplete evaluated triangulation")
        world = evaluated.matrix_world
        points = {v: tuple(world @ mesh.vertices[v].co) for v in vertices}
        bounds = [[fn(c) for c in zip(*points.values())] for fn in (min, max)]
        triangles = [[points[v] for v in tri] for _, tri in ids]
        return triangles, [p for p, _ in ids], _hash([region, index, ids]), bounds
    finally:
        evaluated.to_mesh_clear()


def _sample(context, frame, regions, selections):
    scene = context.scene
    scene.frame_set(math.floor(frame), subframe=frame % 1)
    graph = context.evaluated_depsgraph_get()
    actual = graph.scene_eval.frame_current_final
    if (not math.isfinite(actual) or abs(actual - frame) > FRAME_TOLERANCE or
            math.floor(frame) != math.floor(actual) or math.ceil(frame) != math.ceil(actual)):
        raise ValueError("requested time lost precision during Blender evaluation")
    data = [_region(obj, graph, region, layout, binding)
            for region, (obj, layout, binding) in zip(regions, selections)]
    triangles, faces, topology, bounds = zip(*data)
    result = audit_sample(*triangles)
    indices = result["triangle_indices"]
    return {
        "frame": frame, "evaluated_frame": actual, "surface": result,
        "face_indices": [f[i] for f, i in zip(faces, indices)] if indices else None,
        "witness_triangles_m": [t[i] for t, i in zip(triangles, indices)] if indices else None,
        "topology_sha256": topology, "geometry_sha256": [_hash(t) for t in triangles], "bounds_m": bounds,
    }


def extract(blend, profile, report):
    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("use background mode with autoexec disabled")
    if (blend.suffix.lower() != ".blend" or blend.is_symlink() or not blend.is_file() or
            report.suffix.lower() != ".json" or report.exists() or report.is_symlink()):
        raise ValueError("expected a regular .blend input and a new .json report")
    spec, profile_hash = read_input(profile)
    validate_profile(spec)
    blend_hash = digest(blend)
    if bpy.ops.wm.open_mainfile(filepath=str(blend), load_ui=False, use_scripts=False) != {"FINISHED"}:
        raise ValueError("cannot open scene")
    scene = bpy.context.scene
    render = scene.render
    if bpy.app.autoexec_fail or bpy.data.libraries:
        raise ValueError("expected self-contained scene with no disabled script dependencies")
    if (scene.unit_settings.system != "METRIC" or scene.unit_settings.scale_length != 1 or
            render.fps_base != 1 or render.frame_map_new != render.frame_map_old):
        raise ValueError("expected Metric, unit scale 1, integer FPS and no time remapping")
    if spec["frames"][0] < scene.frame_start or spec["frames"][-1] > scene.frame_end:
        raise ValueError("sample times outside the saved scene range")

    selections = []
    for region in spec["regions"]:
        obj = bpy.context.view_layer.objects.get(region["object"])
        _check_object(obj)
        layout = _layout(obj.data)
        _check_faces(layout)
        selections.append((obj, layout, _binding(obj, region, layout)))
    left, right = selections
    if left[0] == right[0] and not left[2][3].isdisjoint(right[2][3]):
        raise ValueError("same-mesh regions share vertices; exclude seams and adjacent parts")

    samples = []
    for frame in spec["frames"]:
        row = _sample(bpy.context, frame, spec["regions"], selections)
        if bpy.app.autoexec_fail:
            raise ValueError("script dependencies are unsupported")
        if samples and (row["evaluated_frame"] <= samples[-1]["evaluated_frame"] or
                        row["topology_sha256"] != samples[0]["topology_sha256"]):
            raise ValueError("aliased sample times or changing triangle identities")
        samples.append(row)
    states = {s["surface"]["status"] for s in samples}
    data = {
        "schema": "ark.surface.report.v1", "blender": bpy.app.version_string,
        "scene": scene.name, "fps": render.fps, "scope": SCOPE,
        "blend_sha256": blend_hash, "profile_sha256": profile_hash, "regions": spec["regions"],
        "status": "FAIL" if "FAIL" in states else "PASS" if states == {"PASS"} else "UNKNOWN",
        "samples": samples,
    }
    encoded = (json.dumps(data, allow_nan=False) + "\n").encode("utf-8")
    if digest(blend) != blend_hash or digest(profile) != profile_hash:
        raise ValueError("source changed during evaluation")
    with report.open("xb") as stream:
        stream.write(encoded)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--profile", "--report"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    extract(args.blend.absolute(), args.profile.absolute(), args.report.absolute())
