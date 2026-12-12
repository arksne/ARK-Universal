"""Schedule native checks at real action knots and between them.

Diagnostics apply to the exact evaluated surfaces and measured support at
the stated times. They cannot approve a correction: the independent rigid
sweep must also cover every synchronized piece of the saved motion.
"""
from bisect import bisect_right
from fractions import Fraction
import math
import re
import struct

if __package__:
    from .run_surface import require
    from .support import audit_support
else:
    from run_surface import require
    from support import audit_support


def _number(x):
    return type(x) in (int, float) and -1e6 <= x <= 1e6


def _exact(x):
    return _number(x) and x == struct.unpack("!f", struct.pack("!f", x))[0]


def schedule(channels, first, last):
    """Include all action channels, even ones outside the two skin groups.

    Another animated bone can carry a mass or drive a planted foot. Do
    not derive our event schedule just from the selected weighted bones.
    """
    require(type(first) is type(last) is int and 2 <= last-first <= 3
            and _number(first) and _number(last), "unexpected keyed window")
    require(type(channels) is list and 1 <= len(channels) <= 1536, "missing keyed channels")
    cuts = set(range(first, last + 1))
    previous = None
    count = 0
    for row in channels:
        require(type(row) is list and len(row) == 3, "invalid motion channel")
        name, index, times = row
        require(type(name) is str and name.strip() and len(name) <= 512
                and type(index) is int and 0 <= index < 3 and type(times) is list and times
                and (previous is None or previous < (name, index)), "noncanonical motion channels")
        count += len(times)
        require(count <= 32768 and all(_exact(x) and first <= x <= last for x in times)
                and all(a < b for a, b in zip(times, times[1:])), "invalid native knot times")
        previous = name, index
        cuts.update(times)
    return {"channels": channels, "cuts": sorted(cuts)}


def from_action(action, first, last):
    channels = []
    for curve in action.fcurves:
        times = [p.co.x for p in curve.keyframe_points if first <= p.co.x <= last]
        if times:
            channels.append([curve.data_path, curve.array_index, times])
    return schedule(sorted(channels), first, last)


def check_schedule(row, hashes, first, last):
    require(type(row) is dict and row.keys() == {
        "schema", "channels", "cuts", "first", "last", "blender", "unchanged_sha256",
        "key_count", "blend_sha256", "spec_sha256", "motion_profile_sha256", "surface_profile_sha256"}
            and row["schema"] == "ark.keyed-schedule.v1"
            and type(row["blender"]) is str and row["blender"].strip()
            and type(row["first"]) is type(row["last"]) is int
            and (row["first"], row["last"]) == (first, last)
            and type(row["key_count"]) is int and 3 <= row["key_count"] <= 32768
            and type(row["unchanged_sha256"]) is str and re.fullmatch("[a-f0-9]{64}", row["unchanged_sha256"])
            and all(row[k] == hashes[k] for k in ("blend_sha256", "spec_sha256",
                                                   "motion_profile_sha256", "surface_profile_sha256")),
            "unexpected keyed schedule receipt")
    expected = schedule(row["channels"], first, last)
    require(row["cuts"] == expected["cuts"] and all(_exact(t) for t in row["cuts"])
            and sum(len(channel[2]) for channel in expected["channels"]) <= row["key_count"],
            "missing or inconsistent keyed times")


def events(cuts):
    # For each fractional break include the middle of each incident
    # piece: a complete spin can have clear endpoints but a hidden hit.
    return set(cuts) | {(a+b)/2 for a, b in zip(cuts, cuts[1:]) if a % 1 or b % 1}


def profile(skin, plan):
    cuts = plan["cuts"]
    merged = sorted(set(skin["frames"]) | events(cuts))
    if len(merged) > 64:
        return None, "keyed_profile_budget"
    # A widely separated pair of binary32 keys can require more than
    # binary64 precision even before Blender converts the midpoint back.
    if not (all(_exact(t) and _exact(t % 1) for t in merged)
            and all((a+b)/2 == (Fraction(a)+Fraction(b))/2 for a, b in zip(cuts, cuts[1:]))):
        return None, "keyed_time_precision"
    return dict(skin, frames=merged), None


def require_exact(surface, times):
    samples = surface["samples"]
    require(len(samples) == len(times) and all(
        _exact(s["frame"]) and _exact(s["evaluated_frame"]) and t == s["frame"] == s["evaluated_frame"]
        for s, t in zip(samples, times)), "keyed times not evaluated exactly")


def can_bound(cuts):
    """Rigid proof only on a bounded dyadic time lattice; diagnostics are broader."""
    return (type(cuts) is list and 3 <= len(cuts) <= 64
            and all(_number(t) and -1024 <= t <= 1024 and t * 256 % 1 == 0 for t in cuts)
            and cuts[0] % 1 == cuts[-1] % 1 == 0 and 2 <= cuts[-1]-cuts[0] <= 3
            and all(a < b for a, b in zip(cuts, cuts[1:]))
            and set(range(int(cuts[0]), int(cuts[-1])+1)) <= set(cuts))


def progress(cuts, t):
    """Return index + local progress for a bisection of an authored piece."""
    require(_number(t) and cuts[0] <= t <= cuts[-1], "probe outside keyed window")
    i = min(bisect_right(cuts, t)-1, len(cuts)-2)
    return i + (t-cuts[i]) / (cuts[i+1]-cuts[i])


def span(a, b, cuts):
    """An exact, dyadic descendant of ONE supplied interval, to 1/4096 frame."""
    if not (_number(a) and _number(b) and cuts[0] <= a < b <= cuts[-1]
            and not (a*4096 % 1 or b*4096 % 1)):
        return False
    i = bisect_right(cuts, a)-1
    start, end = cuts[i:i+2]
    width = int((b-a)*4096)
    n, remainder = divmod(int((end-start)*4096), width)
    return (b <= end and not remainder and 1 <= n <= 4096 and not (n & (n-1))
            and int((a-start)*4096) % width == 0)


def crossings(surface, plan):
    """Pointers into the replayable #35 samples; box overlap is NOT depth."""
    keys = {t for _, _, knots in plan["channels"] for t in knots}
    midpoints = events(plan["cuts"]) - set(plan["cuts"])
    rows = []
    for sample in surface["samples"]:
        if sample["surface"]["status"] != "FAIL":
            continue
        t = sample["frame"]
        (lo, hi), (other_lo, other_hi) = sample["bounds_m"]
        rows.append({
            "frame": t, "kind": "key" if t in keys else "midpoint" if t in midpoints else "requested",
            "face_indices": sample["face_indices"],
            "bracket_1_64": [math.floor(t*64)/64, math.ceil(t*64)/64],
            "bounds_overlap_m": [max(0., min(b, d)-max(a, c)) for a,b,c,d in zip(lo, hi, other_lo, other_hi)],
        })
    return rows


def support(rows, times, profile):
    """Audit at nonuniform times without resetting a plant between intervals.

    Support and drift are geometric, not rates. Map each declared inclusive
    contact endpoint to its exact ordinal sample and restore the time labels.
    """
    bones = {s["bone"] for s in profile["mass_segments"]}
    require(type(rows) is list and times and len(times) <= 64 and len(rows) == len(times)
            and all(type(row) is dict and row.keys() == {"frame", "bones", "contacts"}
                    and _exact(t) and row["frame"] == t and _number(row["frame"])
                    and type(row["bones"]) is dict and row["bones"].keys() == bones
                    for row, t in zip(rows, times))
            and all(a < b for a, b in zip(times, times[1:])), "missing measured keyed support probes")
    indexed = [dict(row, frame=i) for i, row in enumerate(rows)]
    contacts = [{"id": c["id"], "start": times.index(c["start"]), "end": times.index(c["end"])}
                for c in profile["contacts"]]
    result = audit_support(indexed, profile["mass_segments"], contacts, profile["support_options"])
    for t, row in zip(times, result["frames"]):
        row["frame"] = t
    certain = any(set(row["issues"]) - {"no_support", "degenerate_support"} for row in result["frames"])
    result["status"] = "PASS" if result["ok"] else "FAIL" if certain else "UNKNOWN"
    return result
