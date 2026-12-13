"""Collect native Blender support observations. Never edit an action or save the scene.

First pass discovers all knots and measures the fixed and adaptive probes.
Replay takes just the observation times; neither pass returns a verdict.
"""
import argparse
import math
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_motion import digest, sample
from blender_repair import _new
from blender_rigid_sweep import _tracks, _translation
from blender_support_sweep import _root
from repair_key import publish, require
from run import read_input
import support_window
from support_audit import MAX_TIMES, encode, exact_time, schedule, sweep, validate_motion


def _open(blend, motion, contributors):
    require(bpy.ops.wm.open_mainfile(filepath=str(blend), load_ui=False, use_scripts=False) == {"FINISHED"},
            "could not reopen saved scene")
    require(Path(bpy.data.filepath).samefile(blend), "unexpected Blender input file")
    scene = bpy.context.scene
    render = scene.render
    require(not bpy.app.autoexec_fail and not bpy.data.libraries and not bpy.utils.blend_paths()
            and len(bpy.data.scenes) == 1 and scene.unit_settings.system == "METRIC"
            and scene.unit_settings.scale_length == 1 and render.fps_base == 1 and 1 <= render.fps <= 1000
            and render.frame_map_new == render.frame_map_old
            and scene.frame_start <= motion["first"] < motion["last"] <= scene.frame_end,
            "expected one self-contained Metric scene at integer FPS, unmapped time and in-range frames")
    require(scene.use_gravity and not scene.gravity.x and not scene.gravity.y and scene.gravity.z < 0,
            "expected negative Z gravity")
    rig = bpy.context.view_layer.objects.get(motion["armature"])
    require(rig and rig.type == "ARMATURE" and rig.mode == "OBJECT" and rig.visible_get()
            and rig.data.pose_position == "POSE" and 1 <= len(rig.pose.bones) <= 512
            and all(name in rig.pose.bones for name in contributors),
            "expected a visible armature (Object Mode, Pose Position) with all profiled bones")
    # A timeline of just this action cannot describe other animated owners.
    for block in bpy.data.user_map():
        for node in (block, getattr(block, "node_tree", None)):
            data = getattr(node, "animation_data", None)
            if data:
                require(not data.drivers and not data.nla_tracks and not data.use_tweak_mode
                        and (node == rig or not data.action),
                        "drivers, NLA and additional animated owners are unsupported")
    action = rig.animation_data.action if rig.animation_data else None
    require(not action or not hasattr(action, "layers"), "expected legacy Blender action channels")
    return scene, rig, action


def _channels(action, first, last):
    """Read every in-window knot, not just those on mass and contact bones."""
    if not action:
        return []
    require(len(action.fcurves) <= 1536, "too many action channels")
    channels, seen, count = [], set(), 0
    for curve in action.fcurves:
        path, index = curve.data_path, curve.array_index
        keys = curve.keyframe_points
        count += len(keys)
        require((path, index) not in seen and path.strip() and len(path) <= 512 and 0 <= index < 4
                and keys and not curve.sampled_points and count <= 32768,
                "expected unique keyed action channels (32768 keys maximum)")
        seen.add((path, index))
        previous, times = -math.inf, []
        for point in keys:
            t, value = point.co
            require(-1e6 <= t <= 1e6 and t > previous and math.isfinite(value),
                    "expected increasing finite action keys")
            previous = t
            if first <= t <= last:
                times.append(t)
        if times:
            channels.append([path, index, times])
    return sorted(channels)


def _model_domain(scene, rig, action, contacts):
    """Narrower than the native diagnostic path. Edit locks do not mute evaluation."""
    require(bpy.app.version_string == "4.3.2", "expected Blender 4.3.2 for the support model")
    ad = rig.animation_data
    require(action and action.fcurves and action.users == 1 and len(bpy.data.actions) == 1
            and not action.use_cyclic and ad.action_influence == 1 and ad.action_blend_type == "REPLACE",
            "expected one unshared, non-cyclic action")
    require(all(abs(x) <= 10 for c in contacts for p in c["markers_local_m"] for x in p),
            "support model requires local markers within +/-10 m")
    require(all(not obj.constraints and not obj.rigid_body and not obj.is_instancer
                and obj.instance_type == "NONE" for obj in scene.objects),
            "unsupported object constraint, rigid body or instance")
    for bone in rig.pose.bones:
        for constraint in bone.constraints:
            require(constraint.type == "STRETCH_TO" and constraint.target == rig and constraint.is_valid,
                    "unsupported pose constraint")
            target = rig.pose.bones.get(constraint.subtarget)
            require(target and not target.constraints and not any(p.constraints for p in target.parent_recursive),
                    "unresolved or chained pose constraint")
    allowed = {bone.path_from_id(prop) for bone in rig.pose.bones
               for prop in (("location", "rotation_euler") if bone.rotation_mode == "XYZ" else ("location",))}
    for curve in action.fcurves:
        require(curve.data_path in allowed and curve.array_index < 3 and not curve.mute
                and curve.is_valid and not curve.modifiers and not (curve.group and curve.group.mute)
                and all(p.interpolation == "LINEAR" for p in curve.keyframe_points),
                "expected active LINEAR local channels without modifiers")


def _roots(rig, contributors, cuts):
    roots = {}
    for name in sorted(contributors):
        root = _root(rig, name, cuts)
        roots[name] = dict(basis=[list(row) for row in root.basis], centres=root.centres,
                           axis=root.axis, angles=root.angles, length=root.length)
    return roots


def _independent_tracks(rig, pose, cuts, *, window=None):
    """Preserve source scalar keys. Never treat a filtered-out FCurve as static."""
    locations = list(pose.location)
    axis, angles = None, 0.
    if pose.rotation_mode == "XYZ":
        rotation = tuple(pose.rotation_euler)
    else:
        require(pose.rotation_mode == "QUATERNION" and tuple(pose.rotation_quaternion) == (1, 0, 0, 0),
                "expected identity quaternion or XYZ rotation")
        rotation = (0, 0, 0)
    for curve in rig.animation_data.action.fcurves:
        angular = curve.data_path == pose.path_from_id("rotation_euler")
        if not angular and curve.data_path != pose.path_from_id("location"):
            continue
        # Inspect ALL raw points, not _channels' diagnostic in-window subset.
        # _model_domain already requires unmuted LINEAR keys and no modifiers.
        pairs = [list(p.co) for p in curve.keyframe_points]
        if window is None:
            require(curve.extrapolation == "CONSTANT" and pairs[0][0] == cuts[0] and pairs[-1][0] == cuts[-1],
                    "expected constant extrapolation and exact first/last source keys on the support window")
        else:
            require(curve.extrapolation == "CONSTANT" and pairs[0][0] <= cuts[0] and pairs[-1][0] >= cuts[-1],
                    "expected original scalar segments covering the requested interval")
        # The interpolation label alone cannot rule out integer/discrete flags.
        # Test each source segment, never a segment synthesized from the union.
        for (t, a), (end, b) in zip(pairs, pairs[1:]):
            us = (0., .25, .5, .75, 1.)
            values = [curve.evaluate(t + u*(end-t)) for u in us]
            require(values[0] == a and values[-1] == b
                    and all(abs(v - ((1-u)*a + u*b)) <= 1e-6 for u, v in zip(us, values))
                    and (a == b or min(values[1:-1]) != max(values[1:-1])),
                    "nonlinear, quantized or unresolved independent channel")
        if angular:
            require(axis is None and pose.rotation_mode == "XYZ", "expected one Euler axis")
            axis, angles = curve.array_index, pairs
        else:
            locations[curve.array_index] = pairs
    require(all(x == 0 for j, x in enumerate(rotation) if j != axis), "expected one rotation axis")
    return axis or 0, angles, locations


def _chains(rig, contributors, motion, cuts, channels, *, independent_keys=False, window=None):
    """Read every influencing joint, not just the profiled bones."""
    import support_chains

    shift = _translation(rig)
    names = set()
    for name in sorted(contributors):
        pose = rig.pose.bones[name]
        for _ in range(8):
            names.add(pose.name)
            require(len(names) <= 128, "more than 128 support chain joints")
            pose = pose.parent
            if not pose:
                break
        require(not pose, "expected at most eight joints per support path")

    rows = {}
    for name in sorted(names):
        pose = rig.pose.bones[name]
        bone, parent = pose.bone, pose.parent
        require(not pose.constraints and not pose.is_in_ik_chain and tuple(pose.scale) == (1, 1, 1)
                and bone.bbone_segments == 1 and not bone.bbone_custom_handle_start
                and not bone.bbone_custom_handle_end and not pose.bbone_custom_handle_start
                and not pose.bbone_custom_handle_end and bone.use_local_location
                and bone.inherit_scale == "FULL" and bone.use_inherit_rotation
                and bone.parent == (parent.bone if parent else None) and 0 < bone.length <= 10,
                "expected unconstrained rigid joints with full inheritance and no B-Bone handles")
        if independent_keys:
            axis, angles, locations = _independent_tracks(rig, pose, cuts, window=window)
        else:
            axis, angles, locations = _tracks(rig, pose, cuts, keyed=True)
        if parent:
            # Blender 4.3.2 armature.cc, BKE_bone_offset_matrix_get:
            # bone.matrix is parent-relative, not the armature-relative
            # matrix_local. Add the parent length in binary32 on a COPY.
            basis = bone.matrix
            offset = bone.head.copy()
            offset.y += parent.bone.length
        else:
            rest = bone.matrix_local
            basis = rest.to_3x3()
            offset = [a + b for a, b in zip(shift, rest.translation)]
        rows[name] = dict(parent=parent.name if parent else None, basis=[list(row) for row in basis],
                          offset=list(offset), axis=axis, angles=angles, locations=locations, length=bone.length)

    # Check the same numeric, topology and channel contract on discovery
    # and fresh replay. Unsupported chains retain the native diagnostics.
    if not independent_keys:
        support_chains.validate(rows, motion, cuts, channels)
    return rows


def _check_replay(times, fixed, model, *, earlier=0):
    require(type(times) is list and len(fixed) <= len(times) <= MAX_TIMES-earlier
            and all(exact_time(t) and fixed[0] <= t <= fixed[-1] for t in times)
            and all(a < b for a, b in zip(times, times[1:])) and set(fixed) <= set(times),
            "expected complete, sorted native replay times")
    extra = set(times) - set(fixed)
    require(not extra or (model and all(t * 4096 % 1 == 0 for t in extra)),
            "unexpected extra native replay times")


def run(blend, motion_profile, report, times=None, *, rigid_chains=False, independent_keys=False, window=None):
    require(type(rigid_chains) is type(independent_keys) is bool and not (rigid_chains and independent_keys),
            "choose one standalone support mode")
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use background mode with autoexec disabled")
    require(blend.suffix.lower() == ".blend" and blend.is_file() and not blend.is_symlink(),
            "expected a regular .blend file")
    _new(report, ".json")
    sources = {blend: digest(blend)}
    motion, sources[motion_profile] = read_input(motion_profile)
    validate_motion(motion)
    masses = sorted(item["bone"] for item in motion["mass_segments"])
    all_bones = set(masses) | {c["bone"] for c in motion["contacts"]}
    scene, rig, action = _open(blend, motion, all_bones)
    motion, window = support_window.select(motion, window, independent_keys=independent_keys)
    first, last, contacts = motion["first"], motion["last"], motion["contacts"]
    contributors = set(masses) | {c["bone"] for c in contacts}
    channels = (_channels(action, first, last) if window is None
                else _channels(action, -1_000_000, 1_000_000))
    cuts, fixed, reason = schedule(motion, channels, window=window)
    measured = {}

    def sample_at(t):
        if t not in measured:
            row = sample(scene, rig, masses, contacts, t)
            graph = bpy.context.evaluated_depsgraph_get()
            posed = rig.evaluated_get(graph)
            require(not bpy.app.autoexec_fail and graph.scene_eval.frame_current_final == t
                    and posed.is_evaluated and posed.original == rig,
                    "native support probe failed or changed time")
            measured[t] = row
        return measured[t]

    # These are not timeline observations. Both loads derive the dates
    # from the unmodified profile and read the original plants themselves.
    earlier = () if window is None else window.starts
    if window is not None:
        window = window.bind([sample_at(t) for t in earlier])
    model, compiled, near = None, None, []
    if reason is None:
        try:
            _model_domain(scene, rig, action, contacts)
            if independent_keys:
                import support_independent

                raw = _chains(rig, contributors, motion, cuts, channels, independent_keys=True, window=window)
                compiled = support_independent.validate(raw, motion, cuts, channels, window=window)
                model = raw
                near = list(compiled.near_key_times)
                fixed = sorted(fixed + near)
            else:
                model = (_chains(rig, contributors, motion, cuts, channels) if rigid_chains
                         else _roots(rig, contributors, cuts))
        except ValueError as exc:
            reason = str(exc)

    adaptive = []
    if times is not None:
        requested, sources[times] = read_input(times)
        _check_replay(requested, fixed, model, earlier=len(earlier))
    else:
        if compiled is not None:
            _, adaptive = support_independent.sweep(motion, compiled, sample_at, window=window)
        elif model is not None:
            _, adaptive = sweep(motion, model, cuts, sample_at, rigid_chains=rigid_chains)
        requested = sorted(set(fixed).union(adaptive))
    frames = [sample_at(t) for t in requested]
    require(set(measured) == set(requested).union(earlier) and len(measured) <= MAX_TIMES,
            "unexpected native probes")
    schema = "ark.support-native-chains.v1" if rigid_chains else "ark.support-native.v1"
    receipt = dict(schema=schema, blend_sha256=sources[blend],
                   motion_profile_sha256=sources[motion_profile], blender=bpy.app.version_string,
                   scene=scene.name, armature=rig.name, action=action.name if action else None,
                   fps=scene.render.fps, gravity_m_s2=list(scene.gravity), first=first, last=last,
                   channels=channels, cuts=cuts, model_reason=reason, frames=frames, adaptive=adaptive)
    if independent_keys:
        receipt.update(schema="ark.support-native-independent.v1", near_key_times=near)
    if window is not None:
        receipt.update(schema="ark.support-native-window.v1", profile_range=list(window.source),
                       anchor_rows=list(window.anchors))
    receipt["chains" if rigid_chains or independent_keys else "roots"] = model
    data = encode(receipt)
    require(all(p.is_file() and not p.is_symlink() and digest(p) == sha for p, sha in sources.items()),
            "source changed during native support audit")
    publish(report, None, data, None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--motion-profile", "--report"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--times", type=Path)
    parser.add_argument("--window", type=int, nargs=2, metavar=("FIRST", "LAST"))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rigid-chains", action="store_true")
    modes.add_argument("--independent-keys", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    rigid_chains = vars(args).pop("rigid_chains")
    independent_keys = vars(args).pop("independent_keys")
    run(rigid_chains=rigid_chains, independent_keys=independent_keys, window=vars(args).pop("window"),
        **{k: p.absolute() for k, p in vars(args).items() if p is not None})
