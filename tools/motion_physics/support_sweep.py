"""Sufficient support bounds for synchronized motion (Z up).

In the root model each point translates affinely and rotates uniformly per cut.
Projecting onto any unit direction, the chord error is at most R*dtheta²/8.
The COM uses the mass-weighted sum of these errors. The minimum inward
distance to fixed hull planes is concave inside; marker distance to its
own fixed anchor is convex. Thus endpoint clearances minus COM error and
endpoint distances plus individual marker errors suffice on a whole piece.

The caller binds all unwrapped channels, signed rest bases and local offsets
to the saved take. Native samples corroborate the model and anchor the soles;
they do NOT establish the motion between probes. No dynamics or load split.
"""
from collections import deque
from fractions import Fraction
import math

if __package__:
    from . import keyed_sweep, support
    from .run_surface import require
else:
    import keyed_sweep
    import support
    from run_surface import require


def _round(q, up):
    """Convert an exact rational outwards, including at subnormal scales."""
    x = float(q)
    if (up and x < q) or (not up and x > q):
        return math.nextafter(x, math.inf if up else -math.inf)
    return x


def _sqrt(q, up):
    """Dyadic enclosure of a rational square root without a libm assumption."""
    n, d = q.numerator, q.denominator
    shift = max(0, 70 + (d.bit_length() - n.bit_length()) // 2)
    scaled = n << (2*shift)
    root = math.isqrt(scaled // d)
    return Fraction(root + int(up and root*root*d < scaled), 1 << shift)


def _point(p, bound=100):
    require(type(p) in (list, tuple) and len(p) == 3, "invalid support point")
    return tuple(Fraction(support._number(x, "coordinate", -bound, bound)) for x in p)


def _dist2(a, b):
    return sum((x-y)**2 for x, y in zip(a, b))


def _hull(points):
    # Reuse #34's monotone chain and eight-ULP transverse-spread convention,
    # but evaluate orientation, distance squares and degeneracy exactly.
    poly = support._hull(points)
    if len(poly) < 3:
        return []
    a = poly[0]
    b = max(poly, key=lambda p: _dist2(a, p))
    ulp = Fraction(math.ulp(max(abs(float(v)) for p in poly for v in p)))
    area = max(abs(support._cross(a, b, p)) for p in poly)
    return [] if area**2 <= (8*ulp)**2 * _dist2(a, b) else poly


def _margin2(p, poly):
    """Signed squared distance. Outside a corner, use the closest segment."""
    sides = [(a, b, support._cross(a, b, p), _dist2(a, b)) for a, b in support._edges(poly)]
    if all(cross >= 0 for _, _, cross, _ in sides):
        return min(cross**2 / length2 for _, _, cross, length2 in sides)

    def distance2(a, b, cross, length2):
        dot = sum((x-u)*(v-u) for x, u, v in zip(p, a, b))
        if dot <= 0:
            return _dist2(p, a)
        if dot >= length2:
            return _dist2(p, b)
        return cross**2 / length2

    return -min(distance2(*side) for side in sides)


def standalone_window(cuts):
    """The same dyadic lattice, without the three-to-four-frame repair restriction."""
    return (type(cuts) is list and 2 <= len(cuts) <= 64
            and all(type(t) in (int, float) and abs(t) <= 1024 and t * 256 % 1 == 0 for t in cuts)
            and cuts[0] % 1 == cuts[-1] % 1 == 0
            and all(a < b for a, b in zip(cuts, cuts[1:]))
            and set(range(int(cuts[0]), int(cuts[-1])+1)) <= set(cuts))


class _Profile:
    def __init__(self, cuts, segments, contacts, options, *, standalone=False, native=False, window=None):
        # The longer native-only timeline can measure violations but cannot
        # certify an interval. Never enable it in assess or repair.
        require(type(standalone) is type(native) is bool and not (standalone and native),
                "invalid support domain")
        if native:
            valid = (type(cuts) is list and 2 <= len(cuts) <= 600
                     and all(type(t) is int and abs(t) <= 1e6 for t in cuts)
                     and cuts == list(range(cuts[0], cuts[0]+len(cuts))))
        else:
            valid = standalone_window(cuts) if standalone else keyed_sweep.can_bound(cuts)
        require(valid and type(segments) is list and len(segments) <= 128,
                "expected the keyed support domain")
        self.coordinate_bound = 1e4 if native else 100
        support._profile(segments)  # validate, but do not round the mass ratios
        total = sum(Fraction(s["kg"]) for s in segments)
        self.mass = {s["bone"]: (Fraction(s["kg"])/total, Fraction(s.get("fraction", .5)))
                     for s in segments}
        require(type(options) is dict and not options.keys() - {"min_margin_m", "max_drift_m"},
                "invalid options")
        self.minimum = Fraction(support._number(options.get("min_margin_m", 0), "minimum"))
        self.limit = Fraction(support._number(options.get("max_drift_m", .005), "drift"))
        require(type(contacts) is list and len(contacts) <= 600, "invalid contact list")
        windows = [{k: c[k] for k in ("id", "start", "end")} for c in contacts]
        first, last = int(cuts[0]), int(cuts[-1])
        if window is not None:
            lo, hi = window.source
            require((standalone or native) and window.bounds == (first, last)
                    and type(lo) is type(hi) is int and lo <= first < last <= hi and hi-lo < 600,
                    "invalid profile range for support window")
            first, last = lo, hi
        schedule = support._windows(first, last-first+1, windows)
        self.plants = {}
        for c in contacts:
            require(type(c) is dict and c.keys() == {"id", "start", "end", "bone", "markers_local_m"},
                    "invalid contact")
            support._name(c["bone"])
            markers = c["markers_local_m"]
            require(type(markers) is list and 1 <= len(markers) <= 128, "invalid marker count")
            for marker in markers:
                _point(marker, 1e4 if native else 10)
            self.plants[c["id"], c["start"]] = c
        self.anchors, self.hulls = {}, {}
        for i in range(len(schedule)):
            require(sum(len(self.plants[k]["markers_local_m"]) for k in self.active(first+i)) <= 128,
                    "too many active markers")
        if window is not None:
            window.seed(self)

    def active(self, a, b=None):
        # The closed interval's endpoints may see *additional* contacts.
        # Never borrow an endpoint-only foot for an open interval.
        return tuple(sorted(k for k, c in self.plants.items()
                            if c["start"] <= a and (a if b is None else b) <= c["end"]))

    def hull(self, active):
        if active not in self.hulls:
            self.hulls[active] = _hull(p[:2] for k in active for p in self.anchors[k])
        return self.hulls[active]

    def read(self, row, t, active):
        require(type(row) is dict and row.keys() == {"frame", "bones", "contacts"}
                and type(row["frame"]) in (int, float) and row["frame"] == t
                and type(row["bones"]) is dict and row["bones"].keys() == self.mass.keys()
                and type(row["contacts"]) is dict and row["contacts"].keys() == {k[0] for k in active},
                "invalid support observation")
        com = [Fraction(0)]*3
        points, markers = [], {}
        for name, (weight, f) in self.mass.items():
            bone = row["bones"][name]
            require(type(bone) is dict and bone.keys() == {"head", "tail"}, "invalid bone")
            head, tail = (_point(bone[k], self.coordinate_bound) for k in ("head", "tail"))
            points.extend((head, tail))
            for i in range(3):
                com[i] += weight*(head[i] + f*(tail[i]-head[i]))
        for k in active:
            group = row["contacts"][k[0]]
            require(type(group) is list and len(group) == len(self.plants[k]["markers_local_m"]),
                    "marker count changed")
            markers[k] = tuple(_point(p, self.coordinate_bound) for p in group)
            points.extend(markers[k])
        return com, markers, points

    def drift2(self, active, markers):
        return [_dist2(p, q) for k in active for p, q in zip(self.anchors[k], markers[k])]

    def witness(self, row, active, com, markers, *, all_samples=False):
        # Compare the exact squared quantities, not the display values.
        issues, margin = [], None
        hull = self.hull(active)
        if hull:
            d = _margin2(com[:2], hull)
            margin = float(_sqrt(d, False) if d >= 0 else -_sqrt(-d, False))
            if d < self.minimum**2:
                issues.append("outside_margin")
        drift = max(self.drift2(active, markers), default=Fraction(0))
        if drift > self.limit**2:
            issues.append("contact_drift")
        if issues or all_samples:
            return dict(frame=row["frame"], active_contacts=[k[0] for k in active],
                        com_m=list(map(float, com)), margin_m=margin, max_drift_m=float(_sqrt(drift, False)),
                        issues=issues, observed=row)


def replay_witness(cuts, mass_segments, contacts, options, anchor_rows, observed):
    """Rebuild a native witness from the integer clip and the observed pose."""
    profile = _Profile(cuts, mass_segments, contacts, options)
    frames = range(int(cuts[0]), int(cuts[-1])+1)
    require(type(anchor_rows) is list and len(anchor_rows) == len(frames), "missing anchor rows")
    t = observed["frame"]
    require(type(t) in (float, int) and cuts[0] <= t <= cuts[-1] and t*4096 % 1 == 0,
            "unexpected witness time")
    # A key interval need not be a power-of-two number of ticks. Merely
    # lying on the global grid does not make t one of its dyadic probes.
    a, b = next((a, b) for a, b in zip(cuts, cuts[1:]) if a <= t <= b)
    denominator = (Fraction(t-a)/Fraction(b-a)).denominator
    require(not denominator & (denominator-1), "unreachable witness time")
    for frame, row in zip(frames, anchor_rows):
        active = profile.active(frame)
        subset = dict(frame=row["frame"], contacts=row["contacts"],
                      bones={name: row["bones"][name] for name in profile.mass})
        _, markers, _ = profile.read(subset, frame, active)
        if t == frame:
            require(observed == subset, "witness differs from integer clip")
        profile.anchors.update((k, markers[k]) for k in active if k[1] == frame)
    active = profile.active(t)
    com, markers, _ = profile.read(observed, t, active)
    return profile.witness(observed, active, com, markers)


def _radii(profile, tracks, count):
    names = set(profile.mass) | {p["bone"] for p in profile.plants.values()}
    require(type(tracks) is dict and tracks.keys() == names and len(names) <= 128, "missing tracks")
    for tr in tracks.values():
        require(type(tr) is dict and tr.keys() == {"angles_rad", "length_m", "axis"}
                and type(tr["axis"]) is int and 0 <= tr["axis"] <= 2
                and type(tr["length_m"]) in (float, int) and 0 < tr["length_m"] <= 10
                and type(tr["angles_rad"]) is list and len(tr["angles_rad"]) == count
                and all(type(x) in (float, int) and -6.3 <= x <= 6.3 for x in tr["angles_rad"]),
                "unexpected support track")
    # A rod always lies on local +Y before rotation. Markers can be off-axis.
    masses = {name: weight*f*Fraction(tracks[name]["length_m"])
              for name, (weight, f) in profile.mass.items() if tracks[name]["axis"] != 1}
    markers = {}
    for k, plant in profile.plants.items():
        axis = tracks[plant["bone"]]["axis"]
        markers[k] = [_sqrt(sum(x*x for i, x in enumerate(_point(p)) if i != axis), True)
                      for p in plant["markers_local_m"]]
    return masses, markers


def assess(cuts, mass_segments, contacts, options, tracks, probe, *,
           reserve_m=2e-5, max_probes=1025, max_depth=12, standalone=False):
    """Probe(t) returns (ideal, native) rows shaped like blender_motion.sample.

    PASS leaves are [a,b,active_ids,lower_margin_m,upper_drift_m]. Native
    anchor positions are fixed, so each model point needs one reserve, not
    two. Failure to prove either inequality is UNKNOWN absent a measured
    violation. All proof arithmetic uses exact supplied binary values or
    enclosing bounds, including at user thresholds.
    """
    def bind(profile):
        masses, radii = _radii(profile, tracks, len(cuts))

        def root_errors(i, active):
            factors = {name: (Fraction(tr["angles_rad"][i+1])-Fraction(tr["angles_rad"][i]))**2/8
                       for name, tr in tracks.items()}
            com_error = sum((r*factors[name] for name, r in masses.items()), Fraction(0))
            errors = [r*factors[profile.plants[k]["bone"]] for k in active for r in radii[k]]
            return com_error, errors

        return root_errors

    return _assess(cuts, mass_segments, contacts, options, bind, probe,
                   reserve_m=reserve_m, max_probes=max_probes, max_depth=max_depth, standalone=standalone)


def _assess(cuts, mass_segments, contacts, options, bind, probe, *,
            reserve_m, max_probes, max_depth, standalone, phase_bounds=None, window=None):
    """Common interval proof. Bind trusted model code, never reported error estimates.

    The internal models enclose the second derivative on each complete cut.
    Its chord error scales by 1/4 under bisection, even for parented motion.
    The optional independent-key phase allowance does NOT scale: a snap
    can occur arbitrarily close to either endpoint of a small child span.
    """
    attempts = intervals = 0
    max_error2 = Fraction(0)
    leaves, samples = [], {}

    def report(status, reason, span=None, witness=None):
        proof = sorted(leaves) if status == "PASS" else []
        return dict(status=status, reason=reason, intervals=intervals, probes=attempts,
                    leaves=proof, witness=witness, unresolved_interval=span,
                    min_margin_m=min((r[3] for r in proof), default=None),
                    max_drift_m=max((r[4] for r in proof), default=None),
                    max_probe_error_m=_round(_sqrt(max_error2, True), True) if attempts else None)

    try:
        require(callable(probe) and type(reserve_m) in (int, float) and 0 < reserve_m <= 1
                and type(max_probes) is int and 2 <= max_probes <= 1025
                and type(max_depth) is int and 0 <= max_depth <= 12, "invalid support bounds")
        profile = _Profile(cuts, mass_segments, contacts, options, standalone=standalone, window=window)
        error_bounds = bind(profile)
        reserve, intervals = Fraction(reserve_m), len(cuts)-1
        if phase_bounds is not None:
            require(standalone and type(phase_bounds) is tuple and len(phase_bounds) == intervals
                    and all(type(row) is tuple and len(row) == 2
                            and all(type(x) is Fraction and x >= 0 for x in row)
                            for row in phase_bounds), "invalid independent phase allowance")
    except (ValueError, TypeError, KeyError, ArithmeticError):
        return report("UNKNOWN", "invalid_input")
    if len(cuts) > max_probes:
        return report("UNKNOWN", "probe_limit", [cuts[0], cuts[-1]])

    def take(t):
        nonlocal attempts, max_error2
        attempts += 1
        try:
            active = profile.active(t)
            model, native = probe(t)
            com, markers, predicted = profile.read(model, t, active)
            actual, measured, observed = profile.read(native, t, active)
            error = max(_dist2(a, b) for a, b in zip(predicted, observed))
            max_error2 = max(max_error2, error)
            if error > min(Fraction(1e-5), reserve/2)**2:
                return report("UNKNOWN", "model_disagreement")
            profile.anchors.update((k, measured[k]) for k in active if k[1] == t)
            witness = profile.witness(native, active, actual, measured)
            if witness:
                return report("FAIL", "native_support_violation", witness=witness)
            samples[t] = com, markers
        except (ValueError, TypeError, KeyError, ArithmeticError):
            return report("UNKNOWN", "invalid_sample")

    for t in cuts:
        rejection = take(t)
        if rejection:
            return rejection

    queue = deque()
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        active = profile.active(a, b)
        com_error, errors = error_bounds(i, active)
        # A truncated marker list must never silently omit the last sole.
        require(type(com_error) is Fraction and com_error >= 0
                and len(errors) == sum(len(profile.anchors[k]) for k in active)
                and all(type(e) is Fraction and e >= 0 for e in errors),
                "invalid support chord bounds")
        floor = phase_bounds[i] if phase_bounds is not None else (0, 0)
        queue.append((a, b, active, com_error, errors, floor, 0))

    # Breadth first to find native violations before exhausting a tight region.
    unresolved = None
    while queue:
        a, b, active, com_error, errors, floor, depth = queue.popleft()
        hull = profile.hull(active)
        if not hull:
            reason = "degenerate_support" if active else "no_support"
            unresolved = unresolved or (reason, [a, b])
            continue
        margin2 = min(_margin2(samples[t][0][:2], hull) for t in (a, b))
        lo, hi = (profile.drift2(active, samples[t][1]) for t in (a, b))
        upper = reserve + floor[1] + max(_sqrt(max(x, y), True)+e for x, y, e in zip(lo, hi, errors))
        lower = _sqrt(max(Fraction(0), margin2), False) - reserve - floor[0] - com_error
        if lower >= profile.minimum and upper <= profile.limit:
            leaves.append([a, b, [k[0] for k in active], _round(lower, False), _round(upper, True)])
            continue
        # A split cannot improve an affine span's worst endpoint or its
        # phase floor. Still search curved spans for a real violation,
        # even if another bound is already inconclusive at an endpoint.
        if phase_bounds is not None and not com_error and not any(errors):
            unresolved = unresolved or ("phase_reserve", [a, b])
            continue
        mid = (a+b)/2
        if depth == max_depth or mid*4096 % 1:
            reason = "depth_limit" if depth == max_depth else "time_resolution"
            unresolved = unresolved or (reason, [a, b])
            continue
        if attempts == max_probes:
            return report("UNKNOWN", "probe_limit", [a, b])
        rejection = take(mid)
        if rejection:
            return rejection
        child = (active, com_error/4, [e/4 for e in errors], floor, depth+1)
        queue.extend(((a, mid, *child), (mid, b, *child)))

    if unresolved:
        return report("UNKNOWN", *unresolved)
    return report("PASS", "support_chord_bound")
