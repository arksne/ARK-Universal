"""Audit world-space animation samples; never modify a rig, pose or input."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__:
    from .collision import analyze_collisions
    from .support import audit_support
else:
    from collision import analyze_collisions
    from support import audit_support


MAX_BYTES = 16 * 1024 * 1024
MAX_STEP_M = .05
REQUIRED = {"schema", "units", "fps", "frames", "mass_segments", "contacts",
            "capsules", "collision_options"}
OPTIONAL = {"support_options", "allowed_pairs", "locked_frames", "locked_bones"}


def _object(items):
    doc = dict(items)
    if len(doc) != len(items):
        raise ValueError("duplicate JSON key")
    return doc


def _reject_constant(_):
    raise ValueError("non-finite JSON number")


def read_input(path):
    if path.suffix.lower() != ".json" or path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular .json file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("input exceeds 16 MiB")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                      parse_constant=_reject_constant)
    return data, hashlib.sha256(raw).hexdigest()


def _point(value):
    if (not isinstance(value, list) or len(value) != 3
            or not all(type(x) in (int, float) and -1e4 <= x <= 1e4 for x in value)):
        raise ValueError("expected world XYZ coordinates in metres within ±10000")


def _check_document(doc):
    if not isinstance(doc, dict) or not REQUIRED <= doc.keys() <= REQUIRED | OPTIONAL:
        raise ValueError("missing or unexpected motion-physics fields")
    if doc["schema"] != "ark.motion-physics.v1" or doc["units"] != "m":
        raise ValueError("expected ark.motion-physics.v1 in world metres (Z up)")
    if type(doc["fps"]) not in (int, float) or not .001 <= doc["fps"] <= 1000:
        raise ValueError("expected fps between 0.001 and 1000")
    opts = doc["collision_options"]
    if (not isinstance(opts, dict) or "interpolation" not in opts
            or opts.keys() - {"interpolation", "clearance_m"}):
        raise ValueError("declare collision interpolation and optional clearance_m")
    frames = doc["frames"]
    if not isinstance(frames, list) or not 2 <= len(frames) <= 600:
        raise ValueError("expected 2–600 contiguous samples")
    names = None
    indices = set()
    for row in frames:
        if not isinstance(row, dict) or row.keys() != {"frame", "bones", "contacts"}:
            raise ValueError("each sample requires frame, bones and contacts")
        if type(row["frame"]) is not int or abs(row["frame"]) > 1e6:
            raise ValueError("expected an integer frame within ±1000000")
        indices.add(row["frame"])
        bones = row["bones"]
        if not isinstance(bones, dict) or not 1 <= len(bones) <= 512:
            raise ValueError("expected 1–512 bone tracks")
        if names is not None and bones.keys() != names:
            raise ValueError("bone names must remain constant")
        names = bones.keys()
        for endpoints in bones.values():
            if not isinstance(endpoints, dict) or endpoints.keys() != {"head", "tail"}:
                raise ValueError("expected head and tail on every bone")
            _point(endpoints["head"])
            _point(endpoints["tail"])
        if not isinstance(row["contacts"], dict):
            raise ValueError("expected a contact marker map")
        for markers in row["contacts"].values():
            if not isinstance(markers, list):
                raise ValueError("expected an ordered marker list")
            for point in markers:
                _point(point)
    for key, allowed, kind in (("locked_frames", indices, int), ("locked_bones", names, str)):
        values = doc.get(key, [])
        if (not isinstance(values, list) or len(values) > len(allowed)
                or any(type(v) is not kind or v not in allowed for v in values)
                or len(values) != len(set(values))):
            raise ValueError(f"expected unique, sampled {key}")


def _status(*states):
    if "FAIL" in states:
        return "FAIL"
    return "PASS" if all(s == "PASS" for s in states) else "UNKNOWN"


def _support_status(support):
    if support["ok"]:
        return "PASS"
    if any(set(row["issues"]) - {"no_support", "degenerate_support"}
           for row in support["frames"]):
        return "FAIL"
    return "UNKNOWN"


def _hints(doc, support, collision):
    """Bound first-step targets only. Never turn a COM constraint into a bone edit."""
    locked = set(doc.get("locked_bones", []))
    fixed = set(doc.get("locked_frames", []))
    hints = []
    for finding in collision["findings"]:
        move = finding.pop("correction", None)
        if not move or move["direction"] is None:
            continue
        bone, direction = move["bone"], move["direction"]
        if bone in locked:
            a, b = finding["pair"]
            bone = b if bone == a else a
            if bone in locked:
                continue
            direction = [-d for d in direction]
        frame = finding["frame"]
        if {math.floor(frame), math.ceil(frame)} & fixed:
            continue
        # A tiny extra gap avoids aiming exactly at an unresolved tangency.
        step = min(MAX_STEP_M, move["minimum_shift_m"] + .0001)
        hints.append({"kind": "separate_at_witness", "frame": frame, "bone": bone,
                      "delta_m": [d * step for d in direction]})
    if any(item["bone"] not in locked for item in doc["mass_segments"]):
        for row in support["frames"]:
            delta = row["delta_com_xy_m"]
            if row["frame"] in fixed or not delta or "outside_margin" not in row["issues"]:
                continue
            factor = MAX_STEP_M / max(MAX_STEP_M, math.hypot(*delta))
            hints.append({"kind": "target_com_xy", "frame": row["frame"],
                          "delta_m": [d * factor for d in delta]})
    return hints


def analyze(document):
    """Validate a decoded JSON clip and return diagnostics for this clip only."""
    _check_document(document)
    frames = document["frames"]
    support = audit_support(frames, document["mass_segments"], document["contacts"],
                            document.get("support_options", {}))
    support["status"] = _support_status(support)
    collision = analyze_collisions(frames, document["capsules"], document.get("allowed_pairs", []),
                                   **document["collision_options"])
    covered = {item["bone"] for item in document["capsules"]}
    collision["ignored_bones"] = sorted(frames[0]["bones"].keys() - covered)
    first, last = frames[0]["frame"], frames[-1]["frame"]
    return {
        "schema": "ark.motion-physics-report.v1",
        "status": _status(support["status"], collision["status"]),
        "profile": {k: v for k, v in document.items() if k != "frames"},
        "first_frame": first, "last_frame": last,
        "duration_s": (last - first) / document["fps"],
        "support": support, "collision": collision,
        "hints": _hints(document, support, collision),
        "hint_policy": "Advisory targets only. Respect locks and planted contacts; resample and recheck.",
        "max_step_m": MAX_STEP_M,
        "scope": "Sampled static balance and declared capsule sweeps only; not mesh or dynamic proof.",
        "comparison": None,
    }


def compare(clip, report, baseline, digest):
    """Bind a candidate to independently audited samples under the same profile."""
    before = analyze(baseline)
    fs, source = clip["frames"], baseline["frames"]
    if (report["profile"] != before["profile"] or len(fs) != len(source)
            or fs[0]["frame"] != source[0]["frame"]
            or fs[0]["bones"].keys() != source[0]["bones"].keys()):
        raise ValueError("baseline profile, frame range or tracked bones differ")

    fixed = set(clip.get("locked_frames", []))
    locked = clip.get("locked_bones", [])
    anchors = {(c["start"], c["id"]) for c in clip["contacts"]}
    violations = []
    changed = 0
    for current, original in zip(fs, source):
        frame = current["frame"]
        if frame in fixed and current != original:
            violations.append({"frame": frame, "kind": "locked_frame"})
        for bone in locked:
            if current["bones"][bone] != original["bones"][bone]:
                violations.append({"frame": frame, "kind": "locked_bone", "bone": bone})
        for name, marks in current["contacts"].items():
            if marks != original["contacts"][name]:
                changed += 1
                if (frame, name) in anchors:
                    violations.append({"frame": frame, "kind": "contact_anchor", "id": name})

    report["comparison"] = {
        "status": "FAIL" if violations else "PASS",
        "baseline_sha256": digest, "baseline_status": before["status"],
        "baseline_min_margin_m": before["support"]["min_margin_m"],
        "baseline_max_drift_m": before["support"]["max_drift_m"],
        "baseline_max_sampled_penetration_m": before["collision"]["max_sampled_penetration_m"],
        "locked_frame_samples": len(fixed), "locked_bone_samples": len(locked) * len(fs),
        "contact_anchor_samples": len(anchors), "changed_contact_samples": changed,
        "violation_count": len(violations), "violations": violations[:32],
    }
    report["status"] = _status(report["status"], report["comparison"]["status"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", type=Path, required=True, help="sampled clip JSON")
    parser.add_argument("--baseline", type=Path, help="original clip for lock and profile comparison")
    parser.add_argument("--report", type=Path, required=True, help="new .json report (never overwritten)")
    args = parser.parse_args(argv)
    try:
        if args.report.suffix.lower() != ".json" or args.report.exists():
            raise ValueError("expected a new .json report path")
        clip, digest = read_input(args.input)
        report = analyze(clip)
        report["input_sha256"] = digest
        if args.baseline is not None:
            compare(clip, report, *read_input(args.baseline))
        data = (json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
        with args.report.open("xb") as stream:
            stream.write(data)
    except (OSError, ValueError, ArithmeticError, RecursionError) as exc:
        print(f"motion physics: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "support": report["support"]["status"],
                      "collision": report["collision"]["status"],
                      "report_sha256": hashlib.sha256(data).hexdigest()}, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
