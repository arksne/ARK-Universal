"""Portable, bounded policy for an explicitly authored single-key repair.

Only rank absolute alternatives for an existing scalar; never generate curves,
insert keys or shorten Euler paths modulo a turn. These gates consume fresh
run.analyze/compare and run_surface.measure results, not user-supplied reports.
The caller must independently verify the saved key diff, locked pose/geometry
and planted markers and repeat the checks on the exact selected bytes.
"""
import math
import re
import struct

if __package__:
    from . import blender_surface, run_surface
else:
    import blender_surface
    import run_surface


FIELDS = {"rig", "bone", "channel", "axis", "frame", "lock_frames", "values"}
MAX_CANDIDATES = 8
SUBDIVISIONS = 16


def _float32(x):
    return struct.unpack("!f", struct.pack("!f", x))[0]


# Blender stores scalar keys as binary32, including +pi = 3.1415927410125732.
LIMIT = {"location": 1., "rotation_euler": _float32(math.pi)}


def _scalar(value, channel):
    limit = LIMIT[channel]
    if type(value) not in (int, float) or not -limit <= value <= limit:
        raise ValueError("expected a finite scalar within ±1 metre or ±float32(pi) radians")
    return _float32(value)


def _frame(value):
    return type(value) is int and abs(value) <= 1_000_000


def validate_spec(raw):
    """Return an idempotent normalized copy; reject ambiguity before any search."""
    if not isinstance(raw, dict) or not FIELDS <= raw.keys() <= FIELDS | {"allow_zero"}:
        raise ValueError("expected only the declared single-key repair fields")
    for name in (raw["rig"], raw["bone"]):
        if not isinstance(name, str) or not name.strip() or "\0" in name or len(name.encode("utf-8")) > 128:
            raise ValueError("expected explicit rig and bone names of 1–128 UTF-8 bytes")
    if raw["channel"] not in ("location", "rotation_euler") or raw["axis"] not in ("X", "Y", "Z"):
        raise ValueError("expected one XYZ location or rotation_euler scalar")
    frame, locks = raw["frame"], raw["lock_frames"]
    if (not _frame(frame) or not isinstance(locks, list) or not 2 <= len(locks) <= 3
            or not all(map(_frame, locks)) or len(set(locks)) != len(locks)
            or frame in locks or not min(locks) < frame < max(locks) or max(locks) - min(locks) > 3):
        raise ValueError("bracket one unlocked integer frame with locks at most 3 intervals apart")
    values, allow_zero = raw["values"], raw.get("allow_zero", False)
    if (not isinstance(values, list) or not 1 <= len(values) <= MAX_CANDIDATES
            or type(allow_zero) is not bool):
        raise ValueError("expected 1–8 absolute values and an optional boolean allow_zero")
    stored = [_scalar(v, raw["channel"]) for v in values]
    if len(set(stored)) != len(stored):
        raise ValueError("duplicate alternatives after Blender value rounding")
    if not allow_zero and any(abs(v) <= 1e-6 for v in stored):
        raise ValueError("zero or near-zero replacements require explicit allow_zero")
    return dict(raw, values=stored, lock_frames=sorted(locks), allow_zero=allow_zero)


def prepare_candidates(spec, original_value):
    """Smallest raw stored change first, then input index. +pi to -pi costs 2pi."""
    plan = validate_spec(spec)
    original = _scalar(original_value, plan["channel"])
    choices = []
    for index, value in enumerate(plan["values"]):
        delta = abs(value - original)
        if not delta or (plan["channel"] == "location" and delta > 1):
            raise ValueError("no-op key or location change exceeding one metre")
        choices.append({"index": index, "value": value, "delta": delta})
    return sorted(choices, key=lambda c: (c["delta"], c["index"]))


def _grid(first, last, times):
    # ≤64 surface probes: two or three integer intervals plus optional extras.
    if not _frame(first) or not _frame(last) or not 2 <= last - first <= 3:
        raise ValueError("repair requires a 2–3 interval window")
    required = {first + i / SUBDIVISIONS for i in range((last - first) * SUBDIVISIONS + 1)}
    if not required.issubset(times) or times[0] != first or times[-1] != last:
        raise ValueError("sample every sixteenth frame and stay inside the window")


def validate_profiles(spec, motion_profile, surface_profile):
    """Cross-check the plans; the extraction workers validate each native profile."""
    plan = validate_spec(spec)
    blender_surface.validate_profile(surface_profile)
    motion = motion_profile
    if (not isinstance(motion, dict) or motion.get("schema") != "ark.motion-physics-blender.v1"
            or motion.get("armature") != plan["rig"] or motion.get("interpolation") != "linear_world_endpoints"):
        raise ValueError("expected a matching motion profile for the named rig")
    first, last = motion.get("first"), motion.get("last")
    _grid(first, last, surface_profile["frames"])
    locks, fixed = plan["lock_frames"], motion.get("locked_frames")
    if (locks[0] != first or locks[-1] != last or not isinstance(fixed, list)
            or not all(_frame(t) and t in locks for t in fixed) or len(set(fixed)) != len(fixed)):
        raise ValueError("lock both endpoints and retain every motion-profile frame lock")
    if (not isinstance(motion.get("locked_bones"), list) or plan["bone"] in motion["locked_bones"]
            or not isinstance(motion.get("capsules"), list)
            or not any(isinstance(c, dict) and c.get("bone") == plan["bone"] for c in motion["capsules"])):
        raise ValueError("the target bone must be unlocked and tracked by a capsule")


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _count(n, expected):
    return type(n) is int and type(expected) is int and n == expected


def _measure(value, low=0., high=math.inf):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def _proxy_passes(proxy, source):
    profile, support, collision = proxy["profile"], proxy["support"], proxy["collision"]
    options = profile["collision_options"]
    first, last = source["first"], source["last"]
    if not (proxy["schema"] == "ark.motion-physics-report.v1" and profile["schema"] == "ark.motion-physics.v1"
            and proxy["input_sha256"] == source["clip_sha256"] and profile["units"] == "m"
            and _count(profile["fps"], source["fps"])
            and _count(proxy["first_frame"], first) and _count(proxy["last_frame"], last)
            and proxy["status"] == support["status"] == collision["status"] == "PASS"
            and source["interpolation"] == "linear_world_endpoints"
            and options["interpolation"] == source["interpolation"] == collision["interpolation"]
            and collision["required_clearance_m"] == options["clearance_m"]
            and _measure(collision["min_sampled_clearance_m"], options["clearance_m"])
            and _measure(collision["max_sampled_penetration_m"], 0., 0.)
            and collision["pair_count"] > 0 and _count(collision["pairs_checked"], collision["pair_count"])
            and type(collision["sample_count"]) is int
            and collision["sample_count"] >= collision["pair_count"] * (last - first + 1)
            and _count(collision["unresolved_intervals"], 0) and collision["findings"] == []
            and collision["reason"] is None and collision["findings_truncated"] is False):
        return False
    opts, rows = profile.get("support_options", {}), support["frames"]
    minimum, drift = opts.get("min_margin_m", 0.), opts.get("max_drift_m", .005)
    return (support["ok"] is True and len(rows) == last - first + 1
            and all(_count(row["frame"], i) and row["ok"] is True and row["issues"] == []
                    and row["drift"] == [] and row["active_contacts"] and _measure(row["margin_m"], minimum)
                    and _measure(row["max_drift_m"], 0., drift) for i, row in enumerate(rows, first))
            and _measure(support["min_margin_m"], minimum) and _measure(support["max_drift_m"], 0., drift)
            and support["min_margin_m"] == min(row["margin_m"] for row in rows)
            and support["max_drift_m"] == max(row["max_drift_m"] for row in rows))


def _eligible(proxy, skin, source, surface_profile, blend_hash, motion_hash, surface_hash, baseline_hash):
    """Require internally consistent measurements for the same saved file and clip."""
    try:
        first, last = source["first"], source["last"]
        if not (all(map(_digest, (blend_hash, motion_hash, surface_hash, source["clip_sha256"])))
                and source["schema"] == "ark.motion-physics-source.v1"
                and isinstance(source["armature"], str) and source["armature"].strip()
                and source["blend_sha256"] == blend_hash and source["spec_sha256"] == motion_hash
                and source["scene"] == skin["scene"] and source["blender"] == skin["blender"]
                and _count(source["fps"], skin["fps"])):
            return False
        blender_surface.validate_profile(surface_profile)
        _grid(first, last, surface_profile["frames"])
        if not _proxy_passes(proxy, source):
            return False
        # Replay the witness and require ALL declared times, including extras.
        run_surface.check_receipt(skin, surface_profile, blend_hash, surface_hash)
        comparison, profile = proxy["comparison"], proxy["profile"]
        if baseline_hash is None:
            return (comparison is None and skin["status"] == "FAIL"
                    and all(s["surface"]["status"] != "UNKNOWN" for s in skin["samples"]))
        # run.compare only treats anchor drift as a violation. For automatic
        # repair, even a sub-tolerance change to any planted marker is forbidden.
        return (skin["status"] == "PASS"
                and comparison["status"] == comparison["baseline_status"] == "PASS"
                and comparison["baseline_sha256"] == baseline_hash
                and _count(comparison["locked_frame_samples"], len(profile["locked_frames"]))
                and _count(comparison["locked_bone_samples"], len(profile["locked_bones"]) * (last - first + 1))
                and _count(comparison["contact_anchor_samples"], len(profile["contacts"]))
                and _count(comparison["changed_contact_samples"], 0)
                and _count(comparison["violation_count"], 0) and comparison["violations"] == [])
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ArithmeticError):
        return False


def baseline_eligible(proxy, surface, *, source, surface_profile, blend_sha256,
                      motion_profile_sha256, surface_profile_sha256):
    """Only repair a measured skin crossing, never an unknown or already clear take."""
    return _eligible(proxy, surface, source, surface_profile, blend_sha256,
                     motion_profile_sha256, surface_profile_sha256, None)


def candidate_passes(proxy, surface, *, source, surface_profile, blend_sha256, motion_profile_sha256,
                     surface_profile_sha256, baseline_sha256, unchanged_keys, locks_ok, contacts_ok):
    """All three flags must come from native checks, not the plan or an agent."""
    return (unchanged_keys is True and locks_ok is True and contacts_ok is True and _digest(baseline_sha256)
            and _eligible(proxy, surface, source, surface_profile, blend_sha256,
                          motion_profile_sha256, surface_profile_sha256, baseline_sha256))
