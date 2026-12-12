"""Exercise independent support keys on saved takes, with a separate native meter."""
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
    """Rebuild both immutable worker records from the final evidence."""
    receipt = {k: row[k] for k in ("chains", "blend_sha256", "motion_profile_sha256", "blender", "scene",
                                   "armature", "action", "fps", "gravity_m_s2", "first", "last", "channels",
                                   "cuts", "model_reason", "adaptive", "near_key_times")}
    receipt.update(schema="ark.support-native-independent.v1", frames=row["observations"])
    for field in ("native_sha256", "replay_sha256"):
        require(hashlib.sha256(encode(receipt)).hexdigest() == row[field], "changed worker evidence")
        receipt["adaptive"] = []


def _compare(row, meter):
    actual = {r["frame"]: r for r in meter["frames"]}
    seen = {r["frame"]: r for r in row["observations"]}
    require(meter["blend_sha256"] == row["blend_sha256"] and set(row["near_key_times"]) <= actual.keys(),
            "wrong native meter inputs or missing snap probes")
    for frame in row["timeline"]["frames"]:
        t = frame["frame"]
        if t in actual:
            require(actual[t]["tip"] == seen[t]["bones"]["Load"]["tail"]
                    and abs(actual[t]["margin_m"]-frame["margin_m"]) < 1e-12
                    and abs(actual[t]["drift_m"]-frame["max_drift_m"]) < 1e-12,
                    "native meter disagrees with replay")
    if row["status"] == "PASS":
        leaves = row["sweep"]["leaves"]
        require(leaves[0][0] == 10 and leaves[-1][1] == 12 and all(
            a[1] == b[0] for a,b in zip(leaves, leaves[1:])), "broken support coverage")
        for t, frame in actual.items():
            require(any(a <= t <= b and ids == ["Sole"] and frame["margin_m"] >= lo >= .01
                        and frame["drift_m"] <= hi <= .005 for a,b,ids,lo,hi in leaves),
                    "direct native reading outside support bounds")
    return len(actual.keys() - seen.keys())


def exercise(exe, out):
    out.mkdir(exist_ok=False, parents=True)
    data, meter = out / "locked takes", out / "native meter.json"
    worker = "blender_support_independent_fixture.py"
    blender(exe, worker, "--out", data)
    blender(exe, worker, "--out", meter, "--measure", data)
    native = json.loads(meter.read_bytes())
    reports = {}

    def snapshot():
        return {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}

    def audit(label, name, expected, flag="--independent-keys"):
        scene, motion = data / (name+".blend"), data / "pair.json"
        path = out / (label+".json")
        args = [sys.executable, "-B", HERE / "run_support.py", "--blender", exe, "--blend", scene,
                "--motion-profile", motion, "--report", path, flag]
        before = snapshot()
        proc = subprocess.run(args, capture_output=True, timeout=600)
        if expected == "REJECT":
            require(proc.returncode == 2 and snapshot() == before and not path.exists()
                    and b"unmapped time" in proc.stderr, "time remapping should block collection")
            reports[label] = dict(status=expected)
            return
        require(proc.returncode == int(expected != "PASS"), label + ": " +
                proc.stderr.decode(errors="replace")[-1600:] + proc.stdout.decode(errors="replace")[-800:])
        row, summary = json.loads(path.read_bytes()), json.loads(proc.stdout)
        require(snapshot() == {**before, path.name: summary["report_sha256"]}
                and row["rechecked"] is True and row["blender"] == "4.3.2"
                and row["status"] == summary["status"] == expected
                and row["blend_sha256"] == digest(scene) and row["motion_profile_sha256"] == digest(motion),
                label + ": unexpected verdict, stale evidence or changed inputs")
        reports[label] = summary
        if flag == "--independent-keys":
            require(row["schema"] == "ark.support-audit-independent.v1", "wrong independent model")
            _receipts(row)
            near = row["near_key_times"]
            require(len(row["adaptive"])+len(near) <= 1025 and row["coverage"]["observation_count"] <= 1088
                    and set(near) <= set(row["coverage"]["fixed_times"])
                    and not set(near).intersection(row["adaptive"]), "wrong probe budget or provenance")
        else:
            require(row["schema"] == "ark.support-audit-chains.v1" and "near_key_times" not in row,
                    "legacy chain policy changed")
        return row

    old = audit("old", "sparse", "UNKNOWN", "--rigid-chains")
    sync = audit("sync", "sync", "PASS", "--rigid-chains")
    sparse = audit("sparse", "sparse", "FAIL")
    tight = audit("tight", "tight", "UNKNOWN")
    chain = audit("chain", "chain", "PASS")
    slip = audit("slip", "slip", "FAIL")
    for name, row in (("sparse",sparse),("tight",tight),("slip",slip)):
        _compare(row, native[name])
    holdouts = _compare(chain, native["chain"])
    observed = native["sparse"]["frames"]
    regular = [v["margin_m"] for v in observed if v["regular"]]
    micro = [v["margin_m"] for v in observed if v["micro"]]
    require(len(regular) == 167 and min(regular) > .01049 and len(micro) == 291
            and sum(x < .01 for x in micro) == 72 and min(micro) < .00892
            and min(v["margin_m"] for v in native["sync"]["frames"]) > .01049
            and sync["sweep"]["min_margin_m"] > .01047, "wrong positive or negative snap control")
    witness = sparse["witness"]
    require(witness["frame"] == 11-1/16384 and witness["issues"] == ["outside_margin"]
            and abs(witness["margin_m"]-.009523436427116394) < 1e-12
            and sparse["sweep"]["max_additional_error_m"] <= 1e-5
            and len(sparse["near_key_times"]) == 6
            and old["observations"] == [r for r in sparse["observations"]
                                      if r["frame"] in old["coverage"]["fixed_times"]],
            "expected a two-process near-key witness and unchanged original samples")
    require(tight["reason"] == "phase_reserve" and tight["timeline"]["status"] == "CLEAR_AT_SAMPLES"
            and tight["sweep"]["phase_bounds"][1]["com_m"] == 32/4096
            and min(v["margin_m"] for v in native["tight"]["frames"]) > .01,
            "a saturated allowance is not a native failure or a certificate")
    require(len(chain["chains"]) == 11 and chain["chains"]["Load"]["parent"] == "Link6"
            and len(chain["near_key_times"]) == 10 and holdouts > 400
            and chain["sweep"]["max_additional_error_m"] <= 1e-5
            and slip["witness"]["issues"] == ["contact_drift"]
            and abs(slip["witness"]["max_drift_m"]-.008) < 1e-7, "missing chain or vertical drift")
    for name in ("outside", "partial", "extend", "bezier", "muted", "modifier", "precision"):
        r = audit(name, name, "UNKNOWN")
        require(r["model_reason"] and r["sweep"] is r["chains"] is None and r["near_key_times"] == []
                and (name != "precision" or r["model_reason"] == "time_precision"),
                "ineligible timing/channel must remain diagnostic-only")
    audit("remap", "remap", "REJECT")
    audit("again", "sparse", "FAIL")
    require(reports["sparse"]["report_sha256"] == reports["again"]["report_sha256"],
            "same take did not reproduce the witness")
    summary = dict(cases={k: v["status"] for k,v in reports.items()}, holdouts=holdouts,
                   regular_min_m=min(regular), micro_min_m=min(micro),
                   witness_frame=witness["frame"], witness_m=witness["margin_m"],
                   chain_lower_m=chain["sweep"]["min_margin_m"], chain_upper_m=chain["sweep"]["max_drift_m"],
                   vertical_slip_m=slip["witness"]["max_drift_m"])
    files = snapshot()
    with (out / "manifest.json").open("xb") as stream:
        stream.write(encode(dict(schema="ark.support-independent.smoke.v1", summary=summary,
                                 reports=reports, files=files)))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for original takes and evidence")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
