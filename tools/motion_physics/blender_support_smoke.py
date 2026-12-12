"""Reproduce hidden load, sole and post-edit violations in fresh Blender processes."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from blender_keyed_smoke import CUTS
from blender_repair_smoke import HERE, MOTION, PLAN, SURFACE
from blender_smoke import close, digest, require
from repair_key import blender, encode


HIDDEN = 11 - 9/1024


def _margin(t):
    """Exact fixture dimensions, independent of native observations and the solver."""
    phase = math.tau * max(0., 1 - abs(t-11)*256/3)
    x, y = .054 + .032*math.sin(phase), -.016 + .032*math.cos(phase)
    return .1 - max(abs(x), abs(y))


def _bounds(proof):
    checks = 0
    previous = 10
    require(proof["status"] == "PASS" and proof["cuts"] == CUTS
            and proof["probes"] == len(proof["leaves"])+1 > len(CUTS)
            and proof["max_probe_error_m"] <= 1e-5, "missing adaptive support certificate")
    for a, b, active, lower, upper in proof["leaves"]:
        require(previous == a < b and not any(a < t < b for t in CUTS)
                and active == ["Foot.L", "Foot.R"] and lower >= .01 and 0 <= upper <= .005,
                "invalid support interval")
        for i in range(257):
            require(_margin(a+(b-a)*i/256) >= lower, "weight bound exceeds analytical support margin")
            checks += 1
        previous = b
    require(previous == 12 and .01 <= proof["min_margin_m"] < .014, "incomplete support certificate")
    return checks


def exercise(exe, out):
    out.mkdir(parents=True, exist_ok=False)
    cases = {}

    def write(name, obj):
        path = out / (name + ".json")
        with path.open("xb") as stream:
            stream.write(encode(obj))
        return path

    def fixture(name):
        path = out / ("source " + name + ".blend")
        if name == "ordinary":
            blender(exe, "blender_repair_fixture.py", "--out", path)
        else:
            blender(exe, "blender_support_fixture.py", "--out", path, "--case", name)
        return path

    def attempt(name, scene, motion, spec, expected, *, keyed=False):
        target, report = out / (name + ".blend"), out / (name + ".json")
        inputs = [scene, motion, SURFACE, spec]
        hashes = list(map(digest, inputs))
        mode = "keyed" if keyed else "support"
        cmd = [sys.executable, "-B", str(HERE / "repair_key.py"), "--blender", exe,
               "--require-" + mode + "-sweep", "--blend", scene, "--motion-profile", motion,
               "--surface-profile", SURFACE, "--spec", spec, "--out", target, "--report", report]
        result = subprocess.run(cmd, capture_output=True, timeout=600)
        passed = expected == "PASS"
        require(result.returncode == int(not passed), name + ": " + result.stderr.decode(errors="replace")[-1800:])
        row, summary = json.loads(report.read_bytes()), json.loads(result.stdout)
        require(row["status"] == summary["status"] == expected and row["rechecked"] is passed
                and (row["selected_index"] is not None) == target.exists() == passed
                and summary["report_sha256"] == digest(report)
                and row["output_sha256"] == (digest(target) if passed else None)
                and list(map(digest, inputs)) == hashes == [row[k] for k in
                    ("blend_sha256", "motion_profile_sha256", "surface_profile_sha256", "spec_sha256")],
                name + ": wrong outcome, stale evidence or unexpected output")
        coverage = row["coverage"]
        require(row["schema"] == "ark.motion-repair." + mode + ".v1"
                and coverage["keyed_sweep_required"] is True
                and coverage[mode + "_sweep_required"] is True, "missing required gate")
        cases[name] = summary
        return row, target

    def observations(name, path, motion, spec, frames):
        # Ask the older, independent key sampler for the additional times.
        skin = json.loads(SURFACE.read_bytes())
        augmented = write(name + "-probes", dict(skin, frames=sorted(set(skin["frames"]) | set(frames))))
        receipt = out / (name + "-native.json")
        blender(exe, "blender_keyed.py", "--blend", path, "--spec", spec, "--motion-profile", motion,
                "--surface-profile", augmented, "--report", receipt)
        raw = json.loads(receipt.read_bytes())
        require(raw["schedule"]["blend_sha256"] == digest(path)
                and raw["schedule"]["surface_profile_sha256"] == digest(augmented), "wrong probe source")
        return {r["frame"]: r for r in raw["frames"]}

    plan = json.loads(PLAN.read_bytes())
    spin = write("spin-spec", dict(plan, channel="rotation_euler", axis="Y", values=[-math.pi]))
    arc = write("arc-spec", dict(plan, channel="rotation_euler", axis="Z", values=[math.pi]))
    profile = json.loads(MOTION.read_bytes())
    loaded = write("loaded-motion", dict(profile, mass_segments=profile["mass_segments"] + [
        dict(bone="Load", kg=20, fraction=1)]))
    shifted = write("arc-motion", dict(profile, mass_segments=[
        dict(bone="Torso", kg=50), dict(bone="Forearm.L", kg=20, fraction=1), dict(bone="Load", kg=10)]))

    # Previous mode deliberately saves the unsafe comparison copies. All
    # three clear the skin and keyed support probes, including midpoints.
    witnesses = {}
    for name, motion, spec in (("load", loaded, spin), ("foot", MOTION, spin), ("arc", shifted, arc)):
        scene = fixture(name)
        old, copy = attempt("keyed-" + name, scene, motion, spec, "PASS", keyed=True)
        trial, = old["candidates"]
        require(trial["keyed_support"]["status"] == trial["rigid_sweep"]["status"] == "PASS",
                "expected clear sampled support and bounded skin")
        guarded, _ = attempt(name, scene, motion, spec, "FAIL")
        base = guarded["baseline"]
        if name == "arc":
            changed, = guarded["candidates"]
            require(base["support_sweep"]["status"] == "PASS" and not changed["passed"]
                    and changed["keyed_support"]["status"] == "PASS", "not a post-edit-only violation")
            entry = changed
        else:
            require(not guarded["candidates"], "unsafe input should stop before editing")
            entry = base
        proof = entry["support_sweep"]
        witness = proof["witness"]
        require(proof["status"] == "FAIL" and proof["max_probe_error_m"] <= 1e-5
                and witness["frame"] not in old["coverage"]["keyed_profile"]["frames"]
                and witness["issues"] == ["contact_drift" if name == "foot" else "outside_margin"],
                "expected a witnessed violation missed by keyed support")
        time = witness["frame"]
        observed = observations(name, copy, motion, spec, [time])
        require(observed[time] == witness["observed"], "native witness did not replay on the old edited copy")
        if name == "arc":
            close(trial["keyed_support"]["min_margin_m"], .011)
            require(time == 11-3/1024, "unexpected post-edit probe")
            close(witness["margin_m"], .1 - (.075 + .07*math.sin(.75*math.pi) - .112*.25))
        else:
            require(time == HIDDEN, "unexpected quarter-piece witness")
            if name == "load":
                close(trial["keyed_support"]["min_margin_m"], .016)
                close(witness["margin_m"], -.016)
            else:
                close(trial["keyed_support"]["max_drift_m"], 0.)
                close(witness["max_drift_m"], 2*math.hypot(.04, .2))
        witnesses[name] = {k: witness[k] for k in ("frame", "issues", "margin_m", "max_drift_m")}

    # Same spin without the 15 cm offset: a real adaptive pass, not a
    # blanket rejection of a large unwrapped angle.
    safe, selected = attempt("safe", fixture("safe"), loaded, spin, "PASS")
    winner, = safe["candidates"]
    proof = winner["support_sweep"]
    checks = _bounds(proof)
    require(_bounds(safe["baseline"]["support_sweep"]) == checks and winner["passed"]
            and winner["rigid_sweep"]["status"] == "PASS" and winner["worker"]["unchanged_keys"] == 14
            and proof["blend_sha256"] == digest(selected), "unexpected saved correction")
    close(winner["keyed_support"]["min_margin_m"], .046)
    effective = write("safe-effective", safe["coverage"]["keyed_profile"])
    replay = out / "safe-replay.json"
    blender(exe, "blender_support_sweep.py", "--blend", selected, "--spec", spin,
            "--motion-profile", loaded, "--surface-profile", effective, "--report", replay)
    require(replay.read_bytes() == encode(proof), "saved support sweep did not replay")
    extra = [11 + i/4096 for i in range(-47, 48, 6)]
    probes = {t for a, b, *_ in proof["leaves"] for t in (a, b)}
    require(set(extra).isdisjoint(probes | set(safe["coverage"]["keyed_profile"]["frames"])),
            "expected independent support holdouts")
    rows = observations("safe", selected, loaded, spin, extra)
    for t in extra:
        tail = rows[t]["bones"]["Load"]["tail"]
        margin = .1 - max(abs(.054 + .2*tail[0]), abs(.2*tail[1]))
        close(margin, _margin(t))
        require(margin >= proof["min_margin_m"], "native holdout below support bound")

    # A clear edit within the 20 µm reserve has no violation witness and
    # cannot be approved. A second, smaller remedy must still be selectable.
    regular = fixture("ordinary")
    tight = write("reserve-motion", dict(profile, support_options=dict(min_margin_m=.01449, max_drift_m=.005)))
    single = write("reserve-spec", dict(plan, values=[.08]))
    both = write("choice-spec", dict(plan, values=[.08, .076]))
    uncertain, _ = attempt("reserve", regular, tight, single, "UNKNOWN")
    choice, _ = attempt("choice", regular, tight, both, "PASS")
    require(choice["selected_index"] == 1 and choice["candidates"][0]["passed"], "wrong passing alternative")
    for result in (uncertain, choice):
        entry = result["candidates"][-1]
        close(entry["keyed_support"]["min_margin_m"], .0145)
        sweep = entry["support_sweep"]
        require(not entry["passed"] and sweep["status"] == "UNKNOWN" and sweep["witness"] is None
                and sweep["unresolved_interval"] and sweep["leaves"] == [], "uncertainty mistaken for evidence")

    # The surface bones are valid. Unsupported *other* roots cannot be
    # inferred rigid from endpoint agreement or a few native snapshots.
    blocked, _ = attempt("unsynchronized", fixture("unsynchronized"), loaded, spin, "UNKNOWN")
    require(blocked["candidates"] == [] and blocked["baseline"]["support_sweep"]["tracks"] is None,
            "unsynchronized mass was accepted")
    parent = write("parented-motion", dict(profile, mass_segments=profile["mass_segments"] + [
        dict(bone="Head", kg=1)]))
    for case, motion in (("parented", parent), ("scaled", MOTION), ("constrained", loaded), ("oblique", loaded)):
        scene = out / "source safe.blend" if case == "parented" else fixture(case)
        receipt = out / (case + ".json")
        blender(exe, "blender_support_sweep.py", "--blend", scene, "--spec", spin,
                "--motion-profile", motion, "--surface-profile", effective, "--report", receipt)
        row = json.loads(receipt.read_bytes())
        require(row["status"] == "UNKNOWN" and row["tracks"] is None and row["probes"] == 0
                and row["witness"] is None and row["leaves"] == [], "unsupported root was accepted")

    summary = dict(witnesses=witnesses, lower_margin_m=proof["min_margin_m"],
                   leaves=len(proof["leaves"]), analytic_checks=checks, holdouts=len(extra),
                   cases={name: result["status"] for name, result in cases.items()})
    write("manifest", dict(schema="ark.support-sweep.smoke.v1", summary=summary, reports=cases,
                           files={p.name: digest(p) for p in sorted(out.iterdir()) if p.is_file()}))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for original scenes and evidence")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
