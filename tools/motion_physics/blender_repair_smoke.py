"""Rebuild the loaded-sleeve control and independently check bounded key selection."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from blender_smoke import close, digest, require
import run_surface


HERE = Path(__file__).resolve().parent
EXAMPLES = HERE / "examples"
MOTION = EXAMPLES / "repair_motion.json"
SURFACE = EXAMPLES / "repair_surface.json"
PLAN = EXAMPLES / "repair_spec.json"


def oracle(row, shift, twist):
    """Analytic rectangle separation; independent of sampled triangle classification."""
    frame = row["frame"]
    u = 1 - abs(frame - 11)
    c, s = math.cos(twist * u), math.sin(twist * u)
    body = [(x, y) for x in (-.085, .085) for y in (-.085, .085)]
    sleeve = [(.3 + shift*u + c*x + s*y, -s*x + c*y) for x in (-.038, .038) for y in (-.24, .035)]
    require(row["evaluated_frame"] == frame, "probe time changed")
    for bounds, points in zip(row["bounds_m"], (body, sleeve)):
        for axis, coords in enumerate(zip(*points)):
            close(bounds[0][axis], min(coords))
            close(bounds[1][axis], max(coords))
    # The two Z intervals always overlap; no tangent or enclosed cases here.
    for a, b in ((1, 0), (0, 1), (c, -s), (s, c)):
        p, q = ([a*x + b*y for x, y in corners] for corners in (body, sleeve))
        if max(p) < min(q) or max(q) < min(p):
            return "PASS"
    return "FAIL"


def verify(row, shift, twist=math.pi, primary_count=35):
    proxy, skin = row["proxy"], row["surface"]
    margin = .1 - (.3 + shift) * 18 / 80
    close(proxy["support"]["total_kg"], 80)
    close(proxy["support"]["min_margin_m"], margin)
    close(proxy["support"]["frames"][1]["com_m"][0], .1 - margin)
    close(proxy["support"]["max_drift_m"], 0)
    close(proxy["collision"]["min_sampled_clearance_m"], .15)
    expected = "PASS" if margin >= .01 else "FAIL"
    require(proxy["collision"]["status"] == "PASS" and proxy["support"]["status"] == proxy["status"] == expected,
            "motion verdict disagrees with load control")
    failed = []
    for sample in skin["samples"]:
        verdict = oracle(sample, shift, twist)
        require(sample["surface"]["status"] == verdict, "surface verdict disagrees with rectangle oracle")
        if verdict == "FAIL":
            failed.append(sample["frame"])
    require(len(skin["samples"]) == primary_count and skin["status"] == ("FAIL" if failed else "PASS"),
            "unexpected surface coverage")
    if "passed" in row:
        diff = proxy["comparison"]
        require(diff["status"] == "PASS" and diff["changed_contact_samples"] == 0
                and diff["locked_frame_samples"] == 2 and diff["locked_bone_samples"] == 12
                and diff["contact_anchor_samples"] == 2 and all(row["checks"].values()),
                "lock, key or planted marker changed")
        provisional = not failed and expected == "PASS"
        extra = row["supplements"]
        require(row["primary_passed"] == provisional and len(extra) == (2 if provisional else 0),
                "unexpected provisional eligibility")
        if provisional:
            times = [s["frame"] for batch in [skin, *extra] for s in batch["samples"]]
            require(sorted(times) == [10 + i/64 for i in range(129)], "missing or repeated 1/64 probe")
            for batch in extra:
                for sample in batch["samples"]:
                    verdict = oracle(sample, shift, twist)
                    require(sample["surface"]["status"] == verdict, "supplement disagrees with rectangle oracle")
                    if verdict == "FAIL":
                        failed.append(sample["frame"])
        require(row["passed"] == (not failed and expected == "PASS"), "unexpected trial eligibility")
    return failed


def exercise(exe, out):
    out.mkdir(parents=True, exist_ok=False)
    original = out / "input sleeve.blend"

    def worker(script, *args):
        subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                        "--python-exit-code", "1", "-P", str(HERE / script), "--", *map(str, args)],
                       check=True, timeout=180, stdout=sys.stderr)

    worker("blender_repair_fixture.py", "--out", original)
    spec = json.loads(PLAN.read_bytes())
    manifest = {"schema": "ark.motion-repair.smoke.v1", "cases": {}}

    def attempt(name, code, source=original, surface=SURFACE, motion=MOTION, **changes):
        plan = PLAN
        if changes:
            plan = out / (name + "-spec.json")
            with plan.open("x", encoding="utf-8") as stream:
                json.dump({**spec, **changes}, stream)
        target, receipt = out / (name + ".blend"), out / (name + ".json")
        inputs = (source, motion, surface, plan)
        hashes = list(map(digest, inputs))
        command = [sys.executable, "-B", str(HERE / "repair_key.py"), "--blender", exe, "--blend", source,
                   "--motion-profile", motion, "--surface-profile", surface, "--spec", plan,
                   "--report", receipt, "--out", target]
        result = subprocess.run(command, capture_output=True, timeout=600)
        require(result.returncode == code, result.stderr.decode(errors="replace")[-1800:])
        require(list(map(digest, inputs)) == hashes and target.exists() == (code == 0), "wrong files changed")
        manifest["cases"][name] = {"exit": code}
        if code == 2:
            reason = {"erase twist": b"allow_zero", "locked": b"unlocked integer",
                      "axial lock": b"locked bone pose changed",
                      "outside window": b"target requires CONSTANT extrapolation"}[name]
            require(not receipt.exists() and not result.stdout and reason in result.stderr,
                    "invalid plan published a verdict or failed for another reason")
            return
        summary, report = json.loads(result.stdout), json.loads(receipt.read_bytes())
        require(summary["report_sha256"] == digest(receipt) and summary["status"] == report["status"]
                and [report[k] for k in ("blend_sha256", "motion_profile_sha256", "surface_profile_sha256",
                                         "spec_sha256")] == hashes, "receipt or input hash mismatch")
        for trial in report["candidates"]:
            for batch, info in zip(trial["supplements"], report["coverage"]["supplementary_profiles"]):
                run_surface.check_receipt(batch, info["profile"], trial["worker"]["candidate_sha256"],
                                          info["profile_sha256"])
        selected = report["selected_index"]
        require(report["rechecked"] == (code == 0) and (selected is not None) == (code == 0)
                and report["output_sha256"] == (digest(target) if code == 0 else None),
                "unverified artifact or wrong output hash")
        manifest["cases"][name].update(summary)
        if name == "selected":
            previous = digest(target), digest(receipt)
            retry = subprocess.run(command, capture_output=True, timeout=30)
            require(retry.returncode == 2 and not retry.stdout and previous == (digest(target), digest(receipt)),
                    "repeated run overwrote a file")
        return report

    report = attempt("selected", 0)
    base = report["baseline"]
    require(report["status"] == "PASS" and report["selected_index"] == 4 and len(verify(base, 0)) == 12,
            "unexpected baseline or selected alternative")
    trials = {row["index"]: row for row in report["candidates"]}
    require(list(trials) == [2, 3, 4, 1, 0], "candidates not ranked by stored change")
    for index, shift in enumerate(spec["values"]):
        trial = trials[index]
        close(trial["value"], shift)
        hits = verify(trial, shift)
        require(len(hits) == (0, 0, 6, 2, 0)[index], "wrong crossing count")
        if index == 2:
            require(all((frame * 4) % 1 for frame in hits), "expected clear quarter-frame probes")
        if index == 3:
            require(hits == [10.421875, 11.578125], "expected two hits invisible on the regular 1/16 grid")
    selected = out / "selected.blend"
    reread = out / "reopened.json"
    worker("blender_repair.py", "--blend", selected, "--spec", PLAN, "--report", reread,
           "--motion-profile", MOTION, "--surface-profile", SURFACE)
    actual = json.loads(reread.read_bytes())
    require(actual == dict(base["worker"], original_value=trials[4]["value"], source_sha256=digest(selected))
            and actual["key_count"] == 6, "published file does not retain all five non-target keys and locks")

    # Repeat the public, standalone measurement path on the exact published copy.
    for label, scene, row in (("before", original, base), ("after", selected, trials[4])):
        folder = out / label
        worker("blender_motion.py", "--blend", scene, "--spec", MOTION, "--out", folder)
        clip, proxy = folder / "clip.json", folder / "proxy.json"
        require(digest(clip) == row["clip_sha256"] and digest(folder / "source.json") == row["motion_source_sha256"],
                "published motion evidence changed")
        check = [sys.executable, "-B", str(HERE / "run.py"), "--input", clip, "--report", proxy]
        if label == "after":
            check.extend(["--baseline", out / "before" / "clip.json"])
        subprocess.run(check, check=True, stdout=sys.stderr, timeout=60)
        require(digest(proxy) == row["proxy_sha256"], "standalone motion report mismatch")
    repeated = out / "after" / "surface.json"
    subprocess.run([sys.executable, "-B", str(HERE / "run_surface.py"), "--blender", exe,
                    "--blend", selected, "--profile", SURFACE, "--report", repeated],
                   check=True, timeout=200, stdout=sys.stderr)
    require(digest(repeated) == trials[4]["surface_sha256"], "standalone skin report mismatch")

    # Probe the selected bytes on a disjoint grid not used to choose the winner.
    holdout = out / "extra probes.json"
    times = [10 + (4*i + 1)/128 for i in range(64)]
    profile = json.loads(SURFACE.read_bytes())
    require(set(times).isdisjoint(profile["frames"]), "verification grid overlaps selection grid")
    with holdout.open("x", encoding="utf-8") as stream:
        json.dump({**profile, "frames": times}, stream)
    skin = run_surface.measure(exe, selected, holdout)
    require(skin["status"] == "PASS" and len(skin["samples"]) == 64
            and all(oracle(row, .08, math.pi) == "PASS" for row in skin["samples"]), "extra probe failed")
    rows = trials[4]["surface"]["samples"] + skin["samples"]
    rows.extend(s for batch in trials[4]["supplements"] for s in batch["samples"])
    gap = min(row["bounds_m"][1][0][0] - row["bounds_m"][0][1][0] for row in rows)
    require(len({r["frame"] for r in rows}) == 193 and gap > .006, "unexpected sampled X clearance")
    manifest["min_sampled_x_gap_m"] = gap
    with (out / "extra results.json").open("x", encoding="utf-8") as stream:
        json.dump(skin, stream, allow_nan=False)

    # Bare 1/16 sampling alone would select 64 mm; the automatic supplement
    # must reject that tempting alternative and allow the next one to win.
    sparse = out / "bare grid.json"
    with sparse.open("x", encoding="utf-8") as stream:
        json.dump(dict(profile, frames=[10 + i/16 for i in range(33)]), stream)
    guarded = attempt("bare grid search", 0, surface=sparse, values=[.064, .08])
    missed, safe = guarded["candidates"]
    require(guarded["selected_index"] == 1 and missed["surface"]["status"] == "PASS"
            and verify(missed, .064, primary_count=33) == [10.421875, 11.578125]
            and verify(safe, .08, primary_count=33) == [], "supplement did not prevent grid aliasing")

    blocked = attempt("no solution", 1, surface=sparse, values=[.064, .12])
    require(blocked["status"] == "FAIL" and len(blocked["candidates"]) == 2
            and not any(c["passed"] for c in blocked["candidates"]), "no-solution case approved")
    clear = attempt("already clear", 1, source=selected, values=[.09])
    require(clear["status"] == "NOT_APPLICABLE" and clear["candidates"] == [], "edited a clear take")
    extension = out / "linear extrapolation.blend"
    worker("blender_repair_fixture.py", "--out", extension, "--linear-extrapolation")
    attempt("outside window", 2, source=extension)
    # Twisting a coaxial child changes its matrix even when its endpoints
    # stay on the parent's axis and the capsule data cannot see the twist.
    cuff = out / "coaxial.blend"
    worker("blender_repair_fixture.py", "--out", cuff, "--locked-cuff")
    locked = out / "cuff locks.json"
    profile = json.loads(MOTION.read_bytes())
    profile["locked_bones"].append("LockedCuff")
    with locked.open("x", encoding="utf-8") as stream:
        json.dump(profile, stream)
    attempt("axial lock", 2, source=cuff, motion=locked, channel="rotation_euler", axis="Y", values=[-math.pi])
    attempt("locked", 2, lock_frames=[10, 11, 12])
    attempt("erase twist", 2, channel="rotation_euler", axis="Y", values=[0.])
    turn = attempt("reverse twist", 0, channel="rotation_euler", axis="Y", values=[-math.pi, 3.])
    require(turn["selected_index"] == 0 and len(turn["candidates"]) == 2, "wrong Euler alternative")
    for row in turn["candidates"]:
        verify(row, 0, row["value"])
        require(row["clip_sha256"] == base["clip_sha256"], "axial twist changed proxy endpoints")

    manifest["files"] = {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
    manifest["profiles"] = {p.name: digest(p) for p in (PLAN, MOTION, SURFACE)}
    with (out / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
    return {name: row.get("status", "INVALID") for name, row in manifest["cases"].items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for original control and results")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
