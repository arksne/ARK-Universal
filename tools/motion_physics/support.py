"""Quasi-static support of explicit bone masses, in world metres (Z up).

A segment's mass is concentrated at its profiled head-to-tail fraction. A carried
load can be another profiled track. Unprofiled tracks are NOT assigned a mass;
these values have no relation to skin weights. Sole markers (in stable order)
are pinned to their interval's first sample. Contact and horizontal support are
asserted by the caller, not inferred from height or surface geometry.

A COM target is a constraint on a new pose with the same planted markers, not a
root translation, an IK solution, or proof of dynamic stability. No scene edits.
"""

import math


def _number(x, field, low=0., high=1e6):
    if type(x) not in (int, float) or not low <= x <= high:
        raise ValueError(f"{field} must be finite and in [{low}, {high}]")
    return float(x)


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValueError("expected a nonempty bone/contact name of up to 128 characters")
    return value


def _point(v):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise ValueError("expected a world-space XYZ point in metres")
    return tuple(_number(x, "coordinate", -1e6) for x in v)


def _profile(segments):
    if not isinstance(segments, list) or not 1 <= len(segments) <= 512:
        raise ValueError("expected 1–512 mass segments")
    masses = {}
    for segment in segments:
        if not isinstance(segment, dict) or segment.keys() - {"bone", "kg", "fraction"}:
            raise ValueError("invalid mass segment")
        bone = _name(segment.get("bone"))
        kg = _number(segment.get("kg"), "kg", high=1e9)
        if not kg or bone in masses:
            raise ValueError("mass segments require unique bones and positive kg")
        masses[bone] = kg, _number(segment.get("fraction", .5), "fraction", high=1.)
    total = math.fsum(m for m, _ in masses.values())
    # Common power-of-two scaling avoids subnormal products for tiny masses
    # without rounding each segment to a separate unit-sum share.
    scaled_total, exponent = math.frexp(total)
    scaled = {name: (math.ldexp(mass, -exponent), f) for name, (mass, f) in masses.items()}
    return total, scaled_total, scaled


def _com(bones, profile, scaled_total):
    terms = []
    for name, (mass, fraction) in profile.items():
        track = bones.get(name)
        if not isinstance(track, dict):
            raise ValueError("missing profiled bone")
        head, tail = _point(track.get("head")), _point(track.get("tail"))
        terms.append([mass * ((1. - fraction) * a + fraction * b)
                      for a, b in zip(head, tail)])
    return [math.fsum(axis) / scaled_total for axis in zip(*terms)]


def _windows(first, count, contacts):
    """One active set per frame; a continuous plant cannot reset its anchor."""
    if not isinstance(contacts, list) or len(contacts) > count * 128:
        raise ValueError("invalid contact interval list")
    schedule = [set() for _ in range(count)]
    for window in contacts:
        if not isinstance(window, dict) or window.keys() != {"id", "start", "end"}:
            raise ValueError("a contact requires id, start, end")
        name = _name(window["id"])
        start, end = window["start"], window["end"]
        if (type(start) is not int or type(end) is not int
                or not first <= start <= end < first + count):
            raise ValueError("invalid inclusive contact interval")
        lo, hi = start - first, end - first
        if ((lo and name in schedule[lo - 1])
                or (hi + 1 < count and name in schedule[hi + 1])):
            raise ValueError("merge adjacent intervals for the same contact")
        for i in range(lo, hi + 1):
            if name in schedule[i] or len(schedule[i]) >= 128:
                raise ValueError("overlapping contact or too many active contacts")
            schedule[i].add(name)
    return schedule


def _markers(observed, active):
    if not isinstance(observed, dict) or observed.keys() != active:
        raise ValueError("expected markers for precisely the active contacts")
    count = 0
    result = {}
    for name in sorted(active):
        points = observed[name]
        if not isinstance(points, list) or not 1 <= len(points) <= 128 - count:
            raise ValueError("expected 1–128 markers per contact, 128 total per frame")
        count += len(points)
        result[name] = [_point(p) for p in points]
    return result


def _drift(anchors, current, limit):
    worst, failures = 0., []
    for name, reference in anchors.items():
        points = current[name]
        if len(reference) != len(points):
            raise ValueError("marker count changed during a planted interval")
        distance, marker = max((math.dist(a, b), i)
                               for i, (a, b) in enumerate(zip(reference, points)))
        worst = max(worst, distance)
        if distance > limit:
            failures.append({
                "id": name, "marker": marker, "distance_m": distance,
                "delta_m": [x - y for x, y in zip(reference[marker], points[marker])],
            })
    return worst, failures


def _cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _hull(points):
    """Counterclockwise convex hull with no repeats or interior collinear points."""
    def half(ordered):
        chain = []
        for p in ordered:
            while len(chain) >= 2 and _cross(chain[-2], chain[-1], p) <= 0:
                chain.pop()
            chain.append(p)
        return chain

    points = sorted(set(points))
    if len(points) <= 2:
        return points
    return half(points)[:-1] + half(reversed(points))[:-1]


def _contact_hull(points):
    hull = _hull(points)
    if len(hull) < 3:
        return hull
    # Rigidly transforming a line can create a false sliver in binary64.
    # Require measurable transverse spread (eight world-coordinate ULPs)
    # only for contact geometry, never for a user's margin/drift threshold.
    origin = hull[0]
    far = max(hull, key=lambda p: math.dist(origin, p))
    scale = max(abs(v) for p in hull for v in p)
    width = max(abs(_cross(origin, far, p)) for p in hull) / math.dist(origin, far)
    return [origin, far] if width <= 8 * math.ulp(scale) else hull


def _edges(poly):
    for i, p in enumerate(poly):
        yield poly[i - 1], p


def _inset(poly, margin):
    """Clip by the inward-offset supporting lines; allow a point/line result."""
    if not margin:
        return poly
    result = poly
    for a, b in _edges(poly):
        offset = margin * math.dist(a, b)
        clipped = []
        for u, v in _edges(result):
            du = _cross(a, b, u) - offset
            dv = _cross(a, b, v) - offset
            if (du < 0) != (dv < 0):
                t = du / (du - dv)
                clipped.append(tuple(x + t * (y - x) for x, y in zip(u, v)))
            if dv >= 0:
                clipped.append(v)
        result = clipped
        if not result:
            break
    return _hull(result)


def _nearest(poly, p):
    """Nearest boundary point; outside corners use Euclidean, not line distance."""
    if len(poly) == 1:
        return poly[0]
    best, closest = math.inf, None
    for a, b in _edges(poly):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        nx, ny = dx / length, dy / length
        t = (p[0] - a[0]) * nx + (p[1] - a[1]) * ny
        q = a if t <= 0 else b if t >= length else (a[0] + t * nx, a[1] + t * ny)
        distance = math.dist(q, p)
        if distance < best:
            best, closest = distance, q
    return closest


def _balance(com_xy, hull, inset, minimum):
    if len(hull) < 3:
        return None, None, ["degenerate_support" if hull else "no_support"]
    # Inside, the nearest supporting line gives the actual edge clearance.
    margin = min(_cross(a, b, com_xy) / math.dist(a, b) for a, b in _edges(hull))
    if margin < 0:
        margin = -math.dist(_nearest(hull, com_xy), com_xy)
    if margin >= minimum:
        return margin, list(com_xy), []
    if not inset:
        return margin, None, ["outside_margin", "infeasible_margin"]
    return margin, list(_nearest(inset, com_xy)), ["outside_margin"]


def _share_planes(anchors):
    """Normals of the Minkowski sum of two convex soles come from their edges."""
    if len(anchors) != 2:
        return []
    soles = [_contact_hull(p[:2] for p in points) for points in anchors.values()]
    if any(len(poly) < 3 for poly in soles):
        return []
    planes = []
    for poly in soles:
        for a, b in _edges(poly):
            # Outward projections in a local coordinate frame for this edge.
            left, right = (max(-_cross(a, b, q) for q in sole) for sole in soles)
            planes.append((a, b, left, right))
    return planes


def _share_bounds(com, anchors, current, planes):
    """Possible fractions, not measured forces or a preferred pressure split.

    Gravity only; the two horizontal contact patches can carry nonnegative
    vertical loads at any point in their respective convex hulls. Ignore
    inertia, friction and external forces. For a share f on the first patch,
    the COM projection must lie in f*A + (1-f)*B. Each outward projection
    p <= f*max(A) + (1-f)*max(B) constrains one end of the feasible interval.
    """
    if not planes:
        return None
    heights = [p[2] for group in (anchors, current) for sole in group.values() for p in sole]
    if max(heights) - min(heights) > 1e-6:  # no shares on stairs or lifted feet
        return None
    lo, hi = 0., 1.
    for a, b, left, right in planes:
        p = -_cross(a, b, com)
        if left > right:
            lo = max(lo, (p - right) / (left - right))
        elif left < right:
            hi = min(hi, (p - right) / (left - right))
        elif p > left:
            return None
    if lo > hi:
        return None
    first, second = anchors
    return {first: [lo, hi], second: [1. - hi, 1. - lo]}


def audit_support(frames, mass_segments, contacts, options):
    """Read-only audit of contiguous integer samples, with inclusive contacts.

    Returns a JSON-ready dict. Errors in the input raise ValueError. Uncovered
    frames (including possible flight) and zero-area support are unassessed, not
    credited as passes. The summary minimum is over measurable frames only.
    """
    if not isinstance(options, dict) or options.keys() - {"min_margin_m", "max_drift_m"}:
        raise ValueError("invalid support options")
    minimum = _number(options.get("min_margin_m", 0.), "min_margin_m")
    tolerance = _number(options.get("max_drift_m", .005), "max_drift_m")
    if (not isinstance(frames, list) or not 1 <= len(frames) <= 4096
            or not isinstance(frames[0], dict) or type(frames[0].get("frame")) is not int):
        raise ValueError("expected 1–4096 contiguous integer frames")
    first = frames[0]["frame"]
    total, scaled_total, profile = _profile(mass_segments)
    schedule = _windows(first, len(frames), contacts)
    rows, ignored = [], set()
    anchors, hull, inset, planes = {}, [], [], []
    for i, (frame, active) in enumerate(zip(frames, schedule), first):
        if (not isinstance(frame, dict) or type(frame.get("frame")) is not int
                or frame["frame"] != i):
            raise ValueError("expected contiguous integer frame numbers")
        bones = frame.get("bones")
        if not isinstance(bones, dict) or len(bones) > 512:
            raise ValueError("expected a maximum of 512 bones per frame")
        ignored.update(_name(name) for name in bones if name not in profile)
        com = _com(bones, profile, scaled_total)
        current = _markers(frame.get("contacts"), active)
        # A change of support must not reset a foot that was already planted.
        if active != anchors.keys():
            anchors = {name: anchors.get(name, points) for name, points in current.items()}
            hull = _contact_hull(p[:2] for points in anchors.values() for p in points)
            inset = _inset(hull, minimum) if len(hull) >= 3 else []
            planes = _share_planes(anchors)
        drift, errors = _drift(anchors, current, tolerance)
        margin, target, issues = _balance(com[:2], hull, inset, minimum)
        if errors:
            issues.append("contact_drift")
        rows.append({
            "frame": i, "com_m": com, "margin_m": margin, "max_drift_m": drift,
            "active_contacts": list(anchors), "ok": not issues, "issues": issues,
            "target_com_xy_m": target,
            "delta_com_xy_m": None if target is None else [t - x for t, x in zip(target, com)],
            "drift": errors,
            "vertical_share_bounds": None if issues else _share_bounds(com, anchors, current, planes),
        })

    return {
        "model": "quasi_static_xy_fixed_contacts",
        "total_kg": total, "ignored_bones": sorted(ignored),
        "min_margin_m": min((f["margin_m"] for f in rows if f["margin_m"] is not None),
                            default=None),
        "max_drift_m": max(f["max_drift_m"] for f in rows),
        "ok": all(f["ok"] for f in rows), "frames": rows,
    }
