"""Guard a saved key repair under a narrow, synchronized rigid-motion model."""
import argparse
from dataclasses import dataclass
from fractions import Fraction
import math
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import blender_surface as skin
import keyed_sweep
from blender_motion import validate_spec as validate_motion
from blender_repair import _curves, _new, _scene
from repair_key import encode, publish, require
from repair_policy import LIMIT, validate_profiles, validate_spec
from repair_sweep import KEYED_SCOPE, RIGID_SCOPE
from rigid_sweep import assess
from run import read_input


# Metres per side. This is a model allowance, NOT an error theorem for Blender.
RESERVE = 2e-5


def _translation(obj):
    w = obj.matrix_world
    require(not obj.parent and all(w[i][j] == (i == j) for i in range(3) for j in range(3))
            and all(abs(x) <= 10 for x in w.translation), "expected unparented translation-only objects")
    return tuple(w.translation)


def _tracks(rig, pose, cuts, keyed):
    """Keep the unwrapped, stored scalar angles. All moving channels share keys.

    In particular a Blender LINEAR FCurve can snap to a nearby key. An
    unsynchronized snap could put two bones at different path parameters.
    Never use Blender's evaluated midpoints as the ideal interpolant.
    """
    location = [list(pose.location) for _ in cuts]
    angles = [0.] * len(cuts)
    axis = None
    if pose.rotation_mode == "XYZ":
        rotation = tuple(pose.rotation_euler)
    else:
        require(pose.rotation_mode == "QUATERNION" and tuple(pose.rotation_quaternion) == (1, 0, 0, 0),
                "expected identity quaternion or XYZ rotation")
        rotation = (0, 0, 0)
    for curve in rig.animation_data.action.fcurves:
        is_angle = curve.data_path == pose.path_from_id("rotation_euler")
        if not is_angle and curve.data_path != pose.path_from_id("location"):
            continue
        keys = {p.co.x: p.co.y for p in curve.keyframe_points}
        if keyed:
            require(curve.extrapolation == "CONSTANT" and all(not (t * 256 % 1) for t in keys)
                    and all(t in keys for t in cuts), "expected synchronized dyadic keys on each region channel")
        else:
            require(curve.extrapolation == "CONSTANT" and all(t.is_integer() for t in keys)
                    and all(t in keys for t in cuts), "expected synchronized integer keys on each region channel")
        values = [keys[t] for t in cuts]
        j = curve.array_index
        if is_angle:
            require(axis is None and pose.rotation_mode == "XYZ", "expected one Euler axis")
            axis, angles = j, values
        else:
            for p, v in zip(location, values):
                p[j] = v
        # The RNA interpolation label alone does not expose discrete/int flags.
        for t, end, a, b in zip(cuts, cuts[1:], values, values[1:]):
            require(all(abs(curve.evaluate(t + u*(end-t)) - ((1-u)*a + u*b)) <= 1e-6
                        for u in (0., .25, .5, .75, 1.)), "nonlinear or quantized channel")
    require(all(v == 0 for i, v in enumerate(rotation) if i != axis)
            and all(abs(x) <= 1 for p in location for x in p)
            and all(abs(a) <= 2*LIMIT["rotation_euler"] for a in angles),
            "expected one rotation axis, bounded angle and translation")
    return axis or 0, angles, location


def _transform(rows, vector):
    return tuple(sum(x*y for x, y in zip(row, vector)) for row in rows)


def _rotation(a, b, u):
    # Exact dyadic phase. Evaluate both Taylor polynomials through degree
    # 40 (sine has zero coefficient there), without a platform libm accuracy
    # assumption. |phase| < 6.3: each remainder <= 6.3**41 / 41! < 2e-17.
    phase = Fraction(a) + Fraction(u) * (Fraction(b) - Fraction(a))
    if not phase:
        return 1., 0.
    c, s = Fraction(1), phase
    cosine, sine = c, s
    square = -phase * phase
    for n in range(2, 41, 2):
        c *= square / (n * (n-1))
        cosine += c
        if n < 40:
            s *= square / (n * (n+1))
            sine += s
    return float(cosine), float(sine)


@dataclass
class _Region:
    name: str
    basis: tuple
    axis: int
    angles: list
    centres: list
    offsets: dict
    radius: float
    ids: list
    topology: str

    def probe(self, t, obj, graph, geometry_hash):
        i = min(math.floor(t), len(self.angles) - 2)
        u = t - i
        centre = [(1-u)*a + u*b for a, b in zip(self.centres[i], self.centres[i+1])]
        c, s = _rotation(self.angles[i], self.angles[i+1], u)
        j, k = (self.axis + 1) % 3, (self.axis + 2) % 3
        # The model starts with stored binary32 data. With the limits below,
        # the remaining signed permutations, offsets and planar rotation use
        # binary64 on values < 100 in magnitude, far below the 20 µm reserve.
        predicted = []
        actual = {}
        evaluated = obj.evaluated_get(graph)
        world = evaluated.matrix_world
        for v, p in self.offsets.items():
            rotated = list(p)
            rotated[j], rotated[k] = c*p[j] - s*p[k], s*p[j] + c*p[k]
            predicted.append(tuple(a + x for a, x in zip(centre, _transform(self.basis, rotated))))
            actual[v] = tuple(world @ evaluated.data.vertices[v].co)
        # Bind the ID-wise comparison to exactly the #35 triangles from to_mesh.
        require(skin._hash([[actual[v] for v in tri] for _, tri in self.ids]) == geometry_hash,
                "unexpected native vertex order or differing evaluated geometry")
        errors = [math.dist(a, b) for a, b in zip(predicted, actual.values())]
        require(all(e <= RESERVE / 2 for e in errors), "native probe disagrees with rigid model")
        return predicted, max(errors)


def _model(rig, region, selection, cuts, keyed):
    obj, layout, (slot, faces, _, vertices) = selection
    require(len(obj.modifiers) == 1 and obj.data.shape_keys is None, "expected one unmasked skin")
    mod = obj.modifiers[0]
    require(mod.type == "ARMATURE" and mod.object == rig and mod.use_vertex_groups
            and not (mod.use_multi_modifier or mod.use_bone_envelopes or mod.vertex_group
                     or mod.use_deform_preserve_volume), "expected one plain vertex-group armature")
    ids = [(i, layout[1][i][1]) for i in sorted(faces)]
    require(len(ids) <= 512 and all(len(tri) == 3 for _, tri in ids),
            "expected at most 512 explicit triangles per region")
    groups = set()
    for v in vertices:
        memberships = obj.data.vertices[v].groups
        require(len(memberships) == 1 and memberships[0].weight == 1, "expected one full weight per vertex")
        groups.add(memberships[0].group)
    require(len(groups) == 1 and min(groups) < len(obj.vertex_groups), "expected one bone per region")
    pose = rig.pose.bones.get(obj.vertex_groups[min(groups)].name)
    require(pose and not pose.parent and not pose.constraints and not pose.is_in_ik_chain
            and tuple(pose.scale) == (1, 1, 1) and pose.bone.bbone_segments == 1
            and pose.bone.use_deform and not pose.bone.use_envelope_multiply
            and pose.bone.use_local_location, "expected unconstrained rigid root bone")
    # Signed permutations make the transpose the exact inverse, avoiding
    # assumptions about a stored rest basis being normalized or shear-free.
    rest = pose.bone.matrix_local
    basis = tuple(tuple(row) for row in rest.to_3x3())
    inverse = tuple(zip(*basis))
    require(all(sorted(map(abs, row)) == [0, 0, 1] for row in (*basis, *inverse))
            and rest.to_3x3().determinant() == 1, "expected an axis-aligned bone rest basis")
    pivot = [a + x for a, x in zip(_translation(rig), rest.translation)]
    offset = _translation(obj)
    points = {}
    for v in sorted(vertices):
        p = obj.data.vertices[v].co
        require(all(abs(x) <= 10 for x in p) and all(abs(x) <= 10 for x in pivot), "coordinates out of bounds")
        points[v] = _transform(inverse, [x + d - a for x, d, a in zip(p, offset, pivot)])
    # Full pivot distance bounds the perpendicular radius. At this coordinate
    # scale, one extra micrometre greatly exceeds binary64 roundoff here.
    radius = max(math.hypot(*p) for p in points.values()) + 1e-6
    require(radius <= 10, "rotation radius out of bounds")
    axis, angles, locations = _tracks(rig, pose, cuts, keyed)
    centres = [[a + x for a, x in zip(pivot, _transform(basis, loc))] for loc in locations]
    return _Region(pose.name, basis, axis, angles, centres, points, radius, ids, skin._hash([region, slot, ids]))


def _read_edit(blend, plan):
    _, rig, pose, axis, _ = _scene(blend, plan)
    key, _, _ = _curves(rig, plan, (pose.path_from_id(plan["channel"]), axis))
    return rig, key


def _audit(blend, plan, regions, cuts, prepared=None):
    require(bpy.app.version_string == "4.3.2" and -1024 <= cuts[0] < cuts[-1] <= 1024,
            "expected Blender 4.3.2 with dyadic probes in +/-1024 frames")
    keyed = prepared is not None
    if keyed:
        require(keyed_sweep.can_bound(cuts), "expected synchronized key times on the 1/256 frame lattice")
    rig, key = prepared if keyed else _read_edit(blend, plan)
    require(key.co.y in plan["values"], "not a requested candidate")
    selections = []
    for region in regions:
        obj = bpy.context.view_layer.objects.get(region["object"])
        skin._check_object(obj)
        layout = skin._layout(obj.data)
        skin._check_faces(layout)
        selections.append((obj, layout, skin._binding(obj, region, layout)))
    left, right = selections
    require(left[0] != right[0] or left[2][3].isdisjoint(right[2][3]), "regions share vertices")
    models = [_model(rig, region, selection, cuts, keyed) for region, selection in zip(regions, selections)]
    topology = [m.topology for m in models]
    radii = [m.radius for m in models]
    angles = list(zip(*(m.angles for m in models)))
    bones = [m.name for m in models]
    require(plan["bone"] in bones and bones[0] != bones[1], "edit must affect one of two distinct region bones")
    max_error = 0.
    sample_error = None

    def probe(frame):
        nonlocal max_error
        row = skin._sample(bpy.context, frame, regions, selections)
        require(not bpy.app.autoexec_fail and row["evaluated_frame"] == frame
                and list(row["topology_sha256"]) == topology, "unexpected time or topology")
        require(row["surface"]["status"] != "UNKNOWN", "native " + row["surface"]["reason"])
        graph = bpy.context.evaluated_depsgraph_get()
        result = []
        progress = keyed_sweep.progress(cuts, frame) if keyed else frame - cuts[0]
        for model, (obj, _, _), signature in zip(models, selections, row["geometry_sha256"]):
            points, error = model.probe(progress, obj, graph, signature)
            max_error = max(max_error, error)
            result.append(points)
        return (*result, row if row["surface"]["status"] == "FAIL" else None)

    def sample(frame):
        nonlocal sample_error
        try:
            return probe(frame)
        except ValueError as exc:
            sample_error = f"{exc} at frame {frame}"
            raise

    verdict = assess(cuts, radii, angles, sample, reserve_m=RESERVE, max_depth=12, max_probes=1025,
                     frame_ticks=4096 if keyed else None)
    if sample_error:
        verdict["reason"] = sample_error
    return dict(verdict, topology_sha256=topology, radii_m=radii, max_probe_error_m=max_error,
                bones=bones, angles_rad=angles)


def run(blend, spec, motion_profile, surface_profile, report, keyed=False):
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use background mode with autoexec disabled")
    require(blend.suffix.lower() == ".blend" and blend.is_file() and not blend.is_symlink(),
            "expected a regular .blend input")
    _new(report, ".json")
    sources = {blend: skin.digest(blend)}
    raw, sources[spec] = read_input(spec)
    motion, sources[motion_profile] = read_input(motion_profile)
    surface, sources[surface_profile] = read_input(surface_profile)
    plan = validate_spec(raw)
    validate_motion(motion)
    validate_profiles(plan, motion, surface)
    first, last, regions = motion["first"], motion["last"], surface["regions"]
    receipt = dict(schema="ark.rigid-sweep.v1", scope=RIGID_SCOPE, blender=bpy.app.version_string,
                   first=first, last=last, regions=regions, reserve_m=RESERVE, blend_sha256=sources[blend],
                   spec_sha256=sources[spec], motion_profile_sha256=sources[motion_profile],
                   surface_profile_sha256=sources[surface_profile])
    cuts = list(range(first, last+1))
    prepared = None
    if keyed:
        prepared = _read_edit(blend, plan)
        rig, _ = prepared
        cuts = keyed_sweep.from_action(rig.animation_data.action, first, last)["cuts"]
        require(keyed_sweep.events(cuts) <= set(surface["frames"]), "not all keyed probes were requested")
        receipt.update(schema="ark.keyed-sweep.v1", scope=KEYED_SCOPE, cuts=cuts)
    try:
        receipt.update(_audit(blend, plan, regions, cuts, prepared))
    except ValueError as exc:
        receipt.update(status="UNKNOWN", reason=str(exc), probes=0, intervals=0, leaves=[], witness=None,
                       min_margin_m=None, unresolved_interval=None, topology_sha256=None, radii_m=None,
                       max_probe_error_m=None, bones=None, angles_rad=None)
    require(all(skin.digest(p) == h for p, h in sources.items()), "source changed during evaluation")
    publish(report, None, encode(receipt), None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--spec", "--motion-profile", "--surface-profile", "--report"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--keyed", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    keyed = vars(args).pop("keyed")
    run(keyed=keyed, **{key: path.absolute() for key, path in vars(args).items()})
