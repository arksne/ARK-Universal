"""Try bounded alternatives for one existing key in a trusted Blender take."""
import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from . import keyed_sweep, repair_policy as policy, repair_support, repair_sweep, run, run_surface
    from .blender_surface import digest
else:
    import keyed_sweep
    import repair_policy as policy
    import repair_support
    import repair_sweep
    import run
    import run_surface
    from blender_surface import digest


SCOPE = ("One authored scalar key. Static support and linear endpoint proxies, "
         "two evaluated surface regions at named times. Not continuous mesh or artistic proof.")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(obj):
    # Same bytes as the two standalone checker reports.
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def blender(exe, script, *args):
    worker = Path(__file__).resolve().with_name(script)
    subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                    "--python-exit-code", "1", "-P", str(worker), "--", *map(str, args)],
                   check=True, timeout=180, stdout=sys.stderr)


def check_inspection(before, spec, source_hash, spec_hash):
    require(before.keys() == {"source_sha256", "spec_sha256", "key_count", "original_value",
                              "unchanged_sha256", "locked_frames_checked", "locked_geometry_sha256"}
            and before["source_sha256"] == source_hash and before["spec_sha256"] == spec_hash
            and type(before["key_count"]) is int and before["key_count"] >= 3
            and encode(before["locked_frames_checked"]) == encode(spec["lock_frames"])
            and all(re.fullmatch("[0-9a-f]{64}", before[k])
                    for k in ("unchanged_sha256", "locked_geometry_sha256")),
            "inconsistent source-key receipt")


def check_edit(before, edited, choice, candidate_hash):
    expected = dict(before, candidate_sha256=candidate_hash, index=choice["index"], value=choice["value"],
                    changed_keys=1, unchanged_keys=before["key_count"] - 1)
    # Compare serialized fields too: True must not masquerade as an index or key count.
    require(candidate_hash != before["source_sha256"] and encode(edited) == encode(expected),
            "incorrect candidate, key diff or locked geometry")


def same_surface_locks(before, after, locks):
    return len(before) == len(after) and all(
        a["frame"] == b["frame"] and a["evaluated_frame"] == b["evaluated_frame"]
        and a["topology_sha256"] == b["topology_sha256"]
        and (a["frame"] not in locks or a["geometry_sha256"] == b["geometry_sha256"])
        for a, b in zip(before, after))


@dataclass
class Measurement:
    clip: dict
    source: dict
    proxy: dict
    surface: dict
    receipt_sha256: str

    def evidence(self):
        # Preserve witnesses, stop reasons and COM measurements without repeating
        # large track arrays or excluded pairs for every trial.
        support = self.proxy["support"]
        collision = self.proxy["collision"]
        return {
            "motion_source_sha256": self.receipt_sha256,
            "clip_sha256": self.source["clip_sha256"],
            "proxy_sha256": hashlib.sha256(encode(self.proxy)).hexdigest(),
            "surface_sha256": hashlib.sha256(encode(self.surface)).hexdigest(),
            "proxy": {
                "status": self.proxy["status"], "comparison": self.proxy["comparison"],
                "interpolation": self.source["interpolation"],
                "max_chord_error_m": self.source["max_chord_error_m"],
                "support": {k: support[k] for k in ("status", "total_kg", "min_margin_m", "max_drift_m", "frames")},
                "collision": {k: collision[k] for k in ("status", "reason", "pair_count", "pairs_checked",
                                                        "min_sampled_clearance_m", "findings")},
            },
            "surface": self.surface,
        }


def check_motion(clip, clip_hash, source, hashes):
    frames = [f["frame"] for f in clip["frames"]]
    probes = source["probes"]
    errors = [p["error_m"] for p in probes]
    limit = source["chord_limit_m"]
    require(clip_hash == source["clip_sha256"] and source["blend_sha256"] == hashes["blend_sha256"]
            and source["spec_sha256"] == hashes["motion_profile_sha256"]
            and (source["first"], source["last"], source["fps"]) == (frames[0], frames[-1], clip["fps"])
            and [m["frame"] for m in source["midpoints"]] == [f + .5 for f in frames[:-1]]
            and [p["frame"] for p in probes] == [f + t for f in frames[:-1] for t in (.25, .5, .75)]
            and all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in [limit, *errors])
            and max(errors) == source["max_chord_error_m"]
            and source["interpolation"] == clip["collision_options"]["interpolation"]
            and (source["interpolation"] == "linear_world_endpoints") == (max(errors) <= limit),
            "inconsistent motion receipt")


def measure(args, blend, folder, hashes, baseline=None):
    """Fresh independent scene loads for the motion tracks and the evaluated skin."""
    blender(args.blender, "blender_motion.py", "--blend", blend, "--spec", args.motion_profile, "--out", folder)
    clip, clip_hash = run.read_input(folder / "clip.json")
    source, receipt_hash = run.read_input(folder / "source.json")
    check_motion(clip, clip_hash, source, hashes)
    proxy = run.analyze(clip)
    proxy["input_sha256"] = clip_hash
    if baseline is not None and source["interpolation"] == "linear_world_endpoints":
        # Native nonlinear motion changes the proxy profile. Keep its UNKNOWN
        # evidence, never relabel it linear to force a baseline comparison.
        run.compare(clip, proxy, baseline.clip, baseline.source["clip_sha256"])
    surface = run_surface.measure(args.blender, blend, args.surface_profile)
    require(surface["blend_sha256"] == hashes["blend_sha256"]
            and surface["profile_sha256"] == hashes["surface_profile_sha256"]
            and digest(blend) == hashes["blend_sha256"], "surface input changed")
    return Measurement(clip, source, proxy, surface, receipt_hash)


def invariants(before, after, spec, edit):
    """The standalone baseline comparison only locks contact anchors, not the whole plant."""
    frame_locks, bone_locks = spec["lock_frames"], before.clip["locked_bones"]
    a = before.clip["frames"] + before.source["midpoints"]
    b = after.clip["frames"] + after.source["midpoints"]
    require(len(a) == len(b) and all(i["frame"] == j["frame"] for i, j in zip(a, b))
            and all(before.source[k] == after.source[k] for k in
                    ("scene", "blender", "armature", "fps", "gravity_m_s2")), "motion coverage changed")
    locked = all((i["frame"] not in frame_locks or i == j)
                 and all(i["bones"][bone] == j["bones"][bone] for bone in bone_locks)
                 for i, j in zip(a, b))
    return {
        "unchanged_keys": edit["changed_keys"] == 1 and edit["unchanged_keys"] == edit["key_count"] - 1,
        "locks_ok": locked and same_surface_locks(before.surface["samples"], after.surface["samples"], frame_locks),
        "contacts_ok": all(i["contacts"] == j["contacts"] for i, j in zip(a, b)),
    }


def supplement_profiles(skin):
    """After the 1/16 preflight, fill every missing 1/64 on each interval."""
    times = skin["frames"]
    start, end = int(times[0]), int(times[-1])
    require(2 <= end - start <= 3, "unexpected supplement window")
    profiles = []
    for frame in range(start, end):
        missing = [frame + i/64 for i in range(1, 64) if frame + i/64 not in times]
        require(1 <= len(missing) <= 48, "unexpected supplement size")
        profiles.append(dict(skin, frames=missing))
    return profiles


def prepare_supplements(skin, root):
    groups = []
    for i, profile in enumerate(supplement_profiles(skin)):
        path = root / f"probes-{i}.json"
        data = encode(profile)
        with path.open("xb") as stream:
            stream.write(data)
        groups.append((path, profile, hashlib.sha256(data).hexdigest()))
    return groups


def check_supplements(exe, blend, primary, groups):
    results = []
    for path, profile, expected in groups:
        result = run_surface.measure(exe, blend, path)
        run_surface.check_receipt(result, profile, primary["blend_sha256"], expected)
        require(all(result[k] == primary[k] for k in ("scene", "blender", "fps", "regions"))
                and result["samples"][0]["topology_sha256"] == primary["samples"][0]["topology_sha256"],
                "supplementary scene or triangle identities changed")
        results.append(result)
    return results


def supplements_pass(results, groups):
    return len(results) == len(groups) > 0 and all(row["status"] == "PASS" for row in results)


def check_rigid(exe, blend, controls, receipt, hashes, measurement, spec, cuts=None):
    """A separate fresh Blender process, always bound to this exact edited copy."""
    extra = ["--keyed"] if cuts is not None else []
    blender(exe, "blender_rigid_sweep.py", "--blend", blend, *controls, *extra, "--report", receipt)
    result, _ = run.read_input(receipt)
    require(digest(blend) == hashes["blend_sha256"], "candidate changed during rigid sweep")
    repair_sweep.check_receipt(result, hashes, measurement.surface,
                               measurement.source["first"], measurement.source["last"], spec, cuts=cuts)
    return result


def check_support(exe, blend, controls, receipt, hashes, measurement, spec, ordinate,
                  motion, cuts, keyed, rigid=None):
    """Fresh load; use the integer clip as an independent source of contact anchors."""
    blender(exe, "blender_support_sweep.py", "--blend", blend, *controls, "--report", receipt)
    result, _ = run.read_input(receipt)
    require(digest(blend) == hashes["blend_sha256"], "scene changed during support sweep")
    repair_support.check_receipt(result, hashes, motion, cuts, measurement.clip["frames"],
                                 keyed["keyed_support"], measurement.source["blender"], spec, ordinate, rigid)
    return result


def discover_keys(args, blend, receipt, hashes, motion, skin):
    """Read knots and measured support from the exact saved action before gating."""
    blender(args.blender, "blender_keyed.py", "--blend", blend, "--spec", args.spec,
            "--motion-profile", args.motion_profile, "--surface-profile", args.surface_profile,
            "--report", receipt)
    result, sha = run.read_input(receipt)
    require(type(result) is dict and result.keys() == {"schedule", "frames"}
            and digest(blend) == hashes["blend_sha256"], "key discovery receipt or source changed")
    schedule, rows = result["schedule"], result["frames"]
    keyed_sweep.check_schedule(schedule, hashes, motion["first"], motion["last"])
    profile, reason = keyed_sweep.profile(skin, schedule)
    if reason:
        require(rows == [], "unexpected measurements for an unsupported key grid")
        return schedule, None, reason, None
    support = keyed_sweep.support(rows, profile["frames"], motion)
    return schedule, profile, None, dict(keyed_measurement_sha256=sha, keyed_support=support)


def bind_keys(schedule, measurement, inspection, keyed):
    require(schedule["unchanged_sha256"] == inspection["unchanged_sha256"]
            and schedule["key_count"] == inspection["key_count"]
            and schedule["blender"] == measurement.surface["blender"]
            and schedule["blend_sha256"] == measurement.surface["blend_sha256"],
            "key schedule does not match the inspected action")
    # Compare every integer support row to the independent proxy worker.
    rows = {row["frame"]: row for row in keyed["keyed_support"]["frames"]}
    keyed_sweep.require_exact(measurement.surface, rows)
    require(all(rows[row["frame"]] == row for row in measurement.proxy["support"]["frames"]),
            "keyed support changed at an existing sample")
    keyed["keyed_crossings"] = keyed_sweep.crossings(measurement.surface, schedule)
    return keyed


def keyed_trial(context, blend, receipt, measurement, edit):
    args, hashes, motion, requested, baseline = context
    bound = dict(hashes, blend_sha256=edit["candidate_sha256"])
    schedule, _, reason, keyed = discover_keys(args, blend, receipt, bound, motion, requested)
    require(not reason and encode(schedule) == encode(dict(baseline, blend_sha256=edit["candidate_sha256"])),
            "candidate action or keyed schedule changed")
    return bind_keys(schedule, measurement, edit, keyed)


def publish(report, out, data, winner, winner_hash):
    """Link complete files exclusively; the JSON receipt is the last commit marker."""
    with tempfile.TemporaryDirectory(prefix="ark-receipt-", dir=report.parent) as folder:
        staged = Path(folder) / "receipt.json"
        staged.write_bytes(data)
        if winner is not None:
            require(winner.is_file() and not winner.is_symlink() and digest(winner) == winner_hash,
                    "selected file changed before publication")
            os.link(winner, out)
        try:
            os.link(staged, report)
        except OSError:
            if winner is not None and not out.is_symlink() and out.samefile(winner):
                out.unlink()  # only our newly created link
            raise


def search(args, root):
    raw, spec_hash = run.read_input(args.spec)
    motion, motion_hash = run.read_input(args.motion_profile)
    skin, skin_hash = run.read_input(args.surface_profile)
    spec = policy.validate_spec(raw)
    policy.validate_profiles(spec, motion, skin)
    original = digest(args.blend)
    requested = args.surface_profile, skin_hash
    context = cuts = None
    support_mode = args.require_support_sweep
    keyed_mode = args.require_keyed_sweep or support_mode
    guarded = args.require_rigid_sweep or keyed_mode
    if keyed_mode:
        schema, scope = ("ark.motion-repair.support.v1", repair_support.SUPPORT_SCOPE) if support_mode else (
            "ark.motion-repair.keyed.v1", repair_sweep.KEYED_SCOPE)
        required = {"keyed_sweep_required": True}
        if support_mode:
            required["support_sweep_required"] = True
        user_hashes = dict(blend_sha256=original, motion_profile_sha256=motion_hash,
                           surface_profile_sha256=skin_hash, spec_sha256=spec_hash)
        schedule, effective, reason, keyed = discover_keys(
            args, args.blend, root / "schedule.json", user_hashes, motion, skin)
        context = args, user_hashes, motion, skin, schedule
        cuts = schedule["cuts"]
        if reason:
            for path, expected in ((args.spec, spec_hash), (args.blend, original),
                                   (args.motion_profile, motion_hash), requested):
                require(not path.is_symlink() and digest(path) == expected, "input changed during discovery")
            return {
                "schema": schema, "scope": SCOPE + " " + scope,
                **user_hashes, "spec": spec, "baseline": None, "candidates": [],
                "status": "UNKNOWN", "reason": reason, "selected_index": None, "output_sha256": None,
                "rechecked": False, "coverage": {**required, "keyed_schedule": schedule,
                                                "keyed_profile": None, "keyed_profile_sha256": None},
            }, None
        # Retain all requested times; both the native pose locks and the
        # independent surface audit now see the same augmented profile.
        skin = effective
        path = root / "keyed-profile.json"
        with path.open("xb") as stream:
            stream.write(encode(skin))
        skin_hash = digest(path)
        args = argparse.Namespace(**dict(vars(args), surface_profile=path))
    hashes = dict(blend_sha256=original, motion_profile_sha256=motion_hash, surface_profile_sha256=skin_hash)
    controls = ["--spec", args.spec, "--motion-profile", args.motion_profile,
                "--surface-profile", args.surface_profile]
    common = ["--blend", args.blend, *controls]
    inspection = root / "before.json"
    blender(args.blender, "blender_repair.py", *common, "--report", inspection)
    before, _ = run.read_input(inspection)
    check_inspection(before, spec, original, spec_hash)
    choices = policy.prepare_candidates(spec, before["original_value"])
    base = measure(args, args.blend, root / "baseline", hashes)
    excluded = {tuple(row["pair"]) for row in base.proxy["collision"]["excluded_pairs"]}
    target = spec["bone"]
    require(base.source["armature"] == spec["rig"] and any(
        c["bone"] != target and tuple(sorted((target, c["bone"]))) not in excluded
        for c in base.clip["capsules"]), "target has no eligible capsule pair")
    eligible = policy.baseline_eligible(base.proxy, base.surface, source=base.source, surface_profile=skin, **hashes)
    report = {
        "schema": "ark.motion-repair.v1", "scope": SCOPE, **hashes,
        "spec": spec, "spec_sha256": spec_hash, "baseline": {**base.evidence(), "worker": before},
        "coverage": {"proxy_profile": base.proxy["profile"], "excluded_pairs": base.proxy["collision"]["excluded_pairs"],
                     "unweighted_bones": base.proxy["support"]["ignored_bones"],
                     "uncapsuled_bones": base.proxy["collision"]["ignored_bones"]},
        "status": "FAIL", "reason": "no_passing_candidate", "candidates": [],
        "selected_index": None, "output_sha256": None, "rechecked": False,
    }
    if args.require_rigid_sweep:
        report.update(schema="ark.motion-repair.rigid.v1", scope=SCOPE + " " + repair_sweep.RIGID_SCOPE)
        report["coverage"]["rigid_sweep_required"] = True
    baseline_support = "PASS"
    baseline_reason = "baseline_keyed_support"
    if context:
        report.update(schema=schema, scope=SCOPE + " " + scope, surface_profile_sha256=requested[1])
        report["coverage"].update(**required, keyed_schedule=schedule,
                                  keyed_profile=skin, keyed_profile_sha256=skin_hash)
        report["baseline"].update(bind_keys(schedule, base, before, keyed))
        baseline_support = keyed["keyed_support"]["status"]
    if support_mode:
        source_bound = None
        if baseline_support == "PASS":
            source_bound = check_support(args.blender, args.blend, controls, root / "support-source.json",
                                         dict(hashes, spec_sha256=spec_hash), base, spec, before["original_value"],
                                         motion, cuts, keyed)
            baseline_support, baseline_reason = source_bound["status"], "baseline_support_sweep"
        report["baseline"]["support_sweep"] = source_bound
    winning_support = None
    winner = winning_measurement = winning_extra = winning_sweep = winning_keyed = winning_edit = None
    if baseline_support != "PASS":
        report.update(status=baseline_support, reason=baseline_reason)
    elif not eligible:
        report.update(status="NOT_APPLICABLE", reason="baseline_requires_clear_proxy_and_known_surface_crossing")
    else:
        groups = prepare_supplements(skin, root)
        report["coverage"]["supplementary_profiles"] = [
            {"profile": profile, "profile_sha256": sha} for _, profile, sha in groups]
        for choice in choices:
            idx = choice["index"]
            candidate, receipt = root / f"trial-{idx}.blend", root / f"edit-{idx}.json"
            blender(args.blender, "blender_repair.py", *common, "--candidate-index", idx,
                    "--out", candidate, "--report", receipt)
            edit, _ = run.read_input(receipt)
            candidate_hash = digest(candidate)
            check_edit(before, edit, choice, candidate_hash)
            bound = dict(hashes, blend_sha256=candidate_hash)
            current = measure(args, candidate, root / f"motion-{idx}", bound, base)
            checks = invariants(base, current, spec, edit)
            primary_passed = policy.candidate_passes(
                current.proxy, current.surface, source=current.source, surface_profile=skin,
                baseline_sha256=base.source["clip_sha256"], **bound, **checks)
            evidence = {}
            if context:
                evidence = keyed_trial(context, candidate, root / f"keyed-{idx}.json", current, edit)
                if evidence["keyed_support"]["status"] != "PASS":
                    if evidence["keyed_support"]["status"] == "UNKNOWN" and winner is None:
                        report.update(status="UNKNOWN", reason="keyed_support_inconclusive")
                    primary_passed = False
            extra = check_supplements(args.blender, candidate, current.surface, groups) if primary_passed else []
            passed = primary_passed and supplements_pass(extra, groups)
            trial = {**choice, **current.evidence(), **evidence, "worker": edit, "checks": checks,
                     "primary_passed": primary_passed, "supplements": extra}
            sweep = None
            if guarded:
                if passed:
                    tested = dict(spec, values=[choice["value"]]) if context else spec
                    sweep = check_rigid(args.blender, candidate, controls, root / f"rigid-{idx}.json",
                                        dict(bound, spec_sha256=spec_hash), current, tested, cuts)
                    passed = sweep["status"] == "PASS"
                    if sweep["status"] == "UNKNOWN" and winner is None:
                        report.update(status="UNKNOWN", reason="rigid_sweep_inconclusive")
                trial["rigid_sweep"] = sweep  # null: an earlier gate already failed
            support = None
            if support_mode:
                if passed:
                    support = check_support(args.blender, candidate, controls, root / f"support-{idx}.json",
                                            dict(bound, spec_sha256=spec_hash), current, spec, choice["value"],
                                            motion, cuts, evidence, sweep)
                    passed = support["status"] == "PASS"
                    if support["status"] == "UNKNOWN" and winner is None:
                        report.update(status="UNKNOWN", reason="support_sweep_inconclusive")
                trial["support_sweep"] = support
            report["candidates"].append(dict(trial, passed=passed))
            if passed and winner is None:  # sorted by raw stored difference, then original index
                winner, winning_measurement, winning_extra, winning_sweep = candidate, current, extra, sweep
                winning_keyed, winning_edit = evidence, edit
                winning_support = support
                report.update(status="PASS", reason="minimum_passing_change",
                              selected_index=idx, output_sha256=candidate_hash)
            else:
                candidate.unlink()  # private scratch; never retain rejected or superseded copies
    if winner is not None:
        final_inspection = root / "reopened.json"
        blender(args.blender, "blender_repair.py", "--blend", winner, *controls, "--report", final_inspection)
        inspected, _ = run.read_input(final_inspection)
        expected = dict(before, source_sha256=report["output_sha256"],
                        original_value=spec["values"][report["selected_index"]])
        require(encode(inspected) == encode(expected), "key or lock evidence changed on independent replay")
        verified = measure(args, winner, root / "recheck", dict(hashes, blend_sha256=report["output_sha256"]), base)
        rechecked_extra = check_supplements(args.blender, winner, verified.surface, groups)
        require(verified == winning_measurement and rechecked_extra == winning_extra
                and supplements_pass(rechecked_extra, groups), "selected measurements changed on independent replay")
        if context:
            fresh = keyed_trial(context, winner, root / "keyed-recheck.json", verified, winning_edit)
            require(encode(fresh) == encode(winning_keyed), "winner keyed measurements changed on replay")
        if guarded:
            tested = dict(spec, values=[winning_edit["value"]]) if context else spec
            rechecked = check_rigid(args.blender, winner, controls, root / "rigid-replay.json",
                                    dict(hashes, blend_sha256=report["output_sha256"], spec_sha256=spec_hash),
                                    verified, tested, cuts)
            require(rechecked["status"] == "PASS" and encode(rechecked) == encode(winning_sweep),
                    "rigid sweep changed on independent replay")
        if support_mode:
            replay = check_support(args.blender, winner, controls, root / "support-replay.json",
                                   dict(hashes, blend_sha256=report["output_sha256"], spec_sha256=spec_hash),
                                   verified, spec, winning_edit["value"], motion, cuts, fresh, rechecked)
            require(replay["status"] == "PASS" and encode(replay) == encode(winning_support),
                    "support sweep changed on independent replay")
        report["rechecked"] = True
    for path, expected in ((args.spec, spec_hash), (args.blend, original),
                           (args.motion_profile, motion_hash), (args.surface_profile, skin_hash), requested):
        require(path.is_file() and not path.is_symlink() and digest(path) == expected, "input changed during repair")
    return report, winner


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("--blend", "--motion-profile", "--surface-profile", "--spec", "--report", "--out"):
        parser.add_argument(flag, type=lambda name: Path(name).absolute(), required=True)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--require-rigid-sweep", action="store_true",
                      help="require a between-probe bound for two rigid skin regions on integer keys")
    mode.add_argument("--require-keyed-sweep", action="store_true",
                      help="also check actual motion keys, adjacent midpoints and supported dyadic paths")
    mode.add_argument("--require-support-sweep", action="store_true",
                      help="require keyed sweep plus between-probe bounds on static COM and planted markers")
    args = parser.parse_args(argv)
    try:
        require(args.blend.suffix.lower() == ".blend" and args.blend.is_file() and not args.blend.is_symlink(),
                "expected a regular, trusted .blend")
        for path, suffix in ((args.out, ".blend"), (args.report, ".json")):
            require(path.suffix.lower() == suffix and path.parent.is_dir() and not path.exists()
                    and not path.is_symlink(), f"expected a new {suffix} in an existing directory")
        with tempfile.TemporaryDirectory(prefix="ark-key-", dir=args.out.parent) as folder:
            report, winner = search(args, Path(folder))
            data = encode(report)
            require(len(data) <= run.MAX_BYTES, "repair report exceeds 16 MiB")
            publish(args.report, args.out, data, winner, report["output_sha256"])
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError,
            RecursionError, subprocess.SubprocessError) as exc:
        print(f"motion repair: {exc}", file=sys.stderr)
        return 2
    summary = {k: report[k] for k in ("status", "reason", "selected_index", "output_sha256", "scope")}
    summary["baseline_crossings"] = None if report["baseline"] is None else sum(
        s["surface"]["status"] == "FAIL" for s in report["baseline"]["surface"]["samples"])
    keyed_mode = args.require_keyed_sweep or args.require_support_sweep
    if args.require_support_sweep:
        summary["support_sweep_required"] = True
    if keyed_mode:
        summary["keyed_sweep_required"] = True
    if args.require_rigid_sweep:
        summary["rigid_sweep_required"] = True
    if report["selected_index"] is not None:
        selected = next(c for c in report["candidates"] if c["index"] == report["selected_index"])
        summary.update(value=selected["value"], min_margin_m=selected["proxy"]["support"]["min_margin_m"])
        if keyed_mode:
            summary["keyed_support_min_margin_m"] = selected["keyed_support"]["min_margin_m"]
        if args.require_rigid_sweep or keyed_mode:
            summary["rigid_min_margin_m"] = selected["rigid_sweep"]["min_margin_m"]
        if args.require_support_sweep:
            summary["support_min_margin_bound_m"] = selected["support_sweep"]["min_margin_m"]
            summary["support_max_drift_bound_m"] = selected["support_sweep"]["max_drift_m"]
    print(json.dumps({**summary, "report_sha256": hashlib.sha256(data).hexdigest()}))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
