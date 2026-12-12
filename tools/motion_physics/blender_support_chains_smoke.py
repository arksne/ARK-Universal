"""Test parented support with the public CLI, saved takes and a separate native meter."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from blender_smoke import HERE, close, digest, require
from repair_key import blender
from support_audit import encode


def _receipts(row, chains):
    """Both fresh workers must have reported these inputs, joints and exact poses."""
    key, suffix = ("chains", "-chains") if chains else ("roots", "")
    data = {k: row[k] for k in (key, "blend_sha256", "motion_profile_sha256", "blender", "scene",
                                "armature", "action", "fps", "gravity_m_s2", "first", "last", "channels",
                                "cuts", "model_reason", "adaptive")}
    data.update(schema=f"ark.support-native{suffix}.v1", frames=row["observations"])
    for field in ("native_sha256", "replay_sha256"):
        require(hashlib.sha256(encode(data)).hexdigest() == row[field], "changed worker receipt")
        data["adaptive"] = []


def _compare(row, meter, kg):
    observed = {v["frame"]: v["bones"]["Load"]["tail"] for v in row["observations"]}
    actual = {v["frame"]: v for v in meter["frames"]}
    require(row["blend_sha256"] == meter["blend_sha256"] and len(actual) == 227
            and all(actual[t]["tip"] == point for t, point in observed.items()), "native tip mismatch")
    for frame in row["timeline"]["frames"]:
        measured = actual[frame["frame"]]
        close(frame["margin_m"], measured["margin_m"][str(kg)])
        close(frame["max_drift_m"], measured["drift_m"])
    if row["status"] == "FAIL":
        witness = row["witness"]
        regular = [v["margin_m"]["20"] for t, v in actual.items() if not t*64 % 1]
        require(len(regular) == 129 and min(regular) > .01 and witness == row["sweep"]["witness"]
                and witness["frame"] == 11-3/1024 and witness["issues"] == ["outside_margin"]
                and witness["frame"] not in row["coverage"]["fixed_times"],
                "expected hidden margin failure between clear regular probes")
        close(min(regular), .01197923)
        close(witness["margin_m"], .009)
        return min(regular)
    leaves = row["sweep"]["leaves"]
    require(leaves[0][0] == 10 and leaves[-1][1] == 12 and all(
        a[1] == b[0] for a, b in zip(leaves, leaves[1:])), "incomplete modeled span")
    for t, sample in actual.items():
        require(any(a <= t <= b and ids == ["Sole"] and sample["margin_m"][str(kg)] >= lower >= .01
                    and sample["drift_m"] <= upper <= .005 for a, b, ids, lower, upper in leaves),
                "native holdout outside certified bounds")
    return len(actual.keys() - observed.keys())


def exercise(exe, out):
    out.mkdir(parents=True, exist_ok=False)
    fixtures, meter = out / "locked takes", out / "oracle.json"
    worker = "blender_support_chains_fixture.py"
    blender(exe, worker, "--out", fixtures)
    blender(exe, worker, "--out", meter, "--measure", fixtures)
    native = json.loads(meter.read_bytes())
    reports = {}

    def snapshot():
        return {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}

    def audit(label, take, profile, expected, *, chains=True):
        scene, motion = fixtures / (take+".blend"), fixtures / (profile+".json")
        report = out / (label+".json")
        args = [sys.executable, "-B", HERE / "run_support.py", "--blender", exe, "--blend", scene,
                "--motion-profile", motion, "--report", report]
        if chains:
            args.append("--rigid-chains")
        before = snapshot()
        result = subprocess.run(args, capture_output=True, timeout=600)
        require(result.returncode == int(expected != "PASS"),
                label + ": " + result.stderr.decode(errors="replace")[-1800:])
        summary, row = json.loads(result.stdout), json.loads(report.read_bytes())
        schema = "ark.support-audit-chains.v1" if chains else "ark.support-audit.v1"
        require(row["schema"] == schema and row["status"] == summary["status"] == expected
                and row["rechecked"] is True and row["blender"] == "4.3.2"
                and row["blend_sha256"] == digest(scene) and row["motion_profile_sha256"] == digest(motion)
                and snapshot() == {**before, report.name: summary["report_sha256"]},
                label + ": wrong outcome, stale evidence or changed input")
        _receipts(row, chains)
        if expected == "UNKNOWN":
            require(row["model_reason"] and row["chains" if chains else "roots"] is row["sweep"] is None
                    and len(row["observations"]) == 9 and row["timeline"]["status"] == "CLEAR_AT_SAMPLES",
                    label + ": expected diagnostics without a certificate")
        else:
            require(row["chains"] and row["sweep"]["status"] == expected
                    and row["sweep"]["max_probe_error_m"] <= 1e-5, label + ": missing model or parity")
        reports[label] = summary
        return row

    old = audit("original", "elbow", "heavy", "UNKNOWN", chains=False)
    heavy = audit("heavy", "elbow", "heavy", "FAIL")
    light = audit("light", "elbow", "light", "PASS")
    fixed = old["coverage"]["fixed_times"]
    require(heavy["chains"] == light["chains"]
            and set(heavy["chains"]) == {"Torso", "Shoulder", "Load", "Foot"}
            and heavy["chains"]["Load"]["parent"] == "Shoulder"
            and old["observations"] == [r for r in heavy["observations"] if r["frame"] in fixed],
            "lost an unprofiled ancestor or changed the original poses")
    regular = _compare(heavy, native["elbow"], 20)
    close(old["timeline"]["min_margin_m"], regular)
    holdouts = _compare(light, native["elbow"], 12)
    close(min(v["margin_m"]["12"] for v in native["elbow"]["frames"]), .039333333)
    tilted = audit("oblique", "oblique", "heavy", "PASS")
    links = tilted["chains"]
    require([links[k]["axis"] for k in ("Shoulder", "Bend", "Load")] == [0, 1, 2]
            and links["Foot"]["parent"] == "Heel" and links["Load"]["parent"] == "Bend"
            and abs(links["Load"]["offset"][2]) > .02 and .3 < links["Load"]["basis"][0][2] < .4,
            "lost an axis, offset, rolled basis or plant parent")
    holdouts += _compare(tilted, native["oblique"], 20)
    require(holdouts == 436 and light["sweep"]["min_margin_m"] >= .02041
            and tilted["sweep"]["min_margin_m"] >= .05214, "regressed support bound or missing holdout")
    close(tilted["sweep"]["max_drift_m"], .00302)
    slip = audit("slip", "slip", "heavy", "FAIL")
    witness = slip["witness"]
    delta, = next(r for r in slip["timeline"]["frames"] if r["frame"] == 11)["contact_drifts"]
    require(witness["frame"] == 11 and witness["issues"] == ["contact_drift"]
            and delta["delta_m"][:2] == [0, 0],
            "missing purely vertical parent-driven slip")
    close(delta["delta_m"][2], -.008)
    for name in ("no-inherit", "unsynced"):
        audit(name, name, "light", "UNKNOWN")
    audit("again", "elbow", "light", "PASS")
    require(reports["again"]["report_sha256"] == reports["light"]["report_sha256"], "replay changed report")
    summary = dict(cases={k: v["status"] for k, v in reports.items()}, holdouts=holdouts,
                   regular_min_m=regular, witness_m=heavy["witness"]["margin_m"],
                   witness_frame=heavy["witness"]["frame"],
                   max_tip_error_m=native["elbow"]["max_tip_error_m"],
                   lower_margin_m=light["sweep"]["min_margin_m"], vertical_slip_m=witness["max_drift_m"])
    files = snapshot()
    with (out / "manifest.json").open("xb") as stream:
        stream.write(encode(dict(schema="ark.support-chains.smoke.v1", summary=summary,
                                 reports=reports, files=files)))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for original takes and evidence")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
