"""Pure parent-chain support model. Qualification of the native rig is separate.

On one synchronized cut, let Q_j = B_1 R_1 ... B_j R_j and let A_j be the
sum of absolute unwrapped angular changes through joint j. With an affine
root head, a point is head + sum(Q_{j-1} d_j) + Q_leaf v. Use the stored
rest bases B exactly as supplied, not a snapped rotation or an inverse.

A rotation and its first two derivatives in normalized time have operator
norms bounded by 1, |delta| and delta². The product rule (including both
orders for each mixed derivative) therefore gives ||Q_j''|| <= K_j A_j²,
even for noncommuting axes, with K_j bounding the product of rest norms.
Each term's Euclidean chord error is at most its vector length times this
bound / 8. An offset uses the PARENT prefix; v uses the complete path.
"""
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType

if __package__:
    from . import keyed_sweep, support_sweep
    from .repair_policy import LIMIT
    from .rigid_motion import _rotation, _transform
    from .run_surface import require
else:
    import keyed_sweep
    import support_sweep
    from repair_policy import LIMIT
    from rigid_motion import _rotation, _transform
    from run_surface import require


@dataclass(frozen=True)
class _Link:
    parent: str | None
    basis: tuple
    offset: tuple
    locations: tuple
    axis: int
    angles: tuple
    length: float
    gain: Fraction
    path_l1: Fraction
    radius: Fraction


@dataclass(frozen=True)
class _Model:
    cuts: tuple
    links: MappingProxyType


def _vector(v, bound, *, binary32=True):
    return (type(v) is list and len(v) == 3
            and all(type(x) in (int, float) and abs(x) <= bound
                    and (not binary32 or keyed_sweep._exact(x)) for x in v))


def _gain(rows):
    """||B||_2 <= sqrt(1 + ||B'B-I||_inf) <= 1 + ||B'B-I||_inf."""
    require(type(rows) is list and len(rows) == 3 and all(_vector(v, 2) for v in rows),
            "invalid binary32 rest basis")
    matrix = [tuple(map(Fraction, row)) for row in rows]
    (a, b, c), (d, e, f), (g, h, i) = matrix
    determinant = a*(e*i-f*h) - b*(d*i-f*g) + c*(d*h-e*g)
    columns = list(zip(*matrix))
    error = max(sum(abs(dot-int(r == s)) for s, dot in enumerate(_transform(columns, v)))
                for r, v in enumerate(columns))
    require(determinant > 0 and error <= Fraction(1, 100000), "unsupported rest basis")
    return 1 + error


def _radius(point):
    return support_sweep._sqrt(sum(Fraction(x)**2 for x in point), True)


def _link(name, row, links, count):
    locations, angles = row["locations"], row["angles"]
    require(type(angles) is list and len(angles) == count
            and all(keyed_sweep._exact(a) and abs(a) <= 2*LIMIT["rotation_euler"] for a in angles)
            and type(locations) is list and len(locations) == count
            and all(_vector(v, LIMIT["location"]) for v in locations),
            "invalid chain transform or animation")
    return _rest(row, links, locations, angles)


def _rest(row, links, locations, angles):
    """Combine an explicitly validated animation track and a native rest transform."""
    parent = row["parent"]
    basis, offset, axis, length = row["basis"], row["offset"], row["axis"], row["length"]
    require(_vector(offset, 10, binary32=parent is not None)
            and type(axis) is int and 0 <= axis <= 2
            and keyed_sweep._exact(length) and 0 < length <= 10,
            "invalid chain transform or animation")
    gain = _gain(basis)
    path_l1 = radius = Fraction(0)
    if parent is not None:
        require(not any(any(v) for v in locations), "child location must be zero")
        gain *= links[parent].gain
        path_l1 = links[parent].path_l1 + sum(abs(Fraction(x)) for x in offset)
        require(path_l1 <= 50, "chain offsets exceed 50 m")
        radius = _radius(offset)
    return _Link(parent, tuple(map(tuple, basis)), tuple(offset), tuple(map(tuple, locations)),
                 axis, tuple(angles), length, gain, path_l1, radius)


def _channels(motion, links, cuts, channels):
    if __package__:
        from .support_audit import _ESCAPE, schedule
    else:
        from support_audit import _ESCAPE, schedule

    require(schedule(motion, channels)[0] == cuts, "inconsistent chain schedule")
    knots = {(path, axis): times for path, axis, times in channels}
    require(all(path.startswith('pose.bones["') and path.endswith(('"].location', '"].rotation_euler'))
                and axis < 3 for path, axis in knots), "unsupported model channel")
    for name, link in links.items():
        path = 'pose.bones["' + name.translate(_ESCAPE) + '"].'
        rotations = []
        for axis, values in enumerate(zip(*link.locations)):
            times = knots.get((path + "location", axis))
            require((times is None and min(values) == max(values)) or times == cuts,
                    "missing or unsynchronized chain translation")
            times = knots.get((path + "rotation_euler", axis))
            if times is not None:
                require(times == cuts, "unsynchronized chain rotation")
                rotations.append(axis)
        require(rotations == [link.axis] or not rotations and link.axis == 0 and not any(link.angles),
                "missing or inconsistent chain rotation")


def validate(raw, motion, cuts, channels=None):
    """Freeze exactly the contributors and all their ancestors, parent first.

    Caller validates the motion profile. Supply channels on native extraction
    and receipt verification; omit only for math on an already bound schedule.
    """
    model = _build(raw, motion, cuts, _link)
    if channels is not None:
        _channels(motion, model.links, cuts, channels)
    return model


def _build(raw, motion, cuts, make_link, *, window=None):
    require(type(raw) is dict and 1 <= len(raw) <= 128
            and support_sweep.standalone_window(cuts)
            and type(motion["first"]) is type(motion["last"]) is int
            and (motion["first"], motion["last"]) == (cuts[0], cuts[-1]),
            "invalid chain domain")
    profile = support_sweep._Profile(cuts, motion["mass_segments"], motion["contacts"],
                                     motion["support_options"], standalone=True, window=window)
    names = set(profile.mass) | {p["bone"] for p in profile.plants.values()}
    links = {}
    fields = {"parent", "basis", "offset", "locations", "axis", "angles", "length"}
    for tip in sorted(names):
        # Walk to the root even for shared prefixes: a previously visited
        # ancestor still counts towards this path's eight-link depth limit.
        name, path = tip, []
        while name is not None:
            require(type(name) is str and name.strip() and len(name) <= 128 and "\0" not in name
                    and name in raw and name not in path and len(path) < 8,
                    "missing, cyclic or over-depth chain")
            row = raw[name]
            require(type(row) is dict and row.keys() == fields, "invalid chain fields")
            path.append(name)
            name = row["parent"]
        for name in reversed(path):
            if name not in links:
                links[name] = make_link(name, raw[name], links, len(cuts))
    require(raw.keys() == links.keys(), "unexpected bones outside support chains")
    return _Model(tuple(cuts), MappingProxyType(links))


def predict(model, names, contacts, t, progress):
    """Evaluate modeled poses without consulting the observed native points."""
    cuts = model.cuts
    require(type(progress) in (int, float) and progress == keyed_sweep.progress(cuts, t)
            and t*4096 % 1 == 0, "inconsistent chain phase")
    i = min(int(progress), len(cuts)-2)
    # For an independent grid observation the phase need not be dyadic.
    u = Fraction(t-cuts[i]) / Fraction(cuts[i+1]-cuts[i])
    rotations, poses = {}, {}
    for name, link in model.links.items():
        pair = link.angles[i:i+2]
        if pair not in rotations:
            rotations[pair] = _rotation(*pair, u)
        offset = link.offset
        if link.parent is None:
            x, y = link.locations[i:i+2]
            local = [float((1-u)*Fraction(a) + u*Fraction(b)) for a, b in zip(x, y)]
            offset = [a+b for a, b in zip(offset, _transform(link.basis, local))]
        poses[name] = offset, rotations[pair]

    return _world(model, names, contacts, t, poses)


def _world(model, names, contacts, t, poses):
    def world(name, point):
        # Depth <= 8, gain < 1.000081. Even with an off-axis marker each
        # intermediate vector norm is below sqrt(3)*10 + 1.000081 *
        # (50 + sqrt(3)*11) < 87 m. Binary64 products/sums stay below 128
        # (absolute rounding <= 2^-46), and _rotation's exact Taylor pair
        # has component error < 2e-16 after rounding. A local step adds
        # < 1e-12 m, hence < 1e-10 m total, NOT a native Blender guarantee.
        while name is not None:
            link = model.links[name]
            offset, (c, s) = poses[name]
            j, k = (link.axis+1) % 3, (link.axis+2) % 3
            rotated = list(point)
            rotated[j], rotated[k] = c*point[j] - s*point[k], s*point[j] + c*point[k]
            point = [a+b for a, b in zip(offset, _transform(link.basis, rotated))]
            name = link.parent
        return point

    bones = {name: dict(head=world(name, (0, 0, 0)), tail=world(name, (0, model.links[name].length, 0)))
             for name in names}
    active = {c["id"]: [world(c["bone"], p) for p in c["markers_local_m"]]
              for c in contacts if c["start"] <= t <= c["end"]}
    return dict(frame=t, bones=bones, contacts=active)


def errors(model, profile, i, active):
    """Outward chord-error bounds on cut i, in Profile.drift2 marker order."""
    require(type(i) is int and 0 <= i < len(model.cuts)-1
            and active == profile.active(model.cuts[i], model.cuts[i+1]), "invalid chain interval")
    travel, factors, heads = {}, {}, {}
    for name, link in model.links.items():
        parent = link.parent
        delta = abs(Fraction(link.angles[i+1]) - Fraction(link.angles[i]))
        travel[name] = travel.get(parent, 0) + delta
        factors[name] = link.gain * travel[name]**2 / 8
        heads[name] = (Fraction(0) if parent is None
                       else heads[parent] + factors[parent]*link.radius)
    com = sum(weight * (heads[name] + factors[name]*f*Fraction(model.links[name].length))
              for name, (weight, f) in profile.mass.items())
    markers = []
    for key in active:
        contact = profile.plants[key]
        name = contact["bone"]
        markers.extend(heads[name] + factors[name]*_radius(v) for v in contact["markers_local_m"])
    return com, markers
