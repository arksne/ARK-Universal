"""Sufficient separation test for two rigid regions on an ideal motion model.

Between supplied cuts each vertex must translate linearly plus rotate at
constant angular velocity about a fixed axis. Parameterize a subinterval by
s in [0,1]. Then ||p''(s)|| <= R * delta_angle**2. Linear interpolation's
error bound (apply to the projection onto any unit vector) is at most
R * delta_angle**2 / 8. A gap between ALL vertices at both ends, along
the SAME directed axis, persists for their chords, and hence for triangles
on those chords. Subtract both curvature bounds and both endpoint error
allowances before claiming any positive lower bound on continuous separation.

The caller must check these hypotheses: every channel break supplied,
unwrapped angles, radius upper bounds, identical mesh regions, and actual
sampled coordinates within reserve_m per vertex of the ideal path at each
probe. This is NOT a bound on arbitrary Blender evaluation between probes.
Absence of a separating axis does not prove contact. Only a transverse
crossing witness from the caller's native probe can report FAIL.
"""
from collections import deque
from fractions import Fraction
import json
import math

if __package__:
    from . import surface
else:
    import surface


# Strict upper bounds for sqrt(2), sqrt(3); XYZ axes have norm exactly 1.
_NORMS = {1: Fraction(1), 2: Fraction(1414214, 10**6), 3: Fraction(1732051, 10**6)}
_MAX_VERTICES = 2_000_000  # cumulative across probes, in addition to per-region limits


def _sequence(values, low, high):
    return type(values) in (list, tuple) and low <= len(values) <= high


def _number(x, low=-1_000_000, high=1_000_000):
    return type(x) in (float, int) and low <= x <= high


def _pair(values, low=-1_000_000):
    return _sequence(values, 2, 2) and all(_number(x, low) for x in values)


def _gaps(left, right):
    # Float inputs are exact dyadics as supplied. Scale this one snapshot
    # to integers for exact projections, even across disparate magnitudes.
    for region in (left, right):
        for point in region:
            if not _sequence(point, 3, 3) or not all(
                _number(x, -surface.MAX_COORD_M, surface.MAX_COORD_M) for x in point
            ):
                raise ValueError("invalid world coordinate")
    scale = max(x.as_integer_ratio()[1] for region in (left, right)
                for point in region for x in point)

    def integer(x):
        n, d = x.as_integer_ratio()
        return n * (scale // d)

    a, b = [[tuple(map(integer, p)) for p in region] for region in (left, right)]
    result = {}
    for axis in surface._AXES:
        xs = [surface._dot(p, axis) for p in a]
        ys = [surface._dot(p, axis) for p in b]
        norm = _NORMS[surface._dot(axis, axis)]
        for gap, sign in ((min(ys) - max(xs), 1), (min(xs) - max(ys), -1)):
            if gap > 0:
                result[tuple(sign*x for x in axis)] = Fraction(gap, scale) / norm
    return result


def assess(cuts, radii, angles, sample, *, clearance_m=0., reserve_m=2e-5,
           max_depth=12, max_probes=1025, frame_ticks=None):
    """Bound ideal separation or return a native witness / unresolved interval.

    cuts: increasing frame numbers. radii: two upper bounds in metres.
    angles: a pair of unwrapped radians per cut. sample(frame) returns
    (world_vertices_a, world_vertices_b, witness_dict_or_None), in metres,
    or raises ValueError for unsupported samples. A PASS leaf records
    [start, end, axis from A to B, lower margin in m after clearance].
    When frame_ticks is set, refuse to subdivide beyond that exact time grid.
    Exact rational arithmetic on the supplied numbers; reported margins
    are rounded conservatively downward, never rounded up to a pass.
    """
    probes = vertices = 0
    counts = None
    leaves = []

    def report(status, reason, interval=None, witness=None):
        proof = sorted(leaves) if status == "PASS" else []
        return {"status": status, "reason": reason, "probes": probes, "intervals": len(leaves),
                "min_margin_m": min((leaf[3] for leaf in proof), default=None),
                "leaves": proof, "witness": witness, "unresolved_interval": interval}

    if not (_sequence(cuts, 2, 1025) and all(_number(t) for t in cuts)
            and all(a < b for a, b in zip(cuts, cuts[1:]))
            and _pair(radii, 0) and _sequence(angles, len(cuts), len(cuts))
            and all(_pair(a) for a in angles) and callable(sample)
            and _number(clearance_m, 0) and _number(reserve_m, 0) and reserve_m > 0
            and type(max_depth) is int and 0 <= max_depth <= 12
            and type(max_probes) is int and 2 <= max_probes <= 1025
            and (frame_ticks is None or (type(frame_ticks) is int and 1 <= frame_ticks <= 4096
                 and not (frame_ticks & (frame_ticks - 1)) and all(not (t * frame_ticks % 1) for t in cuts)))):
        return report("UNKNOWN", "invalid_input")
    if len(cuts) > max_probes:
        return report("UNKNOWN", "probe_limit", [cuts[0], cuts[-1]])

    gaps = {}

    def probe(frame):
        nonlocal probes, vertices, counts
        probes += 1
        try:
            result = sample(frame)
            if not _sequence(result, 3, 3):
                return report("UNKNOWN", "invalid_sample")
            a, b, evidence = result
            if not all(_sequence(region, 1, surface.MAX_TRIANGLES*3) for region in (a, b)):
                return report("UNKNOWN", "invalid_sample")
            if counts is not None and counts != (len(a), len(b)):
                return report("UNKNOWN", "changed_geometry")
            counts = len(a), len(b)
            vertices += sum(counts)
            if vertices > _MAX_VERTICES:
                return report("UNKNOWN", "vertex_limit")
            gaps[frame] = _gaps(a, b)
            if evidence is not None:
                if type(evidence) is not dict or not evidence:
                    return report("UNKNOWN", "invalid_sample")
                json.dumps(evidence, allow_nan=False)
                return report("FAIL", "transverse_intersection",
                              witness={"frame": frame, "evidence": evidence})
        except (ValueError, ArithmeticError, TypeError):
            return report("UNKNOWN", "invalid_sample")

    for t in cuts:
        failure = probe(t)
        if failure:
            return failure

    queue = deque()
    for i, (start, end) in enumerate(zip(cuts, cuts[1:])):
        error = sum(Fraction(r) * (Fraction(b)-Fraction(a))**2 / 8
                    for r, a, b in zip(radii, angles[i], angles[i+1]))
        queue.append((start, end, error, 0))

    # Breadth first: a near-touch at the depth limit should not hide a
    # witnessed crossing elsewhere if there are still probes to spend.
    required = Fraction(clearance_m) + 2*Fraction(reserve_m)
    unresolved = None
    while queue:
        start, end, error, depth = queue.popleft()
        lo, hi = gaps[start], gaps[end]
        gap, axis = max(((min(g, hi[d]), d) for d, g in lo.items() if d in hi),
                        default=(0, None))
        margin = gap - error - required
        if margin > 0:
            lower = math.nextafter(float(margin), 0.)
            if lower > 0:
                leaves.append([start, end, list(axis), lower])
                continue
        if depth == max_depth:
            unresolved = unresolved or ("depth_limit", [start, end])
            continue
        if probes == max_probes:
            return report("UNKNOWN", "probe_limit", [start, end])
        midpoint = (Fraction(start) + Fraction(end)) / 2
        mid = float(midpoint)
        if mid != midpoint or (frame_ticks is not None and mid * frame_ticks % 1):
            unresolved = unresolved or ("time_resolution", [start, end])
            continue
        failure = probe(mid)
        if failure:
            return failure
        queue.append((start, mid, error/4, depth+1))
        queue.append((mid, end, error/4, depth+1))

    if unresolved:
        return report("UNKNOWN", *unresolved)
    return report("PASS", "rigid_chord_bound")
