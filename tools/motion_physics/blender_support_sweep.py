"""Bound static support on the unwrapped rigid tracks of one saved Blender take."""
import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import keyed_sweep
from blender_motion import digest, sample, validate_spec as validate_motion
from blender_repair import _curves, _new, _scene
from blender_rigid_sweep import RESERVE, _rotation, _tracks, _transform, _translation
from repair_key import encode, publish, require
from repair_policy import validate_profiles, validate_spec
from repair_support import SUPPORT_SCOPE
from run import read_input
from support_sweep import assess


@dataclass
class _Root:
    basis: tuple
    centres: list
    axis: int
    angles: list
    length: float

    def pose(self, progress):
        i = min(int(progress), len(self.angles) - 2)
        u = progress - i
        head = [(1-u)*a + u*b for a, b in zip(self.centres[i], self.centres[i+1])]
        c, s = _rotation(self.angles[i], self.angles[i+1], u)
        j, k = (self.axis + 1) % 3, (self.axis + 2) % 3

        def world(point):
            rotated = list(point)
            rotated[j], rotated[k] = c*point[j] - s*point[k], s*point[j] + c*point[k]
            return [a + b for a, b in zip(head, _transform(self.basis, rotated))]

        return world


def _root(rig, name, cuts):
    pose = rig.pose.bones.get(name)
    require(pose and not pose.parent and not pose.constraints and not pose.is_in_ik_chain
            and tuple(pose.scale) == (1, 1, 1) and pose.bone.bbone_segments == 1
            and pose.bone.use_local_location and 0 < pose.bone.length <= 10,
            "expected an unconstrained rigid support root with local location and length in (0, 10] m")
    rest = pose.bone.matrix_local
    basis = tuple(tuple(row) for row in rest.to_3x3())
    require(all(sorted(map(abs, row)) == [0, 0, 1] for row in (*basis, *zip(*basis)))
            and rest.to_3x3().determinant() == 1, "expected an axis-aligned support rest basis")
    pivot = [a + b for a, b in zip(_translation(rig), rest.translation)]
    require(all(abs(x) <= 10 for x in pivot), "support pivot out of bounds")
    axis, angles, locations = _tracks(rig, pose, cuts, keyed=True)
    centres = [[a + b for a, b in zip(pivot, _transform(basis, loc))] for loc in locations]
    return _Root(basis, centres, axis, angles, pose.bone.length)


def _audit(scene, rig, motion, cuts):
    require(bpy.app.version_string == "4.3.2" and keyed_sweep.can_bound(cuts),
            "expected Blender 4.3.2 and synchronized 1/256-frame cuts in +/-1024 frames")
    require(scene.use_gravity and not scene.gravity.x and not scene.gravity.y and scene.gravity.z < 0,
            "expected negative Z gravity")
    masses, contacts = motion["mass_segments"], motion["contacts"]
    names = sorted(item["bone"] for item in masses)
    # A contact can become active later or share its bone with a mass.
    # Use the *full* schedule for every contributing channel, not just the edit.
    contributors = set(names) | {item["bone"] for item in contacts}
    roots = {name: _root(rig, name, cuts) for name in sorted(contributors)}
    tracks = {name: dict(axis=root.axis, angles_rad=root.angles, length_m=root.length)
              for name, root in roots.items()}

    def probe(frame):
        native = sample(scene, rig, names, contacts, frame)
        graph = bpy.context.evaluated_depsgraph_get()
        require(not bpy.app.autoexec_fail and graph.scene_eval.frame_current_final == frame,
                "native support probe failed or changed time")
        progress = keyed_sweep.progress(cuts, frame)
        world = {name: root.pose(progress) for name, root in roots.items()}
        # Head and tail are on local +Y. Do not round ideal marker offsets
        # through mathutils.Vector or use the sampled pose as the interpolant.
        bones = {name: {"head": world[name]((0, 0, 0)), "tail": world[name]((0, roots[name].length, 0))}
                 for name in names}
        active = {item["id"]: [world[item["bone"]](p) for p in item["markers_local_m"]]
                  for item in contacts if item["start"] <= frame <= item["end"]}
        return dict(frame=frame, bones=bones, contacts=active), native

    result = assess(cuts, masses, contacts, motion["support_options"], tracks, probe,
                    reserve_m=RESERVE, max_probes=1025, max_depth=12)
    require(result["probes"] > 0, result["reason"])
    return dict(result, tracks=tracks)


def run(blend, spec, motion_profile, surface_profile, report):
    require(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
            "use background mode with autoexec disabled")
    require(blend.suffix.lower() == ".blend" and blend.is_file() and not blend.is_symlink(),
            "expected a regular .blend file")
    _new(report, ".json")
    sources = {blend: digest(blend)}
    raw, sources[spec] = read_input(spec)
    motion, sources[motion_profile] = read_input(motion_profile)
    skin, sources[surface_profile] = read_input(surface_profile)
    plan = validate_spec(raw)
    validate_motion(motion)
    validate_profiles(plan, motion, skin)
    first, last = motion["first"], motion["last"]
    scene, rig, pose, axis, _ = _scene(blend, plan)
    _curves(rig, plan, (pose.path_from_id(plan["channel"]), axis))
    cuts = keyed_sweep.from_action(rig.animation_data.action, first, last)["cuts"]
    require(keyed_sweep.events(cuts) <= set(skin["frames"]), "not all keyed probes were requested")
    receipt = dict(schema="ark.support-sweep.v1", scope=SUPPORT_SCOPE, blender=bpy.app.version_string,
                   first=first, last=last, cuts=cuts, reserve_m=RESERVE,
                   blend_sha256=sources[blend], spec_sha256=sources[spec],
                   motion_profile_sha256=sources[motion_profile], surface_profile_sha256=sources[surface_profile])
    try:
        receipt.update(_audit(scene, rig, motion, cuts))
    except ValueError as exc:
        receipt.update(status="UNKNOWN", reason=str(exc), tracks=None, probes=0, intervals=0, leaves=[],
                       witness=None, min_margin_m=None, max_drift_m=None, max_probe_error_m=None,
                       unresolved_interval=None)
    require(all(not p.is_symlink() and digest(p) == h for p, h in sources.items()),
            "source changed during support sweep")
    publish(report, None, encode(receipt), None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--spec", "--motion-profile", "--surface-profile", "--report"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    run(**{key: path.absolute() for key, path in vars(args).items()})
