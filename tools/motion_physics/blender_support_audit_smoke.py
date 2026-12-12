"""Read-only support CLI smoke: loaded reaches, replanting and actual native failures."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from blender_smoke import HERE, close, digest, require
from repair_key import blender, encode


def _frames(report):
    return {row["frame"]: row for row in report["timeline"]["frames"]}


def _hidden(report, native, t, regular_margin, hidden_margin):
    """Compare with a uniform 129-pose grid and replay the missed pose."""
    witness = report["witness"]
    measured = {r["frame"]: r for r in native["frames"] if r["kg"] == 20}
    regular = [r["margin_m"] for f, r in measured.items() if not f*64 % 1]
    require(report["blend_sha256"] == native["blend_sha256"] and len(regular) == 129
            and min(regular) > .01 and t*64 % 1 and t in report["adaptive"]
            and witness == report["sweep"]["witness"] and witness["frame"] == t
            and witness["issues"] == ["outside_margin"] and _frames(report)[t]["source"] == "adaptive",
            "expected a measured support failure missed by every regular probe")
    close(min(regular), regular_margin)
    close(witness["margin_m"], hidden_margin)
    close(measured[t]["margin_m"], hidden_margin)
    close(math.dist(witness["com_m"], measured[t]["com_m"]), 0)
    return dict(frame=t, regular_min_m=min(regular), margin_m=witness["margin_m"])


def _safe(report, native, kg, expected):
    proof = report["sweep"]
    require(report["blend_sha256"] == native["blend_sha256"] and proof["status"] == "PASS"
            and [(a, b, contacts) for a, b, contacts, *_ in proof["leaves"]] ==
            [(10, 11, ["Foot.L.edge", "Foot.R"]), (11, 12, ["Foot.L.flat", "Foot.R"])],
            "wrong interval or endpoint-only plant leaked into the sweep")
    close(proof["min_margin_m"], expected)
    times = set(_frames(report))
    holdouts = 0
    for row in native["frames"]:
        t = row["frame"]
        if row["kg"] == kg and t not in times:
            lower = proof["leaves"][int(t)-10][3]
            require(row["margin_m"] >= lower >= .01, "native holdout below certified bound")
            holdouts += 1
    require(holdouts == 252, "expected 257 native probes minus five fixed audit times")
    return holdouts


def _plants(good, slip, gap, long):
    proof = good["sweep"]
    require(len(proof["leaves"]) == 63 and good["cuts"] == list(range(10, 74))
            and len(_frames(good)) == 127 and _frames(good)[24]["active_contacts"] ==
            ["Foot.L", "Foot.R", "Transfer"], "lost support across long clip")
    close(proof["min_margin_m"], .09998)
    close(proof["max_drift_m"], .00402)
    for report, time, start, drift in ((good, 24, 10, .004), (good, 26, 26, 0.),
                                       (good, 73, 26, .004), (slip, 70, 26, .012)):
        frame = _frames(report)[time]
        foot, = [d for d in frame["contact_drifts"] if d["id"] == "Foot.L"]
        require(foot["start"] == start and frame["source"] == "integer", "wrong replant anchor")
        close(foot["distance_m"], drift)
        close(foot["delta_m"][0], -drift)
    # The proof examines cuts before midpoints. The timeline must still
    # identify the earliest measured violation, not the first one visited.
    require(slip["witness"]["issues"] == ["contact_drift"] and slip["witness"]["frame"] == 69.5
            and slip["sweep"]["witness"]["frame"] == 70, "lost earlier drift witness")
    require(gap["timeline"]["gaps"] == [dict(start=24, end=25, active_contacts=[], reason="no_support")]
            and _frames(gap)[24.5]["margin_m"] is None and gap["sweep"]["status"] == "UNKNOWN"
            and all(row["ok"] for t, row in _frames(gap).items() if not t % 1),
            "unsupported open interval passed or mislabeled as a violation")
    require(long["model_reason"] == "cut_budget" and long["sweep"] is None and len(_frames(long)) == 129
            and all(row["ok"] for row in _frames(long).values()), "expected diagnostic-only 65th frame")


def exercise(exe, out):
    out.mkdir(parents=True, exist_ok=False)
    fixtures, meter = out / "locked takes", out / "oracle.json"
    script = "blender_support_audit_fixture.py"
    blender(exe, script, "--out", fixtures)
    blender(exe, script, "--out", meter, "--measure", fixtures)
    native = json.loads(meter.read_bytes())
    cases = {}

    def snapshot():
        return {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}

    def attempt(name, take, profile, status):
        scene, motion = fixtures / (take+".blend"), fixtures / (profile+".json")
        report = out / (name+".json")
        cmd = [sys.executable, "-B", HERE / "run_support.py", "--blender", exe, "--blend", scene,
               "--motion-profile", motion, "--report", report]
        before = snapshot()
        result = subprocess.run(cmd, capture_output=True, timeout=600)
        code = 2 if status is None else int(status != "PASS")
        require(result.returncode == code, name + ": " + result.stderr.decode(errors="replace")[-1800:])
        if status is None:
            require(snapshot() == before, "invalid invocation left or overwrote an artifact")
            return
        row, summary = json.loads(report.read_bytes()), json.loads(result.stdout)
        require(row["schema"] == "ark.support-audit.v1" and row["status"] == summary["status"] == status
                and row["reason"] == summary["reason"] and row["rechecked"] is True
                and row["blend_sha256"] == digest(scene) and row["motion_profile_sha256"] == digest(motion)
                and snapshot() == {**before, report.name: summary["report_sha256"]},
                name + ": incorrect status, stale hashes, changed input or extra artifact")
        timeline = row["timeline"]
        require(row["witness"] == timeline["witness"] and bool(row["witness"]) == (status == "FAIL")
                and (status != "PASS" or (row["sweep"]["status"] == "PASS"
                                         and timeline["status"] == "CLEAR_AT_SAMPLES")),
                name + ": mismatched native and model verdicts")
        frames, cuts = _frames(row), row["cuts"]
        mandatory = set(cuts) | {(a+b)/2 for a, b in zip(cuts, cuts[1:])}
        coverage = row["coverage"]
        require(coverage["collision"] == coverage["locks"] == "NOT_TESTED"
                and coverage["edits"] == "NOT_APPLICABLE" and row["scope"] == summary["scope"]
                and coverage["fixed_times"] == sorted(mandatory)
                and list(frames) == sorted(mandatory | set(row["adaptive"]))
                and list(frames) == [r["frame"] for r in row["observations"]]
                and len(frames) == len(timeline["frames"]) == summary["observations"] and row["fps"] == 24
                and all(f["time_s"] == (t-10)/24 for t, f in frames.items()),
                name + ": incomplete or mislabeled timeline")
        if status == "FAIL":
            require(row["witness"]["observed"] in row["observations"]
                    and summary["witness_frame"] == row["witness"]["frame"],
                    name + ": witness does not identify a measured row")
        cases[name] = summary
        return row

    heavy = attempt("heavy", "reach", "heavy", "FAIL")
    turn = attempt("turn", "turn", "tip", "FAIL")
    witnesses = dict(reach=_hidden(heavy, native["reach"], 11-1/128, .01025, .009575),
                     turn=_hidden(turn, native["turn"], 11-3/1024, .012044825, .009))
    frame = _frames(heavy)
    close(frame[11]["margin_m"], .0136)
    close(frame[10.5]["vertical_share_bounds"]["Foot.L.edge"][0], (.0432+.02)/(.0953+.02))
    close(frame[11-1/128]["delta_com_xy_m"][0], -.000425)
    light = attempt("light", "reach", "light", "PASS")
    short = attempt("short", "short", "heavy", "PASS")
    require(heavy["blend_sha256"] == light["blend_sha256"]
            and (heavy["timeline"]["total_kg"], light["timeline"]["total_kg"]) == (80, 72),
            "expected identical saved take with different declared load")
    holdouts = _safe(light, native["reach"], 12, .03768) + _safe(short, native["short"], 20, .01128)

    _plants(attempt("plants", "walk64", "plants64", "PASS"), attempt("slip", "slip", "plants64", "FAIL"),
            attempt("gap", "walk64", "gap", "UNKNOWN"), attempt("long", "walk65", "plants65", "UNKNOWN"))
    clear = attempt("ease", "ease", "fixed", "UNKNOWN")
    bad = attempt("ease-slip", "ease-slip", "fixed", "FAIL")
    require(clear["timeline"]["status"] == "CLEAR_AT_SAMPLES" and clear["sweep"] is bad["sweep"] is None
            and clear["model_reason"] and clear["model_reason"] == bad["model_reason"]
            and bad["witness"]["frame"] == 10.25 and bad["witness"]["issues"] == ["contact_drift"]
            and _frames(bad)[10.25]["source"] == "key", "lost native evidence on an unsupported channel")
    close(bad["witness"]["max_drift_m"], .008)

    attempt("light", "reach", "heavy", None)  # existing report, other inputs
    attempt("wrong-window", "reach", "plants64", None)
    attempt("again", "reach", "light", "PASS")
    require(cases["again"]["report_sha256"] == cases["light"]["report_sha256"], "replay changed report")
    # A second process must not accept a handpicked, integer-only replay.
    times, missing = out / "incomplete.json", out / "missing.json"
    with times.open("xb") as stream:
        stream.write(encode([10, 11, 12]))
    files = snapshot()
    cmd = [exe, "-b", "--factory-startup", "--disable-autoexec", "-t", "1", "--python-exit-code", "1",
           "-P", HERE / "blender_support_audit.py", "--", "--times", times, "--report", missing,
           "--motion-profile", fixtures / "heavy.json", "--blend", fixtures / "reach.blend"]
    rejected = subprocess.run(cmd, timeout=180, capture_output=True)
    require(rejected.returncode == 1 and b"replay times" in rejected.stdout + rejected.stderr
            and snapshot() == files, "incomplete replay not rejected")
    summary = dict(cases={k: v["status"] for k, v in cases.items()}, witnesses=witnesses,
                   lower_margin_m=[r["sweep"]["min_margin_m"] for r in (light, short)], holdouts=holdouts)
    with (out / "manifest.json").open("xb") as stream:
        stream.write(encode(dict(schema="ark.support-audit.smoke.v1", summary=summary, reports=cases,
                                 files=files)))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory for original takes and evidence")
    args = parser.parse_args()
    print(json.dumps(exercise(args.blender, args.out.absolute())))
