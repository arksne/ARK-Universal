"""Bounded proofs for two explicit triangle regions at ONE sampled time.

Coordinates are evaluated world metres. Predicates are exact on the supplied
numbers, not on the continuous motion or on any pre-evaluation geometry. The
caller owns time, topology, source-face mapping and the choice of regions.
"""
from fractions import Fraction


MAX_TRIANGLES = 4096  # per region
MAX_PAIRS = 1_000_000
MAX_CANDIDATES = 4096
MAX_COORD_M = 10_000

# Fixed separating directions: XYZ plus face and body diagonals. This is a
# sufficient test only. Overlap along all these directions is NOT a collision.
_AXES = (
    (1, 0, 0), (0, 1, 0), (0, 0, 1),
    (1, 1, 0), (1, -1, 0), (1, 0, 1), (1, 0, -1), (0, 1, 1), (0, 1, -1),
    (1, 1, 1), (1, 1, -1), (1, -1, 1), (1, -1, -1),
)


def _validate(region):
    if type(region) not in (tuple, list) or not 1 <= len(region) <= MAX_TRIANGLES:
        raise ValueError(f"expected 1 to {MAX_TRIANGLES} triangles per region")
    for tri in region:
        if type(tri) not in (tuple, list) or len(tri) != 3:
            raise ValueError("each triangle needs three vertices")
        for point in tri:
            if (type(point) not in (tuple, list) or len(point) != 3 or
                    not all(type(x) in (float, int) and -MAX_COORD_M <= x <= MAX_COORD_M
                            for x in point)):
                raise ValueError(f"expected finite world XYZ in metres within ±{MAX_COORD_M}")


def _integer_regions(left, right):
    # Every finite Python float is a dyadic rational. The largest denominator
    # is a common scale, including for subnormals. Avoid rounded dot products,
    # epsilons and float multiplication by this (potentially very large) scale.
    scale = max(x.as_integer_ratio()[1] for region in (left, right)
                for tri in region for point in tri for x in point)

    def integer(x):
        n, d = x.as_integer_ratio()
        return n * (scale // d)

    def convert(region):
        return [tuple(tuple(map(integer, p)) for p in tri) for tri in region]

    return convert(left), convert(right), scale


def _sub(a, b):
    return a[0]-b[0], a[1]-b[1], a[2]-b[2]


def _dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def _normal(tri):
    a, b, c = tri
    u, v = _sub(b, a), _sub(c, a)
    return (u[1]*v[2] - u[2]*v[1], u[2]*v[0] - u[0]*v[2],
            u[0]*v[1] - u[1]*v[0])


def _separating_axis(left, right):
    a = {p for tri in left for p in tri}
    b = {p for tri in right for p in tri}
    for axis in _AXES:
        x = [_dot(p, axis) for p in a]
        y = [_dot(p, axis) for p in b]
        if max(x) < min(y):
            return list(axis)
        if max(y) < min(x):
            return [-v for v in axis]
    return None


def _bounds(tri):
    return [(min(c), max(c)) for c in zip(*tri)]


def _section(tri, origin, normal):
    """Open triangle cut by a plane: endpoints of the open line segment."""
    d = [_dot(_sub(p, origin), normal) for p in tri]
    if not min(d) < 0 < max(d):
        return None  # one side, tangent or coplanar
    ends = []
    for i, p in enumerate(tri):
        j = (i + 1) % 3
        if d[i] == 0:
            ends.append(tuple(map(Fraction, p)))
        elif d[i] * d[j] < 0:
            ends.append(tuple(Fraction(d[i]*y - d[j]*x, d[i]-d[j])
                              for x, y in zip(p, tri[j])))
    return ends


def _crossing(a, na, b, nb, scale):
    first = _section(a, b[0], nb)
    if not first:
        return None
    second = _section(b, a[0], na)
    if not second:
        return None
    # The non-parallel planes meet in one line. Any coordinate varying
    # along it is one-to-one. Require positive overlap, not an endpoint.
    p, q = first
    k = next(i for i in range(3) if p[i] != q[i])
    u, v = second
    lo = max(min(p[k], q[k]), min(u[k], v[k]))
    hi = min(max(p[k], q[k]), max(u[k], v[k]))
    if lo >= hi:
        return None
    t = ((lo + hi)/2 - p[k]) / (q[k] - p[k])
    return [float((x + t*(y-x)) / scale) for x, y in zip(p, q)]


def audit_sample(left, right):
    """Assess one pair of triangle lists. A triangle is three XYZ lists/tuples.

    PASS requires a strict separating projection, oriented left to right.
    FAIL requires a transverse crossing of two triangle interiors; witness_m
    is its rounded midpoint, with zero-based indices into the original lists.
    Otherwise UNKNOWN, including contact or possible containment. A proven
    crossing overrides unrelated degenerate triangles. No mutation or repair.
    """
    _validate(left)
    _validate(right)
    left, right, scale = _integer_regions(left, right)
    tested = candidates = 0

    def report(status, reason, *, indices=None, point=None, axis=None):
        return {"status": status, "reason": reason, "triangle_counts": [len(left), len(right)],
                "tested_pairs": tested, "aabb_candidates": candidates,
                "triangle_indices": indices, "witness_m": point, "separating_axis": axis}

    normals_a = [_normal(tri) for tri in left]
    normals_b = [_normal(tri) for tri in right]
    degenerate = (0, 0, 0) in normals_a or (0, 0, 0) in normals_b
    axis = _separating_axis(left, right)
    if axis:
        if degenerate:
            return report("UNKNOWN", "degenerate_triangle")
        return report("PASS", "separating_axis", axis=axis)

    boxes_b = [_bounds(tri) for tri in right]
    for i, a in enumerate(left):
        box = _bounds(a)
        for j, other in enumerate(boxes_b):
            if tested == MAX_PAIRS:
                return report("UNKNOWN", "pair_budget")
            tested += 1
            if any(x[1] < y[0] or y[1] < x[0] for x, y in zip(box, other)):
                continue
            if candidates == MAX_CANDIDATES:
                return report("UNKNOWN", "candidate_budget")
            candidates += 1  # AABB survivors admitted to exact testing
            point = _crossing(a, normals_a[i], right[j], normals_b[j], scale)
            if point is not None:
                return report("FAIL", "transverse_intersection", indices=[i, j], point=point)

    # Even zero AABB survivors can describe one shell wholly inside another.
    return report("UNKNOWN", "degenerate_triangle" if degenerate else "unresolved_overlap")
