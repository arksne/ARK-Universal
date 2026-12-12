"""Validate the optional rigid-region worker's evidence before accepting a key."""
import math

if __package__:
    from . import keyed_sweep
    from .repair_policy import LIMIT
    from .run_surface import check_sample, pair, require
else:
    import keyed_sweep
    from repair_policy import LIMIT
    from run_surface import check_sample, pair, require


RIGID_SCOPE = ("Two selected rigid regions under a synchronized single-axis rotation and linear "
               "translation model. Not arbitrary Blender deformation or continuous balance.")
KEYED_SCOPE = ("Native checks at action knots and incident midpoints, plus a piecewise bound for "
               "two synchronized rigid regions. Not arbitrary deformation or continuous support.")
_FIELDS = {"schema", "scope", "blender", "regions", "first", "last", "topology_sha256",
           "blend_sha256", "motion_profile_sha256", "surface_profile_sha256", "spec_sha256",
           "status", "reason", "probes", "intervals", "leaves", "min_margin_m", "witness",
           "unresolved_interval", "reserve_m", "max_probe_error_m", "radii_m", "bones", "angles_rad"}


def _finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def _span(a, b, first, last, cuts=None):
    """Each leaf descends from one authored segment by at most twelve bisections."""
    if cuts is not None:
        return keyed_sweep.span(a, b, cuts)
    if not (_finite(a) and _finite(b) and first <= a < b <= last and b - a <= 1):
        return False
    ticks = int((b - a) * 4096)
    return (ticks > 0 and ticks == (b - a) * 4096 and not ticks & (ticks - 1)
            and (a * 4096) % ticks == 0)


def _check_cover(row, first, last, cuts=None):
    leaves = row["leaves"]
    require(row["reason"] == "rigid_chord_bound" and row["witness"] is row["unresolved_interval"] is None
            and row["probes"] == row["intervals"] + 1 and isinstance(leaves, list)
            and len(leaves) == row["intervals"] >= last - first, "incomplete rigid sweep")
    cursor = first
    for leaf in leaves:
        require(isinstance(leaf, list) and len(leaf) == 4, "invalid rigid leaf")
        a, b, axis, margin = leaf
        require(a == cursor and _span(a, b, first, last, cuts) and _finite(margin) and margin > 0
                and isinstance(axis, list) and len(axis) == 3 and any(axis)
                and all(type(x) is int and -1 <= x <= 1 for x in axis),
                "invalid rigid interval or separation")
        cursor = b
    require(cursor == last and _finite(row["min_margin_m"])
            and row["min_margin_m"] == min(leaf[3] for leaf in leaves), "missing rigid margin or coverage")


def check_receipt(row, hashes, surface, first, last, spec, *, cuts=None):
    """Require the same staged bytes, selected pair and sampled triangle identities.

    The trusted native worker derives bounds. Here check its full partition or
    replay its transverse crossing, not merely a top-level status string.
    """
    keyed = cuts is not None
    if keyed:
        require(type(row) is dict and row.get("cuts") == cuts and cuts
                and (cuts[0], cuts[-1]) == (first, last)
                and all(_finite(t) for t in row["cuts"]), "wrong key partition")
    require(isinstance(row, dict) and row.keys() == (_FIELDS | {"cuts"} if keyed else _FIELDS)
            and row["schema"] == ("ark.keyed-sweep.v1" if keyed else "ark.rigid-sweep.v1")
            and row["scope"] == (KEYED_SCOPE if keyed else RIGID_SCOPE)
            and row["blender"] == surface["blender"] and row["regions"] == surface["regions"]
            and type(row["first"]) is type(row["last"]) is int and (row["first"], row["last"]) == (first, last)
            and all(row[k] == hashes[k] for k in _FIELDS if k.endswith("_sha256") and k != "topology_sha256"),
            "unexpected rigid sweep profile, source or worker")
    probes, count = row["probes"], row["intervals"]
    status, reason = row["status"], row["reason"]
    require(status in ("PASS", "FAIL", "UNKNOWN") and isinstance(reason, str) and reason.strip()
            and type(probes) is type(count) is int and 0 <= count <= probes <= 1025
            and row["reserve_m"] == 2e-5, "invalid rigid sweep status, budget or reserve")
    if status != "PASS":
        require(row["leaves"] == [] and row["min_margin_m"] is None, "unexpected successful sweep data")
    if probes == 0:
        require(status == "UNKNOWN" and all(row[k] is None for k in
                ("topology_sha256", "radii_m", "max_probe_error_m", "witness", "unresolved_interval",
                 "bones", "angles_rad")),
                "cannot certify an unsupported rigid sweep")
        return
    if keyed:
        require(keyed_sweep.can_bound(cuts), "unsupported key lattice")
        actual = {s["frame"] for s in surface["samples"]
                  if _finite(s["frame"]) and _finite(s["evaluated_frame"]) and s["evaluated_frame"] == s["frame"]}
        require(keyed_sweep.events(cuts) <= actual, "missing native key measurements")
    primary = surface["samples"][0]
    angles = row["angles_rad"]
    require(row["blender"] == "4.3.2" and row["topology_sha256"] == primary["topology_sha256"]
            and pair(row["bones"]) and all(isinstance(b, str) and b.strip() for b in row["bones"])
            and len(set(row["bones"])) == 2 and spec["bone"] in row["bones"]
            and pair(row["radii_m"]) and all(_finite(v) and 1e-6 <= v <= 10 for v in row["radii_m"])
            and isinstance(angles, list) and len(angles) == (len(cuts) if keyed else last - first + 1)
            and all(pair(p) and all(_finite(a) and abs(a) <= 2 * LIMIT["rotation_euler"] for a in p)
                    for p in angles)
            and _finite(row["max_probe_error_m"]) and 0 <= row["max_probe_error_m"] <= 1e-5,
            "unexpected rigid model or evaluation error")
    if spec["channel"] == "rotation_euler":
        index = cuts.index(spec["frame"]) if keyed else spec["frame"] - first
        require(angles[index][row["bones"].index(spec["bone"])] in spec["values"],
                "sweep did not use a requested angular edit")
    if status == "PASS":
        _check_cover(row, first, last, cuts)
    elif status == "FAIL":
        hit = row["witness"]
        require(reason == "transverse_intersection" and isinstance(hit, dict)
                and hit.keys() == {"frame", "evidence"}, "missing rigid witness")
        evidence, t = hit["evidence"], hit["frame"]
        check_sample(evidence)
        require(_finite(t) and first <= t <= last and _finite(evidence["frame"])
                and _finite(evidence["evaluated_frame"]) and evidence["frame"] == evidence["evaluated_frame"] == t
                and evidence["surface"]["status"] == "FAIL" and evidence["topology_sha256"] == row["topology_sha256"]
                and evidence["surface"]["triangle_counts"] == primary["surface"]["triangle_counts"],
                "inconsistent native rigid crossing")
    else:
        require(row["witness"] is None, "UNKNOWN is not a crossing")
    interval = row["unresolved_interval"]
    if interval is not None:
        require(pair(interval) and _span(*interval, first, last, cuts), "invalid unresolved interval")
