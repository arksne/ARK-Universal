"""Bounded self-collision QA for piecewise-linear world-space capsules (metres).

Only the supplied head and tail trajectories are covered, not rotating arcs,
interpolation in a DCC, skin deformations or mesh contacts. PASS requires
strictly positive separation beyond the requested buffer for every eligible
pair throughout every interval. A witnessed failure overrides uncertainty.
"""

from collections import deque
from itertools import combinations, product
from math import hypot

MAX_PAIR_FRAMES = 100_000
MAX_SAMPLES = 300_000
MAX_INTERVAL_SAMPLES = 127
MAX_DEPTH = 12
MAX_FINDINGS = 32
EPS = 1e-9  # numerical guard, metres; input coordinates bounded to +/-10 km


def _name(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or not value.strip():
        raise ValueError("expected a nonempty name of at most 128 characters")
    return value


def _number(value, limit=10_000):
    if type(value) not in (int, float) or not -limit <= value <= limit:
        raise ValueError("expected a finite number within the metre limits")
    return float(value)


def _vector(point):
    if not isinstance(point, (list, tuple)) or len(point) != 3:
        raise ValueError("expected a 3D position in metres")
    return tuple(_number(v) for v in point)


def _profiles(capsules, allowed_pairs):
    if not isinstance(capsules, (list, tuple)) or not 1 <= len(capsules) <= 64:
        raise ValueError("expected 1 to 64 capsules")
    radii, parents = {}, {}
    for item in capsules:
        if not isinstance(item, dict) or item.keys() != {"bone", "radius_m", "parent"}:
            raise ValueError("each capsule requires bone, radius_m and parent (or null)")
        name = _name(item.get("bone"))
        radius = _number(item.get("radius_m"), 1000)
        if name in radii or radius <= 0:
            raise ValueError("duplicate capsule or nonpositive radius")
        radii[name] = radius
        parents[name] = None if item["parent"] is None else _name(item["parent"])
    for node in parents:
        visited = set()
        while node is not None:
            if node not in parents or node in visited:
                raise ValueError("unknown or cyclic capsule parent")
            visited.add(node)
            node = parents[node]

    if not isinstance(allowed_pairs, (list, tuple)) or len(allowed_pairs) > 2016:
        raise ValueError("invalid allowed_pairs")
    allowed = set()
    for entry in allowed_pairs:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError("expected a pair of capsule names")
        a, b = sorted(map(_name, entry))
        if a == b or a not in parents or b not in parents or (a, b) in allowed:
            raise ValueError("self, undeclared or duplicate allowed pair")
        allowed.add((a, b))
    pairs, excluded = [], []
    for a, b in combinations(sorted(parents), 2):
        adjacent = parents[a] == b or parents[b] == a
        if adjacent or (a, b) in allowed:
            excluded.append({"pair": [a, b], "reason": "adjacent" if adjacent else "allowed"})
        else:
            pairs.append((a, b))
    return radii, pairs, excluded


def _poses(frames, names):
    if not isinstance(frames, (list, tuple)) or not 2 <= len(frames) <= 600:
        raise ValueError("expected 2 to 600 frames")
    samples = []
    for row in frames:
        if not isinstance(row, dict) or not isinstance(row.get("bones"), dict):
            raise ValueError("each frame needs a bones mapping")
        time = row.get("frame")
        if (type(time) is not int or abs(time) > 1_000_000
                or (samples and time <= samples[-1][0])):
            raise ValueError("invalid or unordered frame numbers")
        segments = {}
        for name in names:
            bone = row["bones"].get(name)
            if not isinstance(bone, dict):
                raise ValueError("missing profiled bone")
            segments[name] = _vector(bone.get("head")), _vector(bone.get("tail"))
        samples.append((time, segments))
    return samples


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def _cross(a, b):
    return (a[1]*b[2] - a[2]*b[1], a[2]*b[0] - a[0]*b[2], a[0]*b[1] - a[1]*b[0])


def _at(a, b, t):
    return tuple(x + (y - x)*t for x, y in zip(a, b))


def _project(point, line):
    start, end = line
    edge = _sub(end, start)
    length2 = _dot(edge, edge)
    if length2 == 0:
        return start  # a sphere, or a segment below floating-point resolution
    t = _dot(_sub(point, start), edge) / length2
    return _at(start, end, max(0., min(1., t)))


def _separation(a, b):
    # Closest points on the four boundaries of [0,1]^2, plus the common
    # perpendicular if it lies inside both segments. Parallel cases need only
    # the boundaries. Every candidate is a valid pair of points (upper bound).
    candidates = [_sub(p, _project(p, b)) for p in a]
    candidates.extend(_sub(_project(p, a), p) for p in b)
    u, v, w = _sub(a[1], a[0]), _sub(b[1], b[0]), _sub(b[0], a[0])
    cross = _cross(u, v)
    det = _dot(cross, cross)
    if det > 0:
        s = _dot(_cross(w, v), cross) / det
        t = _dot(_cross(w, u), cross) / det
        if 0 <= s <= 1 and 0 <= t <= 1:
            candidates.append(_sub(_at(*a, s), _at(*b, t)))
    delta = min(candidates, key=lambda d: _dot(d, d))
    distance = hypot(*delta)
    if distance <= EPS:
        return distance, 0., None
    axis = [x / distance for x in delta]
    # Independent lower bound along a separating axis. Even a poor closest
    # point estimate on nearly parallel segments cannot alone certify PASS.
    lower = min(_dot(axis, x) for x in a) - max(_dot(axis, x) for x in b)
    return distance, max(0., lower), axis if lower >= distance - EPS else None


class _SampleLimit(Exception):
    pass


class _PairScan:
    def __init__(self, pair, radius_sum, margin, budget):
        self.pair = pair
        self.radius_sum = radius_sum
        self.margin = margin
        self.budget = budget
        self.count = 0
        self.best = None
        self.unknown = None
        self.unresolved = 0

    def sample(self, frame, a, b):
        if self.count >= self.budget:
            raise _SampleLimit
        self.count += 1
        distance, lower, direction = _separation(a, b)
        gap = distance - self.radius_sum
        if self.best is None or gap < self.best["clearance_m"]:
            self.best = {
                "frame": frame, "clearance_m": gap, "penetration_m": max(0., -gap),
                "correction": {"bone": self.pair[0], "direction": direction,
                               "minimum_shift_m": max(0., self.margin - gap)},
            }
        return gap < self.margin - EPS, lower - self.radius_sum, direction

    def interval(self, start, end, a0, a1, b0, b1, endpoint_hit):
        # Any relative velocity between two fixed segment parameters is a
        # convex combination of these four velocities. Their maximum norm
        # bounds how fast the minimum distance can change over normalized time.
        da = [_sub(y, x) for x, y in zip(a0, a1)]
        db = [_sub(y, x) for x, y in zip(b0, b1)]
        velocities = [_sub(x, y) for x, y in product(da, db)]
        speed = max(hypot(*v) for v in velocities)
        # Explore both halves before refining one difficult region. A sample
        # adds at most one net cell, bounding the queue by the same budget + 1.
        queue = deque([(0., 1., 0)])
        remaining = MAX_INTERVAL_SAMPLES
        pending = None
        while queue and remaining:
            lo, hi, depth = queue.popleft()
            mid = (lo + hi) / 2
            a = tuple(_at(x, y, mid) for x, y in zip(a0, a1))
            b = tuple(_at(x, y, mid) for x, y in zip(b0, b1))
            hit, lower, axis = self.sample(start + mid*(end - start), a, b)
            remaining -= 1
            if hit or endpoint_hit:
                return
            half = (hi - lo)/2
            if lower > self.margin + EPS + speed*half:
                continue
            if lower > self.margin + EPS and axis:
                # Lower is also a bound on the projection onto this fixed
                # axis. Tangential velocity need not consume normal clearance.
                projected = max(abs(_dot(axis, v)) for v in velocities)
                if lower > self.margin + EPS + projected*half:
                    continue
            if speed <= EPS or depth >= MAX_DEPTH:
                reason = "contact_within_tolerance" if speed <= EPS else "subdivision_budget"
                pending = pending or (reason, lo, hi)
            else:
                queue.extend(((lo, mid, depth + 1), (mid, hi, depth + 1)))
        if queue and not pending:
            lo, hi, _ = queue[0]
            pending = ("subdivision_budget", lo, hi)
        if pending:
            reason, lo, hi = pending
            self.unresolved += 1
            self.unknown = self.unknown or {
                "status": "UNKNOWN", "pair": list(self.pair), "reason": reason,
                "interval": [start + t*(end - start) for t in (lo, hi)],
            }

    def run(self, poses):
        a, b = self.pair
        hits = [self.sample(t, bones[a], bones[b])[0] for t, bones in poses]
        for i in range(len(poses) - 1):
            t0, prev = poses[i]
            t1, curr = poses[i+1]
            self.interval(t0, t1, prev[a], curr[a], prev[b], curr[b], hits[i] or hits[i+1])


def analyze_collisions(frames, capsules, allowed_pairs=(), *, clearance_m=0.,
                       interpolation="linear_world_endpoints"):
    """Return one deepest sampled witness per failing pair and first unresolved
    interval per uncertain pair, capped with explicit counts. Correction is a
    local translation hint, not a solved pose: exceed the shift, then recheck.
    A null direction means the normal is ambiguous. No inputs are mutated.
    """
    margin = _number(clearance_m, 1000)
    if margin < 0:
        raise ValueError("clearance must be nonnegative")
    _name(interpolation)
    radii, pairs, excluded = _profiles(capsules, allowed_pairs)
    poses = _poses(frames, radii)
    report = {
        "status": "UNKNOWN", "reason": None, "interpolation": interpolation,
        "required_clearance_m": margin, "pair_count": len(pairs),
        "pairs_checked": 0, "excluded_pairs": excluded, "sample_count": 0,
        "min_sampled_clearance_m": None, "max_sampled_penetration_m": None,
        "unresolved_intervals": 0, "findings": [], "findings_truncated": False,
    }
    if interpolation != "linear_world_endpoints":
        report["reason"] = "unsupported_interpolation"
    elif not pairs:
        report["reason"] = "no_eligible_pairs"
    elif len(pairs)*len(poses) > MAX_PAIR_FRAMES:
        report["reason"] = "pair_frame_budget"
    if report["reason"]:
        return report

    failures, uncertain = [], []
    for a, b in pairs:
        scan = _PairScan((a, b), radii[a] + radii[b], margin, MAX_SAMPLES - report["sample_count"])
        try:
            scan.run(poses)
            report["pairs_checked"] += 1
        except _SampleLimit:
            report["reason"] = "sample_budget"
        report["sample_count"] += scan.count
        report["unresolved_intervals"] += scan.unresolved
        if scan.best:
            gap = scan.best["clearance_m"]
            if report["min_sampled_clearance_m"] is None or gap < report["min_sampled_clearance_m"]:
                report["min_sampled_clearance_m"] = gap
                report["max_sampled_penetration_m"] = max(0., -gap)
            if gap < margin - EPS:
                failures.append({"status": "FAIL", "pair": [a, b], **scan.best})
        if scan.unknown:
            uncertain.append(scan.unknown)
        if report["reason"]:
            break
    failures.sort(key=lambda issue: issue["clearance_m"])
    issues = failures + uncertain
    report["findings"] = issues[:MAX_FINDINGS]
    report["findings_truncated"] = len(issues) > MAX_FINDINGS
    if failures:
        report["status"] = "FAIL"
    elif uncertain:
        report["reason"] = report["reason"] or uncertain[0]["reason"]
    elif not report["reason"]:
        report["status"] = "PASS"
    return report
