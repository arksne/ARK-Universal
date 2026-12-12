"""Exercise optional between-probe checks on freshly saved, original Blender takes."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from blender_repair_smoke import HERE, MOTION, PLAN, SURFACE, oracle, verify
from blender_smoke import close, digest, require
from repair_key import blender, encode
import run_surface


def check_grid(trial):
    rows = [sample for group in [trial["surface"], *trial["supplements"]] for sample in group["samples"]]
    require(trial["primary_passed"] and all(s["surface"]["status"] == "PASS" for s in rows)
            and sorted(row["frame"] for row in rows) == [10 + i/64 for i in range(129)],
            "expected all 129 sampled poses to be clear")


def audit_bounds(sweep, shift):
    """Check every reported direction against independent analytic box corners."""
    checks = 0
    for a, b, axis, lower in sweep["leaves"]:
        x, y, z = axis
        body = .085 * (abs(x) + abs(y)) + max(.93*z, 1.42*z)
        for i in range(257):
            u = 1 - abs(a + (b-a)*i/256 - 11)
            c, s = math.cos(math.pi*u), math.sin(math.pi*u)
            sleeve = min(x*(.3 + shift*u + c*p + s*q) + y*(-s*p + c*q) + z*r
                         for p in (-.038, .038) for q in (-.24, .035) for r in (1.02, 1.24))
            require((sleeve - body) / math.hypot(*axis) > lower, "analytic box violates reported margin")
            checks += 1
    return checks


def exercise(exe, out):
    out.mkdir(parents=True, exist_ok=False)
    original, spike, volume = (out / (label + ".blend") for label in ("source", "fast twist", "dual quaternion"))
    for path, flags in ((original, ()), (spike, ("--spike",)), (volume, ("--preserve-volume",))):
        blender(exe, "blender_repair_fixture.py", "--out", path, *flags)
    cases = {}

    def attempt(name, scene, values, expected, guarded=True, **edits):
        spec = out / (name + "-spec.json")
        spec.write_bytes(encode(dict(json.loads(PLAN.read_bytes()), values=values, **edits)))
        inputs = [scene, MOTION, SURFACE, spec]
        hashes = list(map(digest, inputs))
        target, report = out / (name + ".blend"), out / (name + ".json")
        command = [sys.executable, "-B", str(HERE / "repair_key.py"), "--blender", exe,
                   "--blend", scene, "--motion-profile", MOTION, "--surface-profile", SURFACE,
                   "--spec", spec, "--out", target, "--report", report]
        if guarded:
            command.append("--require-rigid-sweep")
        result = subprocess.run(command, capture_output=True, timeout=600)
        passed = expected == "PASS"
        require(result.returncode == int(not passed), result.stderr.decode(errors="replace")[-1800:])
        row, summary = json.loads(report.read_bytes()), json.loads(result.stdout)
        require(row["status"] == summary["status"] == expected and row["rechecked"] is passed
                and row["schema"] == ("ark.motion-repair.rigid.v1" if guarded else "ark.motion-repair.v1")
                and summary.get("rigid_sweep_required", False) is guarded
                and row["coverage"].get("rigid_sweep_required", False) is guarded
                and all(("rigid_sweep" in c) == guarded for c in row["candidates"])
                and summary["report_sha256"] == digest(report) and target.exists() == passed
                and row["output_sha256"] == (digest(target) if passed else None)
                and list(map(digest, inputs)) == hashes == [row[k] for k in
                    ("blend_sha256", "motion_profile_sha256", "surface_profile_sha256", "spec_sha256")],
                "wrong repair outcome or stale evidence")
        cases[name] = summary
        return row["candidates"], target, spec

    def measure(name, scene, frames):
        path = out / (name + "-profile.json")
        path.write_bytes(encode(dict(json.loads(SURFACE.read_bytes()), frames=frames)))
        measured = run_surface.measure(exe, scene, path)
        (out / (name + "-surface.json")).write_bytes(encode(measured))
        return measured["samples"]

    # Both production paths get the same source. Default mode deliberately
    # retains its original sampled contract; the stronger guard is explicit.
    (sampled,), tempting, _ = attempt("sampled", original, [.0641], "PASS", False)
    check_grid(sampled)
    verify(sampled, .0641)
    trials, selected, plan = attempt("guarded", original, [.12, .08, .0641, .06411], "PASS")
    missed, close_call, safe, loaded = trials
    for candidate in (missed, close_call, safe):
        check_grid(candidate)
    failed = missed["rigid_sweep"]
    require(failed["status"] == "FAIL" and not missed["passed"], "missed the between-probe crossing")
    frame = failed["witness"]["frame"]
    witness, = measure("reproduced", tempting, [frame])
    require(frame * 64 % 1 != 0 and witness == failed["witness"]["evidence"]
            and oracle(witness, .0641, math.pi) == "FAIL", "crossing did not replay on the sampled copy")
    require(close_call["rigid_sweep"]["status"] == "UNKNOWN" and not close_call["passed"]
            and close_call["rigid_sweep"]["witness"] is None, "near-touch should remain unresolved")
    require(loaded["proxy"]["support"]["status"] == "FAIL" and not loaded["passed"]
            and loaded["rigid_sweep"] is None, "rigid sweep bypassed support")
    verify(safe, .08)
    sweep = safe["rigid_sweep"]
    require(cases["guarded"]["selected_index"] == safe["index"] == 1 and safe["passed"]
            and sweep["status"] == "PASS" and sweep["min_margin_m"] > .002
            and sweep["blend_sha256"] == digest(selected), "expected a verified 80 mm correction")
    close(safe["proxy"]["support"]["min_margin_m"], .0145)
    checks = audit_bounds(sweep, .08)
    replay = out / "independent.json"
    blender(exe, "blender_rigid_sweep.py", "--blend", selected, "--spec", plan,
            "--motion-profile", MOTION, "--surface-profile", SURFACE, "--report", replay)
    require(encode(sweep) == replay.read_bytes(), "independent replay changed the certificate")

    (blocked,), _, _ = attempt("no winner", original, [.0641], "FAIL")
    require(blocked["rigid_sweep"]["status"] == "FAIL", "unverified scene escaped")
    (turn,), _, _ = attempt("reverse", original, [-math.pi], "PASS", channel="rotation_euler", axis="Y")
    verify(turn, 0, -math.pi)
    require(turn["rigid_sweep"]["angles_rad"][1][1] == turn["value"] < -3.14,
            "the unwrapped negative twist was lost")
    (unsupported,), _, _ = attempt("nonlinear skin", volume, [.08], "UNKNOWN")
    check_grid(unsupported)
    require(unsupported["rigid_sweep"]["status"] == "UNKNOWN", "unproven skin model accepted")

    # A separate, much larger crossing on unsynchronized subframe keys.
    # It is outside the supported model. UNKNOWN, not a fabricated witness.
    (ordinary,), spike_copy, _ = attempt("brief sampled", spike, [.08], "PASS", False)
    (refused,), _, _ = attempt("brief guarded", spike, [.08], "UNKNOWN")
    check_grid(ordinary)
    check_grid(refused)
    require(refused["rigid_sweep"]["status"] == "UNKNOWN"
            and refused["rigid_sweep"]["witness"] is None, "unsynchronized channel passed")
    rows = measure("brief twist", spike_copy, [10 + i/256 for i in (12, 14, 16)])
    require([r["surface"]["status"] for r in rows] == ["PASS", "FAIL", "PASS"],
            "expected a brief native crossing between clear samples")
    x_overlap = rows[1]["bounds_m"][0][1][0] - rows[1]["bounds_m"][1][0][0]
    close(x_overlap, .020625)
    summary = dict(witness_frame=frame, intervals=sweep["intervals"], probes=sweep["probes"],
                   rigid_min_margin_m=sweep["min_margin_m"], analytic_checks=checks,
                   fast_twist_x_overlap_m=x_overlap, cases={k: v["status"] for k, v in cases.items()})
    manifest = dict(schema="ark.rigid-sweep.smoke.v1", summary=summary, reports=cases,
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
