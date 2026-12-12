"""Check two evaluated surface regions at specified times in a trusted .blend."""
import argparse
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
    from . import blender_surface, surface
    from .run import read_input
else:
    import blender_surface
    import surface
    from run import read_input


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pair(items):
    return isinstance(items, list) and len(items) == 2


def xyz(point):
    return (isinstance(point, list) and len(point) == 3 and
            all(type(v) in (int, float) and abs(v) <= surface.MAX_COORD_M for v in point))


def check_sample(row):
    """Verify verdict shape, and replay the reported crossing on its two triangles."""
    require(isinstance(row, dict) and row.keys() == {
        "frame", "evaluated_frame", "surface", "face_indices", "witness_triangles_m",
        "topology_sha256", "geometry_sha256", "bounds_m"}, "unexpected surface sample fields")
    result = row["surface"]
    require(isinstance(result, dict) and result.keys() == {
        "status", "reason", "triangle_counts", "tested_pairs", "aabb_candidates",
        "triangle_indices", "witness_m", "separating_axis"}, "unexpected measurement fields")
    counts = result["triangle_counts"]
    require(pair(counts) and all(type(n) is int and 1 <= n <= surface.MAX_TRIANGLES for n in counts),
            "invalid triangle counts")
    tested, candidates = result["tested_pairs"], result["aabb_candidates"]
    require(type(tested) is int and type(candidates) is int and 0 <= candidates <= tested
            and tested <= min(surface.MAX_PAIRS, math.prod(counts)) and candidates <= surface.MAX_CANDIDATES,
            "invalid triangle work counters")
    for key in ("topology_sha256", "geometry_sha256"):
        hashes = row[key]
        require(pair(hashes) and all(re.fullmatch("[0-9a-f]{64}", h) for h in hashes), "invalid region hashes")
    bounds = row["bounds_m"]
    require(pair(bounds) and all(pair(b) and all(map(xyz, b)) and
                                all(lo <= hi for lo, hi in zip(*b)) for b in bounds), "invalid region bounds")
    status, reason = result["status"], result["reason"]
    indices, point, axis = result["triangle_indices"], result["witness_m"], result["separating_axis"]
    faces, triangles = row["face_indices"], row["witness_triangles_m"]
    if status == "FAIL":
        require(reason == "transverse_intersection" and axis is None and xyz(point) and candidates > 0
                and pair(faces) and all(type(i) is int and i >= 0 for i in faces)
                and pair(indices) and all(type(i) is int and 0 <= i < n for i, n in zip(indices, counts))
                and pair(triangles), "invalid surface witness")
        replay = surface.audit_sample([triangles[0]], [triangles[1]])
        require(replay["status"] == "FAIL" and replay["witness_m"] == point, "cannot replay surface witness")
        for triangle, (lo, hi) in zip(triangles, bounds):
            require(all(a <= v <= b for p in triangle for a, v, b in zip(lo, p, hi)),
                    "witness outside region bounds")
        return
    require(faces is None and indices is None and triangles is None and point is None, "unexpected witness")
    if status == "PASS":
        require(reason == "separating_axis" and xyz(axis) and any(axis) and not tested
                and all(type(v) is int and abs(v) <= 1 for v in axis), "missing separating direction")
        # XYZ separation is independently checkable from the two region boxes.
        # A diagonal projection needs the actual vertices, not box corners.
        if axis.count(0) == 2:
            i = next(i for i, v in enumerate(axis) if v)
            left, right = bounds if axis[i] == 1 else reversed(bounds)
            require(left[1][i] < right[0][i], "separating direction contradicts bounds")
    else:
        require(status == "UNKNOWN" and axis is None and reason in {
            "unresolved_overlap", "degenerate_triangle", "pair_budget", "candidate_budget"},
            "invalid unresolved sample")


def check_receipt(report, profile, blend_hash, profile_hash):
    require(isinstance(report, dict) and report.keys() == {
        "schema", "blender", "scene", "fps", "scope", "blend_sha256", "profile_sha256",
        "regions", "status", "samples"}, "unexpected surface report fields")
    require(all(isinstance(report[k], str) and report[k] for k in ("blender", "scene"))
            and type(report["fps"]) is int and report["fps"] > 0, "missing Blender metadata")
    require(report["schema"] == "ark.surface.report.v1"
            and report["scope"] == blender_surface.SCOPE and report["regions"] == profile["regions"]
            and report["blend_sha256"] == blend_hash and report["profile_sha256"] == profile_hash,
            "unexpected surface report or source mismatch")
    samples = report["samples"]
    require(isinstance(samples, list) and len(samples) == len(profile["frames"]), "incomplete coverage")
    previous = float("-inf")
    for row, expected in zip(samples, profile["frames"]):
        frame, actual = row["frame"], row["evaluated_frame"]
        require(type(frame) in (int, float) and frame == expected and type(actual) in (int, float)
                and abs(actual - frame) <= blender_surface.FRAME_TOLERANCE and actual > previous
                and math.floor(actual) == math.floor(frame) and math.ceil(actual) == math.ceil(frame),
                "unexpected sample time")
        previous = actual
        check_sample(row)
        require(row["topology_sha256"] == samples[0]["topology_sha256"] and
                row["surface"]["triangle_counts"] == samples[0]["surface"]["triangle_counts"],
                "unstable region topology")
    states = {s["surface"]["status"] for s in samples}
    verdict = "FAIL" if "FAIL" in states else "UNKNOWN" if "UNKNOWN" in states else "PASS"
    require(report["status"] == verdict, "inconsistent aggregate verdict")


def measure(exe, blend, profile_path):
    require(blend.suffix.lower() == ".blend" and blend.is_file() and not blend.is_symlink(),
            "expected a regular .blend file")
    profile, profile_hash = read_input(profile_path)
    blender_surface.validate_profile(profile)
    blend_hash = blender_surface.digest(blend)
    with tempfile.TemporaryDirectory(prefix="ark-surface-") as folder:
        staged = Path(folder) / "sampled.json"
        worker = Path(__file__).resolve().with_name("blender_surface.py")
        subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                        "--python-exit-code", "1", "-P", str(worker), "--", "--blend", str(blend),
                        "--profile", str(profile_path), "--report", str(staged)],
                       check=True, timeout=180, stdout=sys.stderr)
        report, _ = read_input(staged)
    check_receipt(report, profile, blend_hash, profile_hash)
    require(blender_surface.digest(blend) == blend_hash and blender_surface.digest(profile_path) == profile_hash,
            "input changed while sampling")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blend", type=Path, required=True, help="trusted self-contained .blend")
    parser.add_argument("--profile", type=Path, required=True, help="ark.surface.profile.v1 JSON")
    parser.add_argument("--report", type=Path, required=True, help="new .json report (never overwritten)")
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    args = parser.parse_args(argv)
    try:
        out = args.report
        require(out.suffix.lower() == ".json" and out.parent.is_dir() and not out.exists()
                and not out.is_symlink(), "expected a new .json report in an existing directory")
        report = measure(args.blender, args.blend.absolute(), args.profile.absolute())
        data = (json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        with out.open("xb") as stream:
            stream.write(data)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, RecursionError, subprocess.SubprocessError) as exc:
        print(f"motion surfaces: {exc}", file=sys.stderr)
        return 2

    def frames(status):
        return [s["frame"] for s in report["samples"] if s["surface"]["status"] == status]

    print(json.dumps({"status": report["status"], "scope": report["scope"], "failed_frames": frames("FAIL"),
                      "unknown_frames": frames("UNKNOWN"), "report_sha256": hashlib.sha256(data).hexdigest()}))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
