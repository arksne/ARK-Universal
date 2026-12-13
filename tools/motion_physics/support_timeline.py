"""Read-only measurements from native poses, not a continuous support proof.

Every plant uses its own observed start as a fixed anchor. Distances and
threshold decisions come from the same exact observations as support_sweep.
COM targets and feasible two-patch static shares are display aids only.
"""
import math

if __package__:
    from . import keyed_sweep, support, support_audit, support_sweep
    from .run_surface import require
else:
    import keyed_sweep
    import support
    import support_audit
    import support_sweep
    from run_surface import require


def _labels(motion, rows, cuts, adaptive, fps, near_key_times=None, *, window=None):
    """Check the supplied labels. The caller binds cuts to the actual action."""
    require(type(motion) is dict and {"first", "last", "mass_segments", "contacts",
                                      "support_options"} <= motion.keys(), "missing support profile")
    first, last = motion["first"], motion["last"]
    require(type(first) is type(last) is int and -1_000_000 <= first < last <= 1_000_000
            and last-first < 600 and type(fps) is int and 1 <= fps <= 1000, "invalid support window")
    earlier = len(window.starts) if window is not None else 0
    require(type(rows) is list and 2 <= len(rows) <= support_audit.MAX_TIMES-earlier
            and all(type(row) is dict for row in rows)
            and type(cuts) is list and 2 <= len(cuts) <= 32768+600
            and type(adaptive) is list and len(adaptive) <= 1025, "invalid support sample count")
    near = [] if near_key_times is None else near_key_times
    require(type(near) is list and len(near) <= (124 if window is None else 126)
            and len(adaptive)+len(near)+earlier <= 1025, "invalid near-key probe count")
    times = [row.get("frame") for row in rows]
    for seq in (cuts, times, adaptive, near):
        require(all(keyed_sweep._exact(t) and first <= t <= last for t in seq)
                and all(a < b for a, b in zip(seq, seq[1:])), "invalid support times")
    integers, keys = list(range(first, last+1)), set(cuts)
    require(set(integers) <= keys, "missing integer cut")
    _, fixed, reason = support_audit.native_grid(cuts, integers, window=window)
    require(not adaptive or (reason is None and all(t*4096 % 1 == 0 for t in adaptive)),
            "invalid adaptive support probes")
    # The independent verifier binds these probes to contributor keys.
    # Only the new query edges may have a single inward observation.
    labels, pairs = {}, near
    if window is not None:
        if pairs and pairs[0] == first + 1/16384:
            labels[pairs[0]] = "near_key_after"
            pairs = pairs[1:]
        if pairs and pairs[-1] == last - 1/16384:
            labels[pairs[-1]] = "near_key_before"
            pairs = pairs[:-1]
    require(len(pairs) % 2 == 0 and (not labels or reason is None and all(
        support_audit.exact_time(t) for t in labels)), "invalid near-key pairs")
    for left, right in zip(pairs[::2], pairs[1::2]):
        knot = left + 1/16384
        require(reason is None and knot in keys and knot == right - 1/16384
                and support_audit.exact_time(left) and support_audit.exact_time(right)
                and left*16384 % 1 == right*16384 % 1 == 0, "invalid near-key times")
        labels[left], labels[right] = "near_key_before", "near_key_after"
    required = set(fixed)
    require(times == sorted(required.union(adaptive, near)), "missing or unexpected support sample")
    sources = ["integer" if t % 1 == 0 else "key" if t in keys else
               "midpoint" if t in required else labels.get(t, "adaptive") for t in times]
    return integers, sources, times == integers, reason in (None, "time_lattice")


def _drifts(profile, active, markers):
    """Show the worst marker of every active plant, even below its threshold."""
    distances, errors = [], []
    for key in active:
        distance2, i = max((d, i) for i, d in enumerate(profile.drift2([key], markers)))
        delta = [float(a-b) for a, b in zip(profile.anchors[key][i], markers[key][i])]
        info = dict(id=key[0], marker=i, distance_m=float(support_sweep._sqrt(distance2, False)),
                    delta_m=delta)
        distances.append(dict(info, start=key[1]))
        if distance2 > profile.limit**2:
            errors.append(info)
    return distances, errors


def _geometry(profile, active):
    """Prepare display geometry once per support change, not once per probe."""
    anchors = {k[0]: [tuple(map(float, p)) for p in profile.anchors[k]] for k in active}
    hull = [tuple(map(float, p)) for p in profile.hull(active)]
    inset = support._inset(hull, float(profile.minimum)) if hull else []
    return anchors, support._share_planes(anchors), inset


def _display(sample, profile, active, markers, geometry):
    # Preserve the exact witness. Only enrich a copy for the timeline.
    anchors, planes, inset = geometry
    frame = {k: v for k, v in sample.items() if k != "observed"}
    issues = list(sample["issues"])
    target = sample["com_m"][:2]
    if sample["margin_m"] is None:
        issues.insert(0, "degenerate_support" if active else "no_support")
        target = None
    elif "outside_margin" in issues:
        if inset:
            target = list(support._nearest(inset, target))
        else:
            issues.insert(1, "infeasible_margin")
            target = None
    drifts, errors = _drifts(profile, active, markers)
    shares = None if issues else support._share_bounds(
        sample["com_m"], anchors, sample["observed"]["contacts"], planes)
    delta = None if target is None else [a-b for a, b in zip(target, sample["com_m"])]
    frame.update(issues=issues, ok=not issues, contact_drifts=drifts, drift=errors,
                 vertical_share_bounds=shares, target_com_xy_m=target, delta_com_xy_m=delta)
    return frame


def _gaps(profile, integers):
    """Only integer boundaries change the declared support, even on a dense take."""
    gaps = []
    for a, b in zip(integers, integers[1:]):
        active = profile.active(a, b)
        if not profile.hull(active):
            gaps.append(dict(start=a, end=b, reason="degenerate_support" if active else "no_support",
                             active_contacts=[dict(id=k[0], start=k[1]) for k in active]))
    return gaps


def summarize(motion, rows, cuts, adaptive, fps, *, near_key_times=None, window=None):
    """Measure the requested native poses in time order; never return PASS.

    The upstream schedule/replay must establish that these are the requested
    scene evaluations. Missing support (including flight) or a reduced time
    grid is UNKNOWN unless a real measured violation takes precedence.
    """
    integers, sources, integer_only, complete = _labels(
        motion, rows, cuts, adaptive, fps, near_key_times, window=window)
    contacts, mass = motion["contacts"], motion["mass_segments"]
    require(type(contacts) is list and len(contacts) <= 600 and all(
        type(c) is dict and {"id", "start", "end"} <= c.keys() for c in contacts), "invalid plants")
    profile = support_sweep._Profile(integers, mass, contacts, motion["support_options"], native=True,
                                     window=window)
    require(len(set(profile.mass) | {c["bone"] for c in contacts}) <= 128, "too many contributing bones")

    frames, plants = [], []
    witness = previous = None
    for row, source in zip(rows, sources):
        t = row["frame"]
        active = profile.active(t)
        com, markers, _ = profile.read(row, t, active)
        profile.anchors.update((k, markers[k]) for k in active if k[1] == t)
        sample = profile.witness(row, active, com, markers, all_samples=True)
        if sample["issues"] and witness is None:
            witness = sample
        if active != previous:
            geometry = _geometry(profile, active)
            previous = active
        frame = _display(sample, profile, active, markers, geometry)
        frame.update(time_s=(t-integers[0])/fps, source=source)
        frames.append(frame)

    for k, c in sorted(profile.plants.items()):
        plants.append(dict(id=k[0], bone=c["bone"], start=k[1], end=c["end"],
                           anchors_m=[list(map(float, p)) for p in profile.anchors[k]]))
    gaps = _gaps(profile, integers)
    clear = complete and not gaps and all(f["ok"] for f in frames)
    return dict(model="quasi_static_xy_fixed_contacts", frames=frames, plants=plants, gaps=gaps,
                integer_only=integer_only, witness=witness, total_kg=math.fsum(s["kg"] for s in mass),
                status="FAIL" if witness else "CLEAR_AT_SAMPLES" if clear else "UNKNOWN",
                min_margin_m=min((f["margin_m"] for f in frames if f["margin_m"] is not None), default=None),
                max_drift_m=max(f["max_drift_m"] for f in frames))
