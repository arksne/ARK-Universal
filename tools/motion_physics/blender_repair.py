"""Inspect or copy one trusted, simple Blender action. Not a clearance verdict."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_motion import sample, validate_spec as validate_motion
from blender_surface import FRAME_TOLERANCE, digest
from repair_key import encode, publish, supplement_profiles
from repair_policy import prepare_candidates, validate_profiles, validate_spec
from run import read_input


def _hash(value):
    data = json.dumps(value, allow_nan=False, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def _scene(path, spec):
    if bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) != {"FINISHED"}:
        raise ValueError("cannot reopen scene")
    scene = bpy.context.scene
    if (bpy.app.autoexec_fail or bpy.data.libraries or bpy.utils.blend_paths()
            or len(bpy.data.scenes) != 1 or scene.unit_settings.system != "METRIC"
            or scene.unit_settings.scale_length != 1 or scene.render.fps_base != 1
            or scene.render.frame_map_new != scene.render.frame_map_old
            or not scene.frame_start <= min(spec["lock_frames"]) <= max(spec["lock_frames"]) <= scene.frame_end):
        raise ValueError("expected one self-contained Metric scene, unmapped time and in-range locks")
    rig = bpy.context.view_layer.objects.get(spec["rig"])
    if (not rig or rig.type != "ARMATURE" or rig.mode != "OBJECT" or not rig.visible_get()
            or rig.data.pose_position != "POSE" or rig.parent or not 1 <= len(rig.pose.bones) <= 512):
        raise ValueError("expected a visible independent armature (Pose Position, Object Mode)")
    bone = rig.pose.bones.get(spec["bone"])
    axis = "XYZ".index(spec["axis"])
    if (not bone or bone.constraints or bone.is_in_ik_chain
            or any(parent.constraints for parent in bone.parent_recursive)
            or (spec["channel"] == "location" and (bone.lock_location[axis] or bone.bone.use_connect))
            or (spec["channel"] == "rotation_euler" and (bone.lock_rotation[axis] or bone.rotation_mode != "XYZ"))):
        raise ValueError("expected an unconstrained, unlocked local channel")
    # The original sleeve and support controls use these on *other* bones.
    for owner in rig.pose.bones:
        for c in owner.constraints:
            if c.type != "STRETCH_TO" or c.target != rig or not c.is_valid:
                raise ValueError("unsupported pose constraint")
            target = rig.pose.bones.get(c.subtarget)
            if not target or target.constraints or any(parent.constraints for parent in target.parent_recursive):
                raise ValueError("unresolved or chained pose constraint")
    ad = rig.animation_data
    if (not ad or not ad.action or ad.action_influence != 1 or ad.action_blend_type != "REPLACE"
            or ad.use_tweak_mode or ad.action.users != 1 or len(bpy.data.actions) != 1
            or hasattr(ad.action, "layers") or ad.action.use_cyclic):
        raise ValueError("expected one unshared, non-cyclic legacy action (Blender 4.3)")
    for block in bpy.data.user_map():
        for node in (block, getattr(block, "node_tree", None)):
            data = getattr(node, "animation_data", None)
            if data and (data.drivers or data.nla_tracks or (node != rig and data.action)):
                raise ValueError("drivers, NLA and additional actions are unsupported")
    meshes = []
    for obj in scene.objects:
        if obj.is_instancer or obj.instance_type != "NONE" or obj.constraints or obj.rigid_body:
            raise ValueError("instancing, object constraints and rigid bodies are unsupported")
        if obj.type == "MESH":
            if (obj.mode != "OBJECT" or obj.hide_render or not obj.visible_get()
                    or any(m.type != "ARMATURE" or m.object != rig or not m.show_viewport or not m.show_render
                           for m in obj.modifiers)):
                raise ValueError("expected visible static meshes or enabled skins bound to the named rig")
            meshes.append(obj)
        elif obj != rig and obj.type not in {"EMPTY", "LIGHT", "CAMERA"}:
            raise ValueError("unexpected extra geometry or armature")
    if not 1 <= len(meshes) <= 128 or sum(len(m.data.vertices) for m in meshes) > 65536:
        raise ValueError("expected 1–128 meshes, at most 65536 total vertices")
    return scene, rig, bone, axis, meshes


def _curves(rig, spec, target):
    """Hash the complete key table, masking only the selected ordinate."""
    action = rig.animation_data.action
    curves, seen, selected, count = [], set(), None, 0
    allowed = {bone.path_from_id(prop) for bone in rig.pose.bones
               for prop in (("location", "rotation_euler") if bone.rotation_mode == "XYZ" else ("location",))}
    if not 1 <= len(action.fcurves) <= 1536:
        raise ValueError("unexpected action size")
    for curve in action.fcurves:
        channel = (curve.data_path, curve.array_index)
        # LINEAR extrapolation would change the slope beyond the guard keys.
        if channel == target and curve.extrapolation != "CONSTANT":
            raise ValueError("target requires CONSTANT extrapolation")
        group = curve.group
        count += len(curve.keyframe_points)
        if (channel in seen or curve.data_path not in allowed or not 0 <= curve.array_index < 3
                or curve.mute or curve.lock or not curve.is_valid or curve.modifiers or curve.sampled_points
                or (group and (group.mute or group.lock)) or not curve.keyframe_points or count > 32768):
            raise ValueError("expected unique editable local channels without modifiers (32768 keys maximum)")
        seen.add(channel)
        points = []
        for i, point in enumerate(curve.keyframe_points):
            time, value = point.co
            if point.interpolation != "LINEAR" or not -1e6 <= time <= 1e6 or (points and time <= points[-1][0]):
                raise ValueError("expected strictly increasing LINEAR keys")
            if channel == target and time == spec["frame"]:
                keys = curve.keyframe_points
                if not 0 < i < len(keys) - 1:
                    raise ValueError("edit requires neighboring guard keys")
                left, right = keys[i - 1].co.x, keys[i + 1].co.x
                locks = spec["lock_frames"]
                if left < min(locks) or right > max(locks) or any(left < f < right for f in locks):
                    raise ValueError("edit would affect a locked frame or escape the audited interval")
                if curve.evaluate(time) != value:
                    raise ValueError("selected key is not evaluated as stored")
                selected, value = point, None
            points.append((time, value, point.type, point.interpolation, point.easing, point.amplitude,
                           point.back, point.period, point.handle_left_type, point.handle_right_type,
                           tuple(point.handle_left), tuple(point.handle_right)))
        curves.append((channel, group.name if group else None, curve.extrapolation, curve.auto_smoothing, points))
    if selected is None:
        raise ValueError("no matching existing key")
    return selected, count, _hash([action.name, curves])


def _pose_locks(scene, rig, motion, surface):
    """A coaxial child can rotate without moving its head or tail."""
    if any(name not in rig.pose.bones for name in validate_motion(motion)):
        raise ValueError("unknown motion-profile bone")
    names = motion["locked_bones"]
    if len(set(names)) != len(names):
        raise ValueError("duplicate locked bone")
    times = set(surface["frames"])
    for supplement in supplement_profiles(surface):
        times.update(supplement["frames"])
    rows = []
    for t in sorted(times):
        track = sample(scene, rig, names, motion["contacts"], t)
        graph = bpy.context.evaluated_depsgraph_get()
        actual = graph.scene_eval.frame_current_final
        if (not math.isfinite(actual) or abs(t - actual) > FRAME_TOLERANCE
                or math.floor(t) != math.floor(actual) or math.ceil(t) != math.ceil(actual)
                or (rows and actual <= rows[-1][1])):
            raise ValueError("pose-lock sample time changed during evaluation")
        posed = rig.evaluated_get(graph)
        matrices = [[tuple(row) for row in posed.matrix_world @ posed.pose.bones[name].matrix]
                    for name in names]
        rows.append((t, actual, _hash((matrices, track["bones"], track["contacts"]))))
    return _hash((names, rows))


def _inspect(path, spec, profiles=None):
    scene, rig, bone, axis, meshes = _scene(path, spec)
    target = (bone.path_from_id(spec["channel"]), axis)
    point, count, signature = _curves(rig, spec, target)
    frame, subframe = scene.frame_current, scene.frame_subframe
    scene.frame_set(spec["frame"])
    evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if getattr(evaluated.pose.bones[bone.name], spec["channel"])[axis] != point.co.y:
        raise ValueError("evaluated channel does not match the selected key")

    locks = []
    for f in spec["lock_frames"]:
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        if graph.scene_eval.frame_current_final != f:
            raise ValueError("lock time changed during Blender evaluation")
        posed = rig.evaluated_get(graph)
        world = posed.matrix_world
        matrices = [(b.name, [tuple(row) for row in world @ b.matrix],
                     tuple(world @ b.head), tuple(world @ b.tail)) for b in posed.pose.bones]
        geometry = []
        for mesh in meshes:
            obj = mesh.evaluated_get(graph)
            if (not obj.is_evaluated or obj.original != mesh or not mesh.visible_get()
                    or len(obj.data.vertices) != len(mesh.data.vertices)):
                raise ValueError("unexpected locked mesh evaluation")
            world = obj.matrix_world
            geometry.append((obj.name, _hash([tuple(world @ v.co) for v in obj.data.vertices])))
        locks.append((f, _hash(matrices), geometry))
    if profiles is not None:
        locks.append(_pose_locks(scene, rig, *profiles))
    scene.frame_set(frame, subframe=subframe)
    if bpy.app.autoexec_fail:
        raise ValueError("disabled script dependency")
    return point, {"original_value": point.co.y, "key_count": count, "unchanged_sha256": signature,
                   "locked_frames_checked": spec["lock_frames"], "locked_geometry_sha256": _hash(locks)}


def _new(path, suffix):
    if path.suffix.lower() != suffix or path.exists() or path.is_symlink() or not path.parent.is_dir():
        raise ValueError(f"expected a new {suffix} in an existing directory")


def run(blend, plan, report, index, out, motion_profile=None, surface_profile=None):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("use background mode with autoexec disabled")
    if blend.suffix.lower() != ".blend" or not blend.is_file() or blend.is_symlink():
        raise ValueError("expected a regular .blend input")
    _new(report, ".json")
    if (index is None) != (out is None):
        raise ValueError("provide both --candidate-index and --out, or neither to inspect")
    if out is not None:
        _new(out, ".blend")
    raw, spec_hash = read_input(plan)
    spec = validate_spec(raw)
    if (motion_profile is None) != (surface_profile is None):
        raise ValueError("provide both motion and surface profiles")
    profiles, sources = None, {blend: digest(blend), plan: spec_hash}
    if motion_profile is not None:
        motion, sources[motion_profile] = read_input(motion_profile)
        surface, sources[surface_profile] = read_input(surface_profile)
        validate_profiles(spec, motion, surface)
        profiles = (motion, surface)
    point, before = _inspect(blend, spec, profiles)
    receipt = dict(before, source_sha256=sources[blend], spec_sha256=spec_hash)

    def finish(candidate=None, saved_hash=None):
        if any(digest(path) != expected for path, expected in sources.items()):
            raise ValueError("source changed during audit")
        publish(report, out, encode(receipt), candidate, saved_hash)

    if out is None:
        return finish()
    choices = prepare_candidates(spec, before["original_value"])
    choice = next((item for item in choices if item["index"] == index), None)
    if not choice or choice["value"] == before["original_value"]:
        raise ValueError("expected an explicit, changed candidate")
    # Deliberately avoid FCurve.update(): it would move automatic handles
    # even though neither adjacent LINEAR interval uses them.
    point.co.y = choice["value"]
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        candidate = Path(folder) / "candidate.blend"
        if bpy.ops.wm.save_as_mainfile(
                filepath=str(candidate), relative_remap=False, copy=True) != {"FINISHED"}:
            raise ValueError("cannot save candidate")
        saved_hash = digest(candidate)
        _, after = _inspect(candidate, spec, profiles)
        if after["locked_geometry_sha256"] != before["locked_geometry_sha256"]:
            raise ValueError("locked bone pose changed or active contact/geometry moved")
        if after != dict(before, original_value=choice["value"]) or digest(candidate) != saved_hash:
            raise ValueError("reopened candidate failed the one-key or lock audit")
        receipt.update(candidate_sha256=saved_hash, value=after["original_value"], index=index,
                       changed_keys=1, unchanged_keys=before["key_count"] - 1)
        finish(candidate, saved_hash)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--spec", "--report"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--motion-profile", type=Path)
    parser.add_argument("--surface-profile", type=Path)
    parser.add_argument("--candidate-index", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    run(args.blend.absolute(), args.spec.absolute(), args.report.absolute(),
        args.candidate_index, args.out.absolute() if args.out else None,
        args.motion_profile.absolute() if args.motion_profile else None,
        args.surface_profile.absolute() if args.surface_profile else None)
