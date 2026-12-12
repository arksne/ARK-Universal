"""Native key-aware repair controls on isolated, original Blender 4.3.2 scenes."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from blender_repair_smoke import HERE, MOTION, PLAN, SURFACE, verify
from blender_rigid_smoke import check_grid
from blender_smoke import close, digest, require
from repair_key import blender, encode
import run_surface


HIDDEN = [11 - 3/512, 11 + 3/512]
CUTS = [10, 11 - 3/256, 11, 11 + 3/256, 12]
SPIKE = 10 + 14/256


def audit_reverse(sweep):
    """Cross-check the reported bounds against the independently authored boxes."""
    checks = 0
    require(sweep["status"] == "PASS" and sweep["cuts"] == CUTS and sweep["min_margin_m"] > 0,
            "missing synchronized sweep")
    require({*CUTS} <= {t for a, b, *_ in sweep["leaves"] for t in (a, b)},
            "certificate spans an unexamined key")
    for a, b, axis, lower in sweep["leaves"]:
        x, y, z = axis
        body = .085*(abs(x) + abs(y)) + max(.93*z, 1.42*z)
        for i in range(257):
            t = a + (b-a)*i/256
            theta = -math.pi * max(0, 1 - abs(t-11)*256/3)
            c, s = math.cos(theta), math.sin(theta)
            cuff = min(x*(.3 + c*p + s*q) + y*(-s*p + c*q) + z*r
                       for p in (-.038, .038) for q in (-.24, .035) for r in (1.02, 1.24))
            require((cuff - body) / math.hypot(*axis) > lower, "box violates a keyed sweep margin")
            checks += 1
    return checks


def exercise(exe, out):
    out.mkdir(parents=True, exist_ok=False)
    cases = {}

    def fixture(name):
        path = out / ("source " + name + ".blend")
        if name in ("ordinary", "spike", "preserve-volume"):
            flags = [] if name == "ordinary" else ["--" + name]
            blender(exe, "blender_repair_fixture.py", "--out", path, *flags)
        else:
            blender(exe, "blender_keyed_fixture.py", "--out", path, "--case", name)
        return path

    def attempt(name, scene, expected, *, values=None, mode="keyed", motion=MOTION):
        edits = dict(values=values) if values else dict(values=[-math.pi], channel="rotation_euler", axis="Y")
        spec = out / (name + "-spec.json")
        spec.write_bytes(encode(dict(json.loads(PLAN.read_bytes()), **edits)))
        target, report = out / (name + ".blend"), out / (name + ".json")
        inputs = [scene, motion, SURFACE, spec]
        hashes = list(map(digest, inputs))
        command = [sys.executable, "-B", str(HERE / "repair_key.py"), "--blender", exe,
                   "--blend", scene, "--motion-profile", motion, "--surface-profile", SURFACE,
                   "--spec", spec, "--out", target, "--report", report]
        if mode:
            command.append("--require-" + mode + "-sweep")
        result = subprocess.run(command, capture_output=True, timeout=600)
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
        if mode == "keyed":
            coverage = row["coverage"]
            require(row["schema"] == "ark.motion-repair.keyed.v1" and coverage["keyed_sweep_required"] is True,
                    "missing stronger guard")
            if row["baseline"] is not None:
                profile = coverage["keyed_profile"]
                effective = out / (name + "-effective.json")
                effective.write_bytes(encode(profile))
                require(digest(effective) == coverage["keyed_profile_sha256"]
                        and set(json.loads(SURFACE.read_bytes())["frames"]) <= set(profile["frames"]),
                        "missing input times or wrong derived profile")
                for entry in [row["baseline"], *row["candidates"]]:
                    source = entry["worker"].get("candidate_sha256", hashes[0])
                    run_surface.check_receipt(entry["surface"], profile, source, digest(effective))
        cases[name] = summary
        return row, target, spec

    def measure(name, scene, frames):
        path = out / (name + "-profile.json")
        path.write_bytes(encode(dict(json.loads(SURFACE.read_bytes()), frames=frames)))
        measured = run_surface.measure(exe, scene, path)
        (out / (name + "-skin.json")).write_bytes(encode(measured))
        return measured["samples"]

    # The old command sees no crossing and therefore never proposes an edit.
    hidden = fixture("hidden")
    previous, _, _ = attempt("previous", hidden, "NOT_APPLICABLE", mode="rigid")
    old = previous["baseline"]["surface"]["samples"][:]
    grid = [10 + i/64 for i in range(129)]
    missing = sorted(set(grid) - {r["frame"] for r in old})
    for i in range(0, len(missing), 47):
        old.extend(measure("extra " + str(i), hidden, missing[i:i+47]))
    require(sorted(s["frame"] for s in old) == grid and all(s["surface"]["status"] == "PASS" for s in old),
            "expected all 129 ordinary source probes to be clear")

    result, selected, spec = attempt("reversed", hidden, "PASS")
    base, coverage = result["baseline"], result["coverage"]
    hits = base["keyed_crossings"]
    require(coverage["keyed_schedule"]["cuts"] == CUTS and [h["frame"] for h in hits] == HIDDEN
            and [s for s in base["surface"]["samples"] if s["surface"]["status"] == "FAIL"]
            == measure("reproduced", hidden, HIDDEN), "expected two real off-grid midpoint crossings")
    for hit in hits:
        require(hit["kind"] == "midpoint", "off-grid contact was not between keys")
        close(hit["bounds_overlap_m"][0], .025)
    winner, = result["candidates"]
    require(winner["passed"] and winner["worker"]["unchanged_keys"] == 9 and all(winner["checks"].values())
            and winner["keyed_support"]["status"] == "PASS" and not winner["keyed_crossings"]
            and winner["clip_sha256"] == base["clip_sha256"]
            and winner["worker"]["locked_geometry_sha256"] == base["worker"]["locked_geometry_sha256"],
            "unexpected key edit, motion, locked geometry or contact change")
    close(winner["keyed_support"]["min_margin_m"], .0325)
    close(winner["keyed_support"]["max_drift_m"], 0.)
    sweep = winner["rigid_sweep"]
    checks = audit_reverse(sweep)
    replay = out / "independent.json"
    blender(exe, "blender_rigid_sweep.py", "--blend", selected, "--spec", spec, "--keyed",
            "--motion-profile", MOTION, "--surface-profile", out / "reversed-effective.json", "--report", replay)
    require(replay.read_bytes() == encode(sweep) and sweep["blend_sha256"] == digest(selected),
            "saved winner did not replay")
    # Distinct off-grid probes within both short ramps on the published bytes.
    extra = [11 + i/4096 for i in range(-47, 48, 2)]
    rows = measure("holdout", selected, extra)
    require(all(r["surface"]["status"] == "PASS" and r["frame"] == r["evaluated_frame"] and
                r["bounds_m"][1][0][0] - r["bounds_m"][0][1][0] > .16 for r in rows),
            "selected sleeve failed the disjoint holdout")

    # All regular selection probes pass for this edit. The actual intervening
    # knot now identifies the colliding faces instead of just refusing the rig.
    spike = fixture("spike")
    previous, tempting, _ = attempt("regular", spike, "PASS", values=[.08], mode=None)
    check_grid(previous["candidates"][0])
    rejected, _, _ = attempt("caught", spike, "FAIL", values=[.08])
    trial, = rejected["candidates"]
    hit, = trial["keyed_crossings"]
    bracket = [10 + 12/256, 10 + 16/256]
    left, crossing, right = measure("burst", tempting, [bracket[0], SPIKE, bracket[1]])
    require(hit["frame"] == SPIKE and hit["kind"] == "key" and hit["bracket_1_64"] == bracket
            and hit["face_indices"] == crossing["face_indices"] == [6, 12]
            and [s for s in trial["surface"]["samples"] if s["surface"]["status"] == "FAIL"] == [crossing]
            and left["surface"]["status"] == right["surface"]["status"] == "PASS"
            and not trial["passed"] and trial["rigid_sweep"] is None, "missing native key witness")
    close(hit["bounds_overlap_m"][0], .020625)
    retried, _, _ = attempt("caught as source", tempting, "FAIL", values=[.09])
    require(retried["baseline"]["keyed_crossings"] == [hit], "keyed source was treated as clear")

    # Earlier support gates, ambiguous inputs and bounded work must still block output.
    safe, _, _ = attempt("ordinary", fixture("ordinary"), "PASS", values=[.12, .08])
    stable, loaded = safe["candidates"]
    verify(stable, .08)
    require(safe["selected_index"] == 1 and loaded["proxy"]["support"]["status"] == "FAIL"
            and not loaded["passed"] and loaded["rigid_sweep"] is None, "support gate bypassed")
    for case in ("unsynchronized", "preserve-volume"):
        blocked, _, _ = attempt(case, fixture(case), "UNKNOWN", values=[.08] if case == "preserve-volume" else None)
        trial, = blocked["candidates"]
        require(trial["surface"]["status"] == "PASS" and trial["rigid_sweep"]["status"] == "UNKNOWN"
                and not trial["passed"], "unsupported clear subframes must not authorize an edit")
    mass = json.loads(MOTION.read_bytes())
    mass["mass_segments"].append({"bone": "Load", "kg": 20, "fraction": .5})
    heavy = out / "loaded-motion.json"
    heavy.write_bytes(encode(mass))
    for case, profile in (("slip", MOTION), ("load", heavy)):
        blocked, _, _ = attempt(case, fixture(case), "FAIL", values=[.08], motion=profile)
        baseline = blocked["baseline"]
        support = baseline["keyed_support"]
        require(baseline["proxy"]["support"]["status"] == "PASS" and support["status"] == "FAIL"
                and blocked["candidates"] == [], "missed a support violation outside the ordinary samples")
        if case == "slip":
            close(support["max_drift_m"], .03)
        else:
            close(support["min_margin_m"], -.034)
    # The small load shift alone stays within the limit. Moving the arm
    # to fix the sleeve tips this otherwise plausible candidate over it.
    marginal, _, _ = attempt("near-load", fixture("near-load"), "FAIL", values=[.08], motion=heavy)
    trial, = marginal["candidates"]
    before, after = marginal["baseline"]["keyed_support"], trial["keyed_support"]
    close(before["min_margin_m"], .0106)
    close(after["min_margin_m"], .0098125)
    require(before["status"] == trial["surface"]["status"] == trial["proxy"]["support"]["status"] == "PASS"
            and after["status"] == "FAIL" and not trial["passed"] and trial["rigid_sweep"] is None
            and any(x["frame"] == SPIKE and "outside_margin" in x["issues"] for x in after["frames"]),
            "support that fails only after editing must also block the candidate")
    exhausted, _, _ = attempt("over budget", fixture("dense"), "UNKNOWN")
    require(exhausted["baseline"] is None and exhausted["reason"] == "keyed_profile_budget"
            and exhausted["candidates"] == [], "dense action was silently downsampled")
    summary = dict(ordinary_grid=len(old), midpoint_hits=HIDDEN, spike_frame=SPIKE,
                   spike_x_overlap_m=hit["bounds_overlap_m"][0], rigid_min_margin_m=sweep["min_margin_m"],
                   analytic_checks=checks, extra_samples=len(rows), cases={k: v["status"] for k, v in cases.items()})
    manifest = dict(schema="ark.keyed-sweep.smoke.v1", summary=summary, reports=cases,
                    files={p.name: digest(p) for p in sorted(out.iterdir()) if p.is_file()})
    with (out / "manifest.json").open("xb") as stream:
        stream.write(encode(manifest))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for original scenes and evidence")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
