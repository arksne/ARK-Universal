"""Read-only support and plant audit for one trusted, saved Blender take."""
import argparse
from functools import partial
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

if __package__:
    from . import support_audit, support_independent, support_timeline, support_window
    from .blender_motion import digest
    from .repair_key import blender, publish
    from .run import read_input
    from .run_surface import require
else:
    import support_audit
    import support_independent
    import support_timeline
    import support_window
    from blender_motion import digest
    from repair_key import blender, publish
    from run import read_input
    from run_surface import require


SCOPE = ("Static COM over fixed declared contact anchors and 3D marker drift under a synchronized "
         "rigid-root model. Native poses measured only at the listed times. No dynamics, contact "
         "detection, collision, lock, continuous native playback or artistic approval.")
CHAIN_SCOPE = SCOPE.replace("rigid-root", "rigid-chain")
INDEPENDENT_SCOPE = CHAIN_SCOPE.replace(
    "a synchronized rigid-chain model", "an independent LINEAR-key rigid-chain model with a phase allowance")
FIELDS = {"schema", "blend_sha256", "motion_profile_sha256", "blender", "scene", "armature",
          "action", "fps", "gravity_m_s2", "first", "last", "channels", "cuts", "model_reason",
          "frames", "adaptive"}


encode = support_audit.encode


def _text(v):
    return type(v) is str and v.strip() and "\0" not in v


def _verify(receipt, motion, hashes, *, rigid_chains=False, independent_keys=False, window=None):
    """Reconstruct the probe order from the action, not from any asserted verdict."""
    r = receipt
    # The operator picks the model. A worker cannot switch the requested
    # scope, including on unsupported takes with no eligible model.
    key = "chains" if rigid_chains or independent_keys else "roots"
    schema = "ark.support-native-chains.v1" if rigid_chains else "ark.support-native.v1"
    fields = FIELDS | {key}
    if independent_keys:
        schema = "ark.support-native-independent.v1"
        fields.add("near_key_times")
    if window is not None:
        schema = "ark.support-native-window.v1"
        fields.update(("profile_range", "anchor_rows"))
    require(type(r) is dict and r.keys() == fields and r["schema"] == schema
            and all(r[k] == v for k, v in hashes.items())
            and type(r["first"]) is type(r["last"]) is int
            and all(r[k] == motion[k] for k in ("armature", "first", "last"))
            and _text(r["blender"]) and _text(r["scene"]) and (r["action"] is None or _text(r["action"]))
            and type(r["fps"]) is int and 1 <= r["fps"] <= 1000, "unexpected support receipt or input")
    earlier = 0
    if window is not None:
        require(independent_keys and encode(r["profile_range"]) == encode(list(window.source))
                and encode(r["anchor_rows"]) == encode(list(window.anchors)), "wrong support window or anchors")
        earlier = len(window.starts)
    gravity = r["gravity_m_s2"]
    require(type(gravity) is list and len(gravity) == 3 and gravity[:2] == [0, 0] and gravity[2] < 0
            and all(type(x) in (int, float) and math.isfinite(x) for x in gravity),
            "expected vertical gravity")
    cuts, fixed, timing = support_audit.schedule(motion, r["channels"], window=window)
    require(encode(cuts) == encode(r["cuts"]) and (r["action"] or not r["channels"]),
            "native key schedule changed")
    reason, model = r["model_reason"], r[key]
    require((timing is None or reason == timing) and
            ((_text(reason) and model is None)
             or (reason is None and r["blender"] == "4.3.2" and r["action"] and model)),
            "unsupported model, time domain or worker")
    near = []
    if independent_keys:
        if model is not None:
            compiled = support_independent.validate(model, motion, cuts, r["channels"], window=window)
            near = list(compiled.near_key_times)
        require(encode(near) == encode(r["near_key_times"]), "missing or unexpected near-key probes")
        fixed = sorted(fixed + near)
    elif model is not None:
        support_audit.check_channels(motion, model, cuts, r["channels"], rigid_chains=rigid_chains)
    rows, adaptive = r["frames"], r["adaptive"]
    require(type(rows) is list and 2 <= len(rows) <= support_audit.MAX_TIMES-earlier
            and type(adaptive) is list and len(adaptive) + len(near) + earlier <= 1025, "invalid observation count")
    times = [row["frame"] for row in rows]
    require(all(support_audit.exact_time(t) for t in times+adaptive)
            and times == sorted(set(fixed).union(adaptive))
            and (not independent_keys or (adaptive == sorted(set(adaptive))
                                          and all(t*4096 % 1 == 0 for t in adaptive))),
            "missing or unexpected support sample")
    return times, fixed


def _evaluate(r, motion, *, rigid_chains=False, independent_keys=False, window=None):
    """Use only the measured raw rows, corroborated by a fresh background load."""
    rows, cuts, adaptive = (r[k] for k in ("frames", "cuts", "adaptive"))
    model = r["chains" if rigid_chains or independent_keys else "roots"]
    timeline = support_timeline.summarize(motion, rows, cuts, adaptive, r["fps"],
                                          near_key_times=r["near_key_times"] if independent_keys else None,
                                          window=window)
    proof, probes = None, []
    if model is not None:
        by_time = {row["frame"]: row for row in rows}
        if independent_keys:
            compiled = support_independent.validate(model, motion, cuts, r["channels"], window=window)
            proof, probes = support_independent.sweep(motion, compiled, by_time.__getitem__, window=window)
            support_audit.check_rows(motion, cuts, rows, probes, proof,
                                     partial(support_independent.predict, compiled), window=window)
        else:
            proof, probes = support_audit.sweep(motion, model, cuts, by_time.__getitem__, rigid_chains=rigid_chains)
            support_audit.check_additional(motion, model, cuts, rows, probes, proof, rigid_chains=rigid_chains)
    require(probes == adaptive, "adaptive support probes did not replay")
    witness = timeline["witness"]
    if witness is not None:
        require(not proof or proof["status"] != "PASS", "support bound contradicts the native witness")
        status, reason = "FAIL", "native_support_violation"
    elif proof is None:
        status, reason = "UNKNOWN", r["model_reason"]
    else:
        status, reason = proof["status"], proof["reason"]
        require(status == "UNKNOWN" or (status == "PASS" and timeline["status"] == "CLEAR_AT_SAMPLES"),
                "support proof disagrees with the native timeline")
    return dict(status=status, reason=reason, timeline=timeline, sweep=proof, witness=witness)


def audit(exe, blend, profile, *, rigid_chains=False, independent_keys=False, window=None):
    require(type(rigid_chains) is type(independent_keys) is bool and not (rigid_chains and independent_keys),
            "choose one standalone support mode")
    require(window is None or independent_keys, "--window requires --independent-keys")
    mode = dict(rigid_chains=rigid_chains, independent_keys=independent_keys)
    flags = ("--independent-keys",) if independent_keys else ("--rigid-chains",) if rigid_chains else ()
    motion, profile_hash = read_input(profile)
    support_audit.validate_motion(motion)
    motion, window = support_window.select(motion, window, independent_keys=independent_keys)
    if window is not None:
        flags += ("--window", *window.bounds)
    require(blend.suffix.lower() == ".blend" and blend.is_file() and not blend.is_symlink(),
            "expected a regular trusted .blend")
    sources = {blend: digest(blend), profile: profile_hash}
    hashes = dict(blend_sha256=sources[blend], motion_profile_sha256=profile_hash)

    def unchanged():
        require(all(p.is_file() and not p.is_symlink() and digest(p) == sha for p, sha in sources.items()),
                "input changed during support audit")

    def load(path, *extra):
        blender(exe, "blender_support_audit.py", "--blend", blend, "--motion-profile", profile,
                "--report", path, *flags, *extra)
        unchanged()
        return read_input(path)

    with tempfile.TemporaryDirectory(prefix="ark-support-") as tmp:
        root = Path(tmp)
        first, first_hash = load(root / "native.json")
        if window is not None:
            mode["window"] = window.bind(first["anchor_rows"])
        times, fixed = _verify(first, motion, hashes, **mode)
        request = root / "times.json"
        request.write_bytes(encode(times))
        # No model, verdict, anchors or pose from the first process is
        # provided to the second. Even unexpected violations must replay.
        again, replay_hash = load(root / "replay.json", "--times", request)
        require(encode(again) == encode(dict(first, adaptive=[])), "native support observations changed on replay")
        result = _evaluate(dict(again, adaptive=first["adaptive"]), motion, **mode)
    unchanged()
    fields = {k: v for k, v in first.items() if k not in ("schema", "frames")}
    coverage = dict(fixed_times=fixed, observation_count=len(times),
                    sweep_options=support_audit.SWEEP_OPTIONS.copy(),
                    collision="NOT_TESTED", locks="NOT_TESTED", edits="NOT_APPLICABLE")
    schema = "ark.support-audit-chains.v1" if rigid_chains else "ark.support-audit.v1"
    scope = CHAIN_SCOPE if rigid_chains else SCOPE
    if independent_keys:
        scope, schema = INDEPENDENT_SCOPE, "ark.support-audit-independent.v1"
        coverage["sweep_options"]["max_probes"] -= len(first["near_key_times"])
    if window is not None:
        schema = "ark.support-audit-window.v1"
        scope = (f"Only frames {window.bounds[0]} through {window.bounds[1]} inclusive; "
                 "earlier poses only establish plant anchors. " + INDEPENDENT_SCOPE)
        coverage["anchor_times"] = list(window.starts)
        coverage["observation_count"] += len(window.starts)
        coverage["sweep_options"]["max_probes"] -= len(window.starts)
    return dict(schema=schema, scope=scope, **fields, **result, rechecked=True,
                native_sha256=first_hash, replay_sha256=replay_hash, coverage=coverage,
                observations=again["frames"], mass_segments=motion["mass_segments"],
                contacts=motion["contacts"], support_options=motion["support_options"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag, help_text in (("--blend", "trusted, self-contained saved .blend"),
                            ("--motion-profile", "ark.motion-physics-blender.v1 JSON"),
                            ("--report", "new .json file in an existing directory")):
        parser.add_argument(flag, type=lambda name: Path(name).absolute(), required=True, help=help_text)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--rigid-chains", action="store_true",
                       help="include parented rigid links (up to 8 bones per path); separate report schema")
    modes.add_argument("--independent-keys", action="store_true",
                       help="independently timed LINEAR keys on rigid chains; includes near-key probes")
    parser.add_argument("--window", type=int, nargs=2, metavar=("FIRST", "LAST"),
                        help="inclusive profile interval, retaining original plants; requires --independent-keys")
    args = parser.parse_args(argv)
    try:
        path = args.report
        require(path.suffix.lower() == ".json" and path.parent.is_dir()
                and not path.exists() and not path.is_symlink(), "expected a new .json in an existing directory")
        result = audit(args.blender, args.blend, args.motion_profile, rigid_chains=args.rigid_chains,
                       independent_keys=args.independent_keys, window=args.window)
        data = encode(result)
        require(all(p.is_file() and not p.is_symlink() and digest(p) == result[k]
                    for p, k in ((args.blend, "blend_sha256"), (args.motion_profile, "motion_profile_sha256"))),
                "input changed before report publication")
        publish(path, None, data, None, None)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError,
            RecursionError, subprocess.SubprocessError) as exc:
        print(f"motion support: {exc}", file=sys.stderr)
        return 2
    w, proof = result["witness"], result["sweep"]
    summary = dict(status=result["status"], reason=result["reason"], scope=result["scope"],
                   observations=result["coverage"]["observation_count"], gaps=len(result["timeline"]["gaps"]),
                   witness_frame=w["frame"] if w else None, witness_issues=w["issues"] if w else [],
                   observed_min_margin_m=result["timeline"]["min_margin_m"],
                   observed_max_drift_m=result["timeline"]["max_drift_m"],
                   lower_margin_m=proof["min_margin_m"] if proof else None,
                   upper_drift_m=proof["max_drift_m"] if proof else None,
                   report_sha256=hashlib.sha256(data).hexdigest())
    print(json.dumps(summary, allow_nan=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
