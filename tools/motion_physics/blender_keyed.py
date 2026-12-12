"""Read all in-window Action times and native support probes from a saved repair."""
import argparse
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_motion import sample, validate_spec as validate_motion
from blender_repair import _curves, _new, _scene
from blender_surface import digest
from keyed_sweep import from_action, profile
from repair_key import encode, publish, require
from repair_policy import validate_profiles, validate_spec
from run import read_input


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
    _, count, signature = _curves(rig, plan, (pose.path_from_id(plan["channel"]), axis))
    events = from_action(rig.animation_data.action, first, last)
    receipt = dict(schema="ark.keyed-schedule.v1", blender=bpy.app.version_string,
                   first=first, last=last, key_count=count, unchanged_sha256=signature,
                   blend_sha256=sources[blend], spec_sha256=sources[spec],
                   motion_profile_sha256=sources[motion_profile], surface_profile_sha256=sources[surface_profile],
                   **events)
    frames = []
    effective, _ = profile(skin, receipt)
    if effective is not None:
        masses = sorted(item["bone"] for item in motion["mass_segments"])
        for frame in effective["frames"]:
            row = sample(scene, rig, masses, motion["contacts"], frame)
            graph = bpy.context.evaluated_depsgraph_get()
            require(graph.scene_eval.frame_current_final == frame and not bpy.app.autoexec_fail,
                    "support probe time changed or evaluation failed")
            frames.append(row)
    require(all(digest(p) == h for p, h in sources.items()), "source changed during keyed checks")
    publish(report, None, encode({"schedule": receipt, "frames": frames}), None, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--spec", "--motion-profile", "--surface-profile", "--report"):
        parser.add_argument(flag, type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    run(**{key: path.absolute() for key, path in vars(args).items()})
