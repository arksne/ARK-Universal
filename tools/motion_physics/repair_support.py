"""Validate fresh support-sweep receipts; no receipts are read from the user."""
import json
import math

if __package__:
    from . import keyed_sweep
    from .repair_policy import LIMIT
    from .run_surface import require
else:
    import keyed_sweep
    from repair_policy import LIMIT
    from run_surface import require


SUPPORT_SCOPE = ("Native key checks and a synchronized rigid-region sweep, plus a bound for "
                 "profiled static COM clearance and marker drift under a rigid root model. "
                 "Not continuous native playback, dynamic stability or contact detection.")
_HASHES = {"blend_sha256", "spec_sha256", "motion_profile_sha256", "surface_profile_sha256"}
_FIELDS = _HASHES | {"schema", "scope", "blender", "first", "last", "cuts", "reserve_m", "tracks",
                     "status", "reason", "probes", "intervals", "leaves", "min_margin_m", "max_drift_m",
                     "witness", "max_probe_error_m", "unresolved_interval"}


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _tracks(tracks, motion, cuts, spec, ordinate, rigid):
    names = {s["bone"] for s in motion["mass_segments"] + motion["contacts"]}
    require(type(tracks) is dict and tracks.keys() == names, "incomplete support model")
    for name, track in tracks.items():
        require(type(track) is dict and track.keys() == {"axis", "length_m", "angles_rad"}
                and type(track["axis"]) is int and 0 <= track["axis"] <= 2
                and _number(track["length_m"]) and 0 < track["length_m"] <= 10
                and type(track["angles_rad"]) is list and len(track["angles_rad"]) == len(cuts)
                and all(_number(a) and abs(a) <= 2*LIMIT["rotation_euler"] for a in track["angles_rad"]),
                "unexpected support root or angle history")
        if spec["channel"] == "rotation_euler" and spec["bone"] == name:
            require(track["axis"] == "XYZ".index(spec["axis"])
                    and track["angles_rad"][cuts.index(spec["frame"])] == ordinate,
                    "support model used the wrong angular key")
        if rigid and name in rigid["bones"]:
            i = rigid["bones"].index(name)
            require(track["angles_rad"] == [angles[i] for angles in rigid["angles_rad"]],
                    "support and region model angles disagree")


def _cover(row, motion, cuts, keyed):
    leaves = row["leaves"]
    require(row["reason"] == "support_chord_bound" and row["witness"] is row["unresolved_interval"] is None
            and type(leaves) is list and row["probes"] == len(leaves)+1 >= len(cuts),
            "incomplete support sweep")
    options = motion["support_options"]
    by_time = {f["frame"]: f for f in keyed["frames"]}
    cursor = cuts[0]
    for leaf in leaves:
        require(type(leaf) is list and len(leaf) == 5, "invalid support leaf")
        a, b, active, lower, upper = leaf
        require(a == cursor and keyed_sweep.span(a, b, cuts) and active
                and active == sorted(c["id"] for c in motion["contacts"] if c["start"] <= a and b <= c["end"])
                and _number(lower) and lower >= options.get("min_margin_m", 0.)
                and _number(upper) and row["reserve_m"] <= upper <= options.get("max_drift_m", .005),
                "invalid interval, planted set or clearance/drift bound")
        # An additional contact at a switch can only enlarge the hull,
        # but its drift need not be bounded by this particular open span.
        for t in (a, b):
            if t in by_time:
                sample = by_time[t]
                require(_number(sample["margin_m"]) and lower <= sample["margin_m"] + 1e-5
                        and _number(sample["max_drift_m"]) and (sorted(sample["active_contacts"]) != active
                            or upper >= sample["max_drift_m"] - 1e-5), "support leaf contradicts native sample")
        cursor = b
    minimum, maximum = row["min_margin_m"], row["max_drift_m"]
    require(cursor == cuts[-1] and _number(minimum) and minimum == min(x[3] for x in leaves)
            and _number(maximum) and maximum == max(x[4] for x in leaves), "support extrema or coverage changed")
    # Each new marker starts at zero drift; every older one was covered
    # on an incident span. All cuts must have independent measurements.
    require(all(t in by_time and maximum >= by_time[t]["max_drift_m"] - 1e-5 for t in cuts),
            "support bounds contradict independent native samples")


def _witness(row, motion, cuts, frames):
    if __package__:
        from .support_sweep import replay_witness
    else:
        from support_sweep import replay_witness

    hit = row["witness"]
    require(row["reason"] == "native_support_violation" and row["unresolved_interval"] is None and type(hit) is dict
            and type(hit.get("observed")) is dict and _number(hit.get("frame"))
            and cuts[0] <= hit["frame"] <= cuts[-1] and hit["frame"]*4096 % 1 == 0,
            "missing native support witness")
    expected = replay_witness(cuts, motion["mass_segments"], motion["contacts"], motion["support_options"],
                              frames, hit["observed"])
    # JSON identity rejects True and False masquerading as measured numbers.
    require(expected is not None and json.dumps(hit, sort_keys=True, allow_nan=False)
            == json.dumps(expected, sort_keys=True, allow_nan=False), "inconsistent support witness")


def check_receipt(row, hashes, motion, cuts, frames, keyed, blender, spec, ordinate, rigid=None):
    """Check all input bindings, complete interval coverage or a replayable failure.

    Like the region sweep, the trusted Blender worker derives the bounds.
    The independent integer clip supplies the original contact anchors.
    """
    require(type(row) is dict and row.keys() == _FIELDS and row["schema"] == "ark.support-sweep.v1"
            and row["scope"] == SUPPORT_SCOPE and row["blender"] == blender
            and type(row["first"]) is type(row["last"]) is int
            and (row["first"], row["last"]) == (motion["first"], motion["last"]) == (cuts[0], cuts[-1])
            and row["cuts"] == cuts and all(_number(t) for t in row["cuts"])
            and all(row[k] == hashes[k] for k in _HASHES) and keyed["status"] == "PASS",
            "unexpected support sweep profile, input or worker")
    status, reason, probes = row["status"], row["reason"], row["probes"]
    require(status in ("PASS", "FAIL", "UNKNOWN") and type(reason) is str and reason.strip()
            and row["reserve_m"] == 2e-5 and type(probes) is type(row["intervals"]) is int
            and 0 <= probes <= 1025, "unexpected support status, reserve or budget")
    if status != "PASS":
        require(row["leaves"] == [] and row["min_margin_m"] is row["max_drift_m"] is None,
                "no partial support certificates")
    if probes == 0:
        require(status == "UNKNOWN" and row["intervals"] == 0 and all(row[k] is None for k in
                ("tracks", "witness", "max_probe_error_m", "unresolved_interval")),
                "unsupported model must remain unknown")
        return
    require(blender == "4.3.2" and keyed_sweep.can_bound(cuts) and row["intervals"] == len(cuts)-1,
            "unsupported timing or incomplete support coverage")
    _tracks(row["tracks"], motion, cuts, spec, ordinate, rigid)
    error = row["max_probe_error_m"]
    if status == "UNKNOWN":
        span = row["unresolved_interval"]
        require(row["witness"] is None and (error is None or _number(error) and error >= 0)
                and (span is None or type(span) is list and len(span) == 2 and keyed_sweep.span(*span, cuts)),
                "invalid unknown support interval")
        return
    require(_number(error) and 0 <= error <= 1e-5, "support probe disagrees with model")
    if status == "PASS":
        _cover(row, motion, cuts, keyed)
    else:
        _witness(row, motion, cuts, frames)
