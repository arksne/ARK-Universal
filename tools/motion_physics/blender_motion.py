"""Sample one trusted, saved armature in a fresh background Blender process."""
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
    from .run import MAX_BYTES, analyze, read_input
else:
    from run import MAX_BYTES, analyze, read_input


FIELDS = {"schema", "armature", "first", "last", "interpolation", "mass_segments", "contacts", "support_options",
          "capsules", "allowed_pairs", "clearance_m", "locked_frames", "locked_bones"}
CHORD_LIMIT_M = 1e-5


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def validate_spec(spec):
    if (not isinstance(spec, dict) or spec.keys() != FIELDS
            or spec["schema"] != "ark.motion-physics-blender.v1"):
        raise ValueError("expected the exact Blender profile fields (see BLENDER.md)")
    if spec["interpolation"] != "linear_world_endpoints":
        raise ValueError("declare the linear_world_endpoints surrogate explicitly")
    first, last = spec["first"], spec["last"]
    if (type(first) is not int or type(last) is not int or not 1 <= last - first < 600
            or first < -1_000_000 or last > 1_000_000):
        raise ValueError("expected 2–600 contiguous frames in ±1000000")
    for key, limit in (("capsules", 64), ("contacts", 600), ("mass_segments", 128), ("locked_bones", 128)):
        if not isinstance(spec[key], list) or len(spec[key]) > limit:
            raise ValueError(f"expected up to {limit} entries in {key}")
    for segment in spec["mass_segments"]:
        if not isinstance(segment, dict) or "bone" not in segment:
            raise ValueError("invalid mass segment")
    for capsule in spec["capsules"]:
        if not isinstance(capsule, dict) or capsule.keys() != {"bone", "radius_m"}:
            raise ValueError("only bone and radius_m are supplied for a capsule")
    for contact in spec["contacts"]:
        if (not isinstance(contact, dict)
                or contact.keys() != {"id", "start", "end", "bone", "markers_local_m"}):
            raise ValueError("invalid contact declaration")
        start, end = contact["start"], contact["end"]
        if not isinstance(contact["id"], str) or not contact["id"].strip() or len(contact["id"]) > 128:
            raise ValueError("expected a nonempty contact id up to 128 characters")
        if type(start) is not int or type(end) is not int or not first <= start <= end <= last:
            raise ValueError("expected a valid inclusive contact interval")
        markers = contact["markers_local_m"]
        if (not isinstance(markers, list) or not 1 <= len(markers) <= 128
                or any(not isinstance(p, list) or len(p) != 3 or
                       not all(type(x) in (int, float) and abs(x) <= 1e4 for x in p) for p in markers)):
            raise ValueError("invalid bone-local contact markers")
    names = [item["bone"] for key in ("mass_segments", "capsules", "contacts") for item in spec[key]]
    names.extend(spec["locked_bones"])
    if (not all(isinstance(n, str) and n.strip() and len(n) <= 128 for n in (*names, spec["armature"]))
            or not 1 <= len(set(names)) <= 128):
        raise ValueError("expected an armature name and at most 128 named bone tracks")
    return sorted(set(names))


def sample(scene, rig, names, contacts, frame):
    import bpy
    from mathutils import Vector

    scene.frame_set(math.floor(frame), subframe=frame % 1)
    evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    world, pose = evaluated.matrix_world, evaluated.pose.bones
    bones = {k: {"head": list(world @ pose[k].head), "tail": list(world @ pose[k].tail)} for k in names}
    active = {}
    count = 0
    for contact in contacts:
        if contact["start"] <= frame <= contact["end"]:
            count += len(contact["markers_local_m"])
            if count > 128:
                raise ValueError("more than 128 active markers")
            matrix = world @ pose[contact["bone"]].matrix
            active[contact["id"]] = [list(matrix @ Vector(p)) for p in contact["markers_local_m"]]
    return {"frame": frame, "bones": bones, "contacts": active}


def chord_error(left, mid, right):
    """A discrepancy rejects the chord; agreement is not proof of linear motion."""
    t = mid["frame"] - left["frame"]

    def delta(a, b, c):
        distance = math.dist(b, [(1 - t) * x + t * y for x, y in zip(a, c)])
        if not math.isfinite(distance):
            raise ValueError("non-finite subframe")
        return distance

    errors = [delta(left["bones"][name][end], bone[end], right["bones"][name][end])
              for name, bone in mid["bones"].items() for end in ("head", "tail")]
    for name, markers in mid["contacts"].items():
        errors.extend(delta(a, b, c) for a, b, c in zip(left["contacts"][name], markers, right["contacts"][name]))
    return max(errors)


def extract(blend, spec_path, out):
    import bpy

    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("use factory-startup background mode with autoexec disabled")
    if blend.suffix.lower() != ".blend" or blend.is_symlink() or not blend.is_file() or out.exists():
        raise ValueError("expected a regular .blend and a new output directory")
    spec, profile_hash = read_input(spec_path)
    names = validate_spec(spec)
    blend_hash = digest(blend)
    if bpy.ops.wm.open_mainfile(filepath=str(blend), load_ui=False, use_scripts=False) != {"FINISHED"}:
        raise ValueError("cannot open scene")
    scene = bpy.context.scene
    if bpy.app.autoexec_fail or bpy.data.libraries:
        raise ValueError("use a self-contained scene without linked libraries or disabled script dependencies")
    if not scene.use_gravity or scene.gravity.x or scene.gravity.y or not scene.gravity.z < 0:
        raise ValueError("expected vertical gravity along negative Z")
    rig = bpy.context.view_layer.objects.get(spec["armature"])
    if not rig or rig.type != "ARMATURE" or rig.mode != "OBJECT" or rig.data.pose_position != "POSE":
        raise ValueError("expected an active-layer armature in Object Mode with Pose Position")
    if any(k not in rig.pose.bones for k in names):
        raise ValueError("profile contains an unknown bone")
    render = scene.render
    if (scene.unit_settings.system != "METRIC" or scene.unit_settings.scale_length != 1
            or render.fps_base != 1 or render.frame_map_new != render.frame_map_old):
        raise ValueError("use Metric, unit scale 1, integer FPS and no time remapping")
    first, last = spec["first"], spec["last"]
    if first < scene.frame_start or last > scene.frame_end:
        raise ValueError("requested frames outside saved scene range")
    tracked = {c["bone"] for c in spec["capsules"]}
    capsules = []
    for item in spec["capsules"]:
        parent = rig.data.bones[item["bone"]].parent
        capsules.append({**item, "parent": parent.name if parent and parent.name in tracked else None})

    frames = [sample(scene, rig, names, spec["contacts"], first)]
    midpoints, probes = [], []
    for frame in range(first, last):
        parts = [sample(scene, rig, names, spec["contacts"], frame + t) for t in (.25, .5, .75)]
        frames.append(sample(scene, rig, names, spec["contacts"], frame + 1))
        for row in parts:
            row["time_s"] = (row["frame"] - first) / render.fps
            probes.append({"frame": row["frame"], "time_s": row["time_s"],
                           "error_m": chord_error(frames[-2], row, frames[-1])})
        midpoints.append(parts[1])
    error = max(p["error_m"] for p in probes)
    mode = spec["interpolation"] if error <= CHORD_LIMIT_M else "nonlinear_blender_subframes"
    clip = {field: spec[field] for field in ("mass_segments", "allowed_pairs", "support_options",
                                            "locked_frames", "locked_bones")}
    clip.update(schema="ark.motion-physics.v1", units="m", fps=render.fps, frames=frames,
                contacts=[{k: c[k] for k in ("id", "start", "end")} for c in spec["contacts"]],
                capsules=capsules, collision_options={"interpolation": mode, "clearance_m": spec["clearance_m"]})
    encoded = (json.dumps(clip, allow_nan=False) + "\n").encode("utf-8")
    if len(encoded) > MAX_BYTES:
        raise ValueError("clip exceeds checker budget; use a shorter range")
    analyze(clip)  # apply the same strict profile and observation contracts as the standalone CLI
    source = {
        "schema": "ark.motion-physics-source.v1", "blender": bpy.app.version_string,
        "scene": scene.name, "armature": rig.name, "blend_sha256": blend_hash, "spec_sha256": profile_hash,
        "clip_sha256": hashlib.sha256(encoded).hexdigest(), "first": first, "last": last, "fps": render.fps,
        "scope": "Integer support samples and declared linear endpoint chords only. Subframe agreement "
                 "does not certify native motion, contact, or mesh clearance.",
        "interpolation": mode, "gravity_m_s2": list(scene.gravity),
        "midpoints": midpoints, "probes": probes, "max_chord_error_m": error, "chord_limit_m": CHORD_LIMIT_M,
    }
    receipt = (json.dumps(source, allow_nan=False) + "\n").encode("utf-8")
    if digest(blend) != blend_hash or digest(spec_path) != profile_hash:
        raise ValueError("source changed during sampling")
    out.mkdir(parents=True, exist_ok=False)
    with (out / "clip.json").open("xb") as stream:
        stream.write(encoded)
    with (out / "source.json").open("xb") as stream:
        stream.write(receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--spec", "--out"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    extract(args.blend.absolute(), args.spec.absolute(), args.out.absolute())
