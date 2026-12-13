"""Exercise the actual window CLI on original locked armatures in Blender 4.3.2."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from blender_smoke import HERE, digest, require
from repair_key import blender
from support_audit import encode


def _receipts(row):
    raw = {k:row[k] for k in ("chains", "blend_sha256", "motion_profile_sha256", "blender", "scene",
                              "armature", "action", "fps", "gravity_m_s2", "first", "last", "channels",
                              "cuts", "model_reason", "adaptive", "near_key_times", "profile_range", "anchor_rows")}
    raw.update(schema="ark.support-native-window.v1", frames=row["observations"])
    for field in ("native_sha256", "replay_sha256"):
        require(hashlib.sha256(encode(raw)).hexdigest() == row[field], "worker receipt hash mismatch")
        raw["adaptive"] = []


def _compare(row, meter):
    """Compare real scoped observations and check *unrequested* times against the bounds."""
    current = {r["frame"]:r for r in row["observations"]}
    reference = {r["frame"]:r for r in meter["frames"]}
    timeline = {r["frame"]:r for r in row["timeline"]["frames"]}
    require(row["blend_sha256"] == meter["blend_sha256"] and current.keys() <= reference.keys()
            and timeline.keys() == current.keys() and row["coverage"]["anchor_times"] == [20]
            and row["anchor_rows"][0]["contacts"]["Sole"] == reference[20]["sole"]
            and row["timeline"]["plants"][0]["start"] == 20
            and row["timeline"]["plants"][0]["end"] == 80, "wrong take, plant or time domain")
    for t, sample in current.items():
        ref = reference[t]
        require(sample["bones"]["Torso"]["head"] == ref["torso"]
                and abs(timeline[t]["margin_m"]-ref["margin_m"]) < 1e-12
                and abs(timeline[t]["max_drift_m"]-ref["drift_m"]) < 1e-12, "meter disagrees with window pose")
    require(current[44]["bones"]["Torso"]["head"][0] > current[40]["bones"]["Torso"]["head"][0] + .008,
            "omitted or flattened the bracketing Torso curve")
    holdouts = 0
    if row["status"] == "PASS":
        leaves = row["sweep"]["leaves"]
        require(leaves[0][0] == 40 and leaves[-1][1] == 44
                and all(a[1] == b[0] for a,b in zip(leaves,leaves[1:])), "broken coverage")
        for t, ref in reference.items():
            if 40 <= t <= 44:
                require(any(a <= t <= b and ids == ["Sole"] and ref["margin_m"] >= low >= .01
                            and ref["drift_m"] <= high <= .005 for a,b,ids,low,high in leaves),
                        "independent native observation outside proof")
                holdouts += int(t not in current)
    return holdouts


def exercise(exe, out):
    out.mkdir(exist_ok=False, parents=True)
    data, meter = out/"locked takes", out/"meter.json"
    worker = "blender_support_window_fixture.py"
    blender(exe, worker, "--out", data)
    blender(exe, worker, "--measure", data, "--out", meter)
    native = json.loads(meter.read_bytes())
    reports = {}

    def snapshot():
        return {p.relative_to(out).as_posix():digest(p) for p in sorted(out.rglob("*")) if p.is_file()}

    def check(label, name, expected, bounds=(10,12), profile="pair"):
        src, spec = data/(name+".blend"), data/(profile+".json")
        path = out/(label+".json")
        args = [sys.executable, "-B", HERE/"run_support.py", "--blender", exe, "--independent-keys",
                "--blend", src, "--motion-profile", spec, "--report", path]
        if bounds:
            args.extend(["--window", *map(str,bounds)])
        before = snapshot()
        proc = subprocess.run(args, capture_output=True, timeout=600)
        if expected == "REJECT":
            require(proc.returncode == 2 and not path.exists() and before == snapshot(), "invalid scope accepted")
            reports[label] = dict(status="REJECT")
            return
        require(proc.returncode == int(expected != "PASS"), label + ": " +
                proc.stderr.decode(errors="replace")[-1800:] + proc.stdout.decode(errors="replace")[-800:])
        row, summary = json.loads(path.read_bytes()), json.loads(proc.stdout)
        require(snapshot() == {**before, path.name:summary["report_sha256"]}
                and row["status"] == summary["status"] == expected and row["blender"] == "4.3.2"
                and row["rechecked"] is True and row["blend_sha256"] == digest(src)
                and row["motion_profile_sha256"] == digest(spec), label + ": wrong evidence or changed input")
        reports[label] = summary
        if not bounds:
            require(row["schema"] == "ark.support-audit-independent.v1" and "anchor_rows" not in row,
                    "legacy independent audit changed")
            return row
        _receipts(row)
        dates = [a["frame"] for a in row["anchor_rows"]]
        require(row["schema"] == "ark.support-audit-window.v1" and (row["first"],row["last"]) == bounds
                and dates == row["coverage"]["anchor_times"] and all(t < bounds[0] for t in dates)
                and len(dates)+len(row["observations"]) == row["coverage"]["observation_count"] <= 1088
                and all(bounds[0] <= f["frame"] <= bounds[1] for f in row["observations"])
                and row["coverage"]["sweep_options"]["max_probes"] ==
                1025-len(dates)-len(row["near_key_times"]), label + ": unexpected window or budget")
        return row

    old = check("legacy", "outside", "UNKNOWN", None)
    outside = check("outside", "outside", "PASS")
    z = outside["chains"]["Torso"]["locations"][2]
    require(old["model_reason"] and [p[0] for p in z] == [9,13] and outside["cuts"] == old["cuts"]
            and old["observations"] == [r for r in outside["observations"]
                                        if r["frame"] in old["coverage"]["fixed_times"]],
            "bracketing curve or original native poses lost")
    for name in ("partial", "bezier", "extend", "precision"):
        unknown = check(name, name, "UNKNOWN")
        require(unknown["model_reason"] and unknown["chains"] is None and unknown["sweep"] is None,
                "unsupported source received a bound")
    edge = check("edge", "sparse", "FAIL", (10,11))
    require(edge["witness"]["frame"] == 11-1/16384 and edge["witness"]["margin_m"] < .01
            and max(edge["near_key_times"]) < 11, "lost an inward snap at the final frame")
    chain = check("chain", "chain", "PASS", (11,12))
    require(len(chain["chains"]) == 11 and chain["coverage"]["anchor_times"] == [10]
            and 11+1/16384 in chain["near_key_times"], "missing earlier plant or first edge probe")

    long = {name:check(name, name, verdict, (40,44), "take")
            for name, verdict in (("stable","PASS"), ("slip","FAIL"), ("returned","PASS"))}
    holdouts = sum(_compare(row, native[name]) for name,row in long.items())
    slip = long["slip"]["witness"]
    require(slip["frame"] == 40 and slip["issues"] == ["contact_drift"]
            and abs(slip["max_drift_m"]-.008) < 1e-7 and holdouts > 450
            and any(f["frame"] == 37 and f["drift_m"] > .0079 for f in native["returned"]["frames"])
            and long["returned"]["timeline"]["max_drift_m"] == 0, "wrong scoped slip or excluded pose")
    replanted = check("replant", "slip", "PASS", (40,44), "replant")
    require(replanted["blend_sha256"] == long["slip"]["blend_sha256"]
            and replanted["coverage"]["anchor_times"] == [38]
            and replanted["timeline"]["max_drift_m"] == 0, "same-id replant reused the old sole")
    gap = check("gap", "stable", "UNKNOWN", (40,44), "gap")
    require(len(gap["timeline"]["gaps"]) == 2, "borrowed a sole across a gap")
    crowded = check("budget", "stable", "UNKNOWN", (20,84), "take")
    require(crowded["model_reason"] == "cut_budget", "oversized scope certified")
    check("invalid", "stable", "REJECT", (40,121), "take")
    check("repeat", "slip", "FAIL", (40,44), "take")
    require(reports["slip"]["report_sha256"] == reports["repeat"]["report_sha256"],
            "repeated observation changed")
    summary = dict(cases={k:v["status"] for k,v in reports.items()}, holdouts=holdouts,
                   first_drift_m=slip["max_drift_m"], first_witness=slip["frame"],
                   replant_drift_m=replanted["timeline"]["max_drift_m"],
                   outside_lower_m=outside["sweep"]["min_margin_m"], edge_witness=edge["witness"]["frame"])
    files = snapshot()
    with (out/"manifest.json").open("xb") as stream:
        stream.write(encode(dict(schema="ark.support-window.smoke.v1", summary=summary,
                                 reports=reports, files=files)))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for controls and evidence")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
