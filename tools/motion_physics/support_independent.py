"""Independent LINEAR scalar keys for read-only rigid-chain support.

No synchronizing the action or chord-fitting evaluated native poses. Split on
the union of genuine knots and integer cuts, but interpolate each scalar on
its OWN stored binary32 segment. Persist the original pairs, not the union
samples. Native near-key observations and the phase envelope are separate:
the former can expose a failure, the latter can only prevent a PASS.
"""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from types import MappingProxyType

if __package__:
    from . import keyed_sweep, support_audit, support_chains, support_sweep
    from .repair_policy import LIMIT
    from .rigid_motion import _rotation, _transform
    from .run_surface import require
else:
    import keyed_sweep
    import support_audit
    import support_chains
    import support_sweep
    from repair_policy import LIMIT
    from rigid_motion import _rotation, _transform
    from run_surface import require


# Blender 4.3.2 fcurve_eval_keyframes_interpolate: 0.0001 frame key
# tolerance. For an unscaled frame in +/-1024, rounding to binary32 (even
# allowing another rounded subframe) plus this tolerance fits in 1/4096.
# This is a timing model, not a proof of native arithmetic or playback.
PHASE = Fraction(1, 4096)
STEP = 1/16384


@dataclass(frozen=True)
class _Scalar:
    times: tuple
    values: tuple

    def at(self, t, *, snap=False):
        if not self.times:
            return self.values[0]
        i = min(bisect_right(self.times, t)-1, len(self.times)-2)
        a, b = self.times[i:i+2]
        x, y = self.values[i:i+2]
        # Only evaluated on specified +/- STEP probes. Keys are separated
        # by >= 1/256 frame. A nearby *different* scalar must not snap.
        if snap and t-a == STEP:
            return x
        if snap and b-t == STEP:
            return y
        return x + (y-x)*Fraction(t-a)/Fraction(b-a)


@dataclass(frozen=True)
class _Model:
    cuts: tuple
    links: MappingProxyType
    tracks: MappingProxyType
    near_key_times: tuple


def _scalar(raw, times, cuts, limit, *, window=None):
    def valid(x):
        return keyed_sweep._exact(x) and abs(x) <= limit

    if times is None:
        require(valid(raw), "invalid static scalar or missing source channel")
        return _Scalar((), (Fraction(raw),))
    if window is None:
        covers = times[0] == cuts[0] and times[-1] == cuts[-1]
    else:
        # An outside knot nearer than the original lattice spacing could
        # snap into an endpoint. Never treat such a knot as irrelevant.
        covers = (times[0] <= cuts[0] and times[-1] >= cuts[-1]
                  and all(abs(t) <= 1024 and t * 256 % 1 == 0 for t in times))
    require(type(raw) is list and len(raw) == len(times) >= 2 and covers and all(
                type(p) is list and len(p) == 2 and keyed_sweep._exact(p[0]) and p[0] == t and valid(p[1])
                for p, t in zip(raw, times)), "expected original bounded binary32 pairs spanning the window")
    return _Scalar(tuple(times), tuple(Fraction(p[1]) for p in raw))


def _bounds(model, profile, i):
    """Per-span floor, before bisection, in metres.

    K_j bounds ||B_1|| ... ||B_j||. Telescoping two products of
    noncommuting rotations bounds their difference by K_j times the sum
    of individual phase errors through j. Use the parent factor for the
    offset and the full path for the local vector. COM weights multiply
    bounds, not signed velocities. Norms enclose all three coordinates.
    """
    a, b = model.cuts[i:i+2]
    scale = PHASE / Fraction(b-a)
    angles, factors, heads = {}, {}, {}
    for name, link in model.links.items():
        parent = link.parent
        # The exact union values lie on one original LINEAR scalar segment.
        # Ratio of their change to b-a equals that original scalar's slope.
        angles[name] = angles.get(parent, 0) + abs(link.angles[i+1] - link.angles[i])*scale
        factors[name] = link.gain * angles[name]
        if parent is None:
            deltas = [(y-x)*scale for x, y in zip(*link.locations[i:i+2])]
            heads[name] = link.gain * support_chains._radius(deltas)
        else:
            heads[name] = heads[parent] + factors[parent]*link.radius
    com = sum(w*(heads[name] + factors[name]*f*Fraction(model.links[name].length))
              for name, (w, f) in profile.mass.items())
    worst = Fraction(0)
    for key in profile.active(a, b):
        plant = profile.plants[key]
        name = plant["bone"]
        for point in plant["markers_local_m"]:
            worst = max(worst, heads[name] + factors[name]*support_chains._radius(point))
    return com, worst


def validate(raw, motion, cuts, channels, *, window=None):
    """Bind every scalar to the full action schedule before compiling the union."""
    require(support_audit.schedule(motion, channels, window=window)[0] == cuts, "inconsistent independent cuts")
    knots = {(path, axis): times for path, axis, times in channels}
    require(all(path.startswith('pose.bones["') and path.endswith(('"].location', '"].rotation_euler'))
                and axis < 3 for path, axis in knots), "unsupported model channel")
    tracks, contributing = {}, set()
    scalar_for = partial(_scalar, window=window)

    def build(name, row, links, count):
        path = 'pose.bones["' + name.translate(support_audit._ESCAPE) + '"].'
        axis, locations = row["axis"], row["locations"]
        axes = [j for j in range(3) if (path+"rotation_euler", j) in knots]
        require(type(locations) is list and len(locations) == 3 and type(axis) is int
                and (axes == [axis] or not axes and axis == 0 and row["angles"] == 0),
                "expected three locations and at most one Euler channel")
        xyz = tuple(scalar_for(value, knots.get((path+"location", j)), cuts, LIMIT["location"])
                    for j, value in enumerate(locations))
        angle = scalar_for(row["angles"], knots.get((path+"rotation_euler", axis)), cuts,
                           2*LIMIT["rotation_euler"])
        tracks[name] = (*xyz, angle)
        for scalar in tracks[name]:
            contributing.update(scalar.times[1:-1] if window is None else scalar.times)
        return support_chains._rest(row, links, [tuple(s.at(t) for s in xyz) for t in cuts],
                                    [angle.at(t) for t in cuts])

    model = support_chains._build(raw, motion, cuts, build, window=window)
    # The edges of a query may be genuine knots on only some scalars.
    # Observe only the inward side there; never judge an outside pose.
    times = tuple(t+d for t in sorted(contributing) for d in (-STEP, STEP)
                  if cuts[0] < t+d < cuts[-1])
    require(len(times) <= (124 if window is None else 126) and all(support_audit.exact_time(t) for t in times),
            "near-key time precision or budget")
    return _Model(model.cuts, model.links, MappingProxyType(tracks), times)


def phase_bounds(model, motion, *, window=None):
    # These depend on declared masses, plant windows and marker radii, not
    # just the take. Never reuse a previous load's allowance on the same rig.
    profile = support_sweep._Profile(list(model.cuts), motion["mass_segments"], motion["contacts"],
                                     motion["support_options"], standalone=True, window=window)
    return tuple(_bounds(model, profile, i) for i in range(len(model.cuts)-1))


def options(model, *, window=None):
    # Always leave room for up to 63 unvisited mandatory midpoints.
    earlier = len(window.starts) if window is not None else 0
    return dict(support_audit.SWEEP_OPTIONS,
                max_probes=support_audit.SWEEP_OPTIONS["max_probes"]-len(model.near_key_times)-earlier)


def predict(model, names, contacts, t):
    """Predict a native cross-check. The smooth trajectory drives the proof."""
    if t not in model.near_key_times:
        return support_chains.predict(model, names, contacts, t, keyed_sweep.progress(model.cuts, t))
    poses, rotations = {}, {}
    for name, link in model.links.items():
        x, y, z, angle = model.tracks[name]
        rad = angle.at(t, snap=True)
        if rad not in rotations:
            rotations[rad] = _rotation(rad, rad, 0)
        offset = link.offset
        if link.parent is None:
            local = [float(s.at(t, snap=True)) for s in (x, y, z)]
            offset = [a+b for a, b in zip(offset, _transform(link.basis, local))]
        poses[name] = offset, rotations[rad]
    return support_chains._world(model, names, contacts, t, poses)


def sweep(motion, model, sample_at, *, window=None):
    masses, contacts = motion["mass_segments"], motion["contacts"]
    names, times = [s["bone"] for s in masses], []

    def probe(t):
        times.append(t)
        return predict(model, names, contacts, t), sample_at(t)

    def bind(profile):
        return partial(support_chains.errors, model, profile)

    bounds = phase_bounds(model, motion, window=window)
    result = support_sweep._assess(list(model.cuts), masses, contacts, motion["support_options"],
                                   bind, probe, standalone=True, phase_bounds=bounds,
                                   window=window, **options(model, window=window))
    require(result["probes"] == len(times) > 0 and result["reason"] not in ("invalid_input", "invalid_sample"),
            "cannot reconstruct independent support sweep")
    result["phase_allowance_frames"] = float(PHASE)
    result["phase_bounds"] = [
        dict(start=a, end=b, com_m=support_sweep._round(c, True), max_marker_m=support_sweep._round(m, True))
        for a, b, (c, m) in zip(model.cuts, model.cuts[1:], bounds)]
    return result, sorted(times)
