"""Shared inputs, exact time schedules and portable replay for support-only audits."""
from fractions import Fraction
from functools import partial
import json
import math

if __package__:
    from . import blender_motion, collision, keyed_sweep, support_sweep
    from .repair_policy import LIMIT
    from .rigid_motion import _Root, predict
    from .run import MAX_BYTES
    from .run_surface import require
else:
    import blender_motion
    import collision
    import keyed_sweep
    import support_sweep
    from repair_policy import LIMIT
    from rigid_motion import _Root, predict
    from run import MAX_BYTES
    from run_surface import require


SWEEP_OPTIONS = {"reserve_m": 2e-5, "max_depth": 12, "max_probes": 1025}
MAX_TIMES = SWEEP_OPTIONS["max_probes"] + 63  # fixed midpoints not visited by the adaptive search


def encode(obj):
    """Bound the serialized receipt as we write, including escaped Unicode names."""
    data = bytearray()
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)
    for chunk in encoder.iterencode(obj):
        data.extend(chunk.encode("ascii"))
        if len(data) >= MAX_BYTES:
            raise ValueError("support evidence exceeds 16 MiB; use a shorter window")
    data.append(10)
    return bytes(data)


def validate_motion(motion):
    """Use the existing Blender profile. No capsule, lock or collision is required."""
    names = blender_motion.validate_spec(motion)
    first, last = motion["first"], motion["last"]
    contacts = motion["contacts"]
    require(not any("\0" in n for n in [motion["armature"], *names, *(c["id"] for c in contacts)]),
            "invalid name")
    support_sweep._Profile(list(range(first, last+1)), motion["mass_segments"], contacts,
                           motion["support_options"], native=True)
    # The excluded proxy data must still be structurally valid. Never
    # synthesize an actual collision or lock verdict from these fields.
    if motion["capsules"]:
        collision._profiles([dict(c, parent=None) for c in motion["capsules"]], motion["allowed_pairs"])
    else:
        require(motion["allowed_pairs"] == [], "allowed pairs require declared capsules")
    require(0 <= collision._number(motion["clearance_m"], 1000), "invalid clearance")
    frames = motion["locked_frames"]
    require(type(frames) is list and all(type(t) is int and first <= t <= last for t in frames)
            and len(frames) == len(set(frames))
            and len(motion["locked_bones"]) == len(set(motion["locked_bones"])), "invalid lock lists")


def exact_time(t):
    """Blender gets an integer plus a binary32 subframe, not one binary64 value."""
    return (keyed_sweep._exact(t) and keyed_sweep._exact(t % 1)
            and math.floor(t)+(t % 1) == t)


def schedule(motion, channels, *, window=None):
    """Return all cuts, mandatory native times and a possible model blocker.

    Longer clips and unsupported channels are still useful diagnostics.
    Never round an authored key, project it onto a grid or discard it to
    obtain a certificate. Measure whole sets of times within the budget.
    """
    first, last = motion["first"], motion["last"]
    integers = list(range(first, last+1))
    # Window receipts retain all source times, even on curves bracketing
    # the entire query. Only in-window keys are native observation cuts.
    low, high = (first, last) if window is None else (-1_000_000, 1_000_000)
    knots = set(integers)
    require(type(channels) is list and len(channels) <= 1536, "unexpected action schedule")
    previous, count = None, 0
    for row in channels:
        require(type(row) is list and len(row) == 3, "invalid channel")
        name, index, times = row
        require(type(name) is str and name.strip() and "\0" not in name and len(name) <= 512
                and type(index) is int and 0 <= index <= 3
                and (previous is None or previous < (name, index))
                and type(times) is list and times, "noncanonical channel")
        count += len(times)
        require(count <= 32768 and all(keyed_sweep._exact(t) and low <= t <= high for t in times)
                and all(a < b for a, b in zip(times, times[1:])), "invalid channel times")
        previous = name, index
        knots.update(t for t in times if first <= t <= last)
    return native_grid(sorted(knots), integers, window=window)


def native_grid(cuts, integers, *, window=None):
    """Choose whole mandatory sets after validation of ordered cut labels."""
    budget = MAX_TIMES - (len(window.starts) if window is not None else 0)
    if len(cuts) > budget:
        return cuts, integers, "cut_budget"
    if not all(map(exact_time, cuts)):
        return cuts, integers, "time_precision"
    if len(cuts)*2-1 > budget:
        return cuts, cuts, "cut_budget"
    mids = [(a+b)/2 for a, b in zip(cuts, cuts[1:])]
    if not all(exact_time(t) and Fraction(t) == (Fraction(a)+Fraction(b))/2
               for t, a, b in zip(mids, cuts, cuts[1:])):
        return cuts, cuts, "time_precision"
    reason = None
    if len(cuts) > 64:
        reason = "cut_budget"
    elif not support_sweep.standalone_window(cuts):
        reason = "time_lattice"
    return cuts, sorted(cuts + mids), reason


def _vector(value, bound):
    return (type(value) is list and len(value) == 3
            and all(type(x) in (float, int) and abs(x) <= bound for x in value))


def _basis(rows):
    if not (type(rows) is list and len(rows) == 3 and all(_vector(row, 1) for row in rows)
            and all(sorted(map(abs, row)) == [0, 0, 1] for row in (*rows, *zip(*rows)))):
        return False
    (a, b, c), (d, e, f), (g, h, i) = rows
    return a*(e*i-f*h) - b*(d*i-f*g) + c*(d*h-e*g) == 1


def _roots(raw, motion, cuts):
    required = {item["bone"] for item in motion["mass_segments"] + motion["contacts"]}
    require(type(raw) is dict and raw.keys() == required and support_sweep.standalone_window(cuts),
            "incomplete support roots or unsupported cuts")
    roots = {}
    for name, row in raw.items():
        require(type(row) is dict and row.keys() == {"basis", "centres", "axis", "angles", "length"}
                and _basis(row["basis"]) and type(row["axis"]) is int and 0 <= row["axis"] <= 2
                and type(row["angles"]) is list and len(row["angles"]) == len(cuts)
                and all(keyed_sweep._exact(a) and abs(a) <= 2*LIMIT["rotation_euler"] for a in row["angles"])
                and keyed_sweep._exact(row["length"]) and 0 < row["length"] <= 10
                and type(row["centres"]) is list and len(row["centres"]) == len(cuts)
                and all(_vector(p, 11) for p in row["centres"]), "invalid signed-permutation root")
        roots[name] = _Root(**row)
    return roots


# Blender 4.3.2's BLI_str_escape for pose.bones["…"] RNA paths.
_ESCAPE = str.maketrans({"\\": r"\\", '"': r'\"', "\t": r"\t", "\n": r"\n",
                         "\r": r"\r", "\a": r"\a", "\b": r"\b", "\f": r"\f"})


def _chains():
    # Keep the original root-only path independent of the optional model.
    if __package__:
        from . import support_chains
    else:
        import support_chains
    return support_chains


def check_channels(motion, roots, cuts, channels, *, rigid_chains=False):
    """An inserted integer cut is not evidence of an actual synchronized key."""
    if rigid_chains:
        _chains().validate(roots, motion, cuts, channels)
        return
    model = _roots(roots, motion, cuts)
    knots = {(path, axis): times for path, axis, times in channels}
    require(all(path.startswith('pose.bones["') and path.endswith(('"].location', '"].rotation_euler'))
                and axis < 3 for path, axis in knots), "unsupported model channel")
    for name, root in model.items():
        path = 'pose.bones["' + name.translate(_ESCAPE) + '"].'
        rotations = []
        for axis in range(3):
            for prop in ("location", "rotation_euler"):
                times = knots.get((path + prop, axis))
                if times is not None:
                    require(times == cuts, "unsynchronized support track")
                    if prop == "rotation_euler":
                        rotations.append(axis)
        require(rotations == [root.axis] or not rotations and root.axis == 0 and not any(root.angles),
                "missing or inconsistent angular channel")
        for row, values in zip(root.basis, zip(*root.centres)):
            local = next(i for i, x in enumerate(row) if x)
            require(max(values) == min(values) or (path+"location", local) in knots,
                    "missing translation channel for changing centre")


def _trajectory(raw, motion, cuts, rigid_chains):
    """Both callers have already checked the action against the measured channels."""
    if rigid_chains:
        module = _chains()
        return module.validate(raw, motion, cuts), module.predict
    return _roots(raw, motion, cuts), predict


def sweep(motion, roots, cuts, sample_at, *, rigid_chains=False):
    """Run the interval proof using a native sampler or the replayed poses."""
    model, prediction = _trajectory(roots, motion, cuts, rigid_chains)
    masses, contacts = motion["mass_segments"], motion["contacts"]
    names, times = [s["bone"] for s in masses], []

    def probe(t):
        times.append(t)
        progress = keyed_sweep.progress(cuts, t)
        return prediction(model, names, contacts, t, progress), sample_at(t)

    if rigid_chains:
        def bind(profile):
            return partial(_chains().errors, model, profile)

        result = support_sweep._assess(cuts, masses, contacts, motion["support_options"], bind,
                                       probe, standalone=True, **SWEEP_OPTIONS)
    else:
        tracks = {name: dict(axis=r.axis, length_m=r.length, angles_rad=r.angles) for name, r in model.items()}
        result = support_sweep.assess(cuts, masses, contacts, motion["support_options"], tracks,
                                      probe, standalone=True, **SWEEP_OPTIONS)
    require(result["probes"] == len(times) > 0 and result["reason"] not in ("invalid_input", "invalid_sample"),
            "cannot reconstruct support sweep")
    return result, sorted(times)


def check_additional(motion, roots, cuts, rows, adaptive, result, *, rigid_chains=False):
    """Check mandatory midpoints not visited by the adaptive proof.

    A particularly easy span may be certified at its two ends. Native
    disagreement within that span must still block the overall proof.
    """
    if result["status"] != "PASS":
        return
    model, prediction = _trajectory(roots, motion, cuts, rigid_chains)
    check_rows(motion, cuts, rows, adaptive, result,
               lambda names, contacts, t: prediction(model, names, contacts, t, keyed_sweep.progress(cuts, t)))


def check_rows(motion, cuts, rows, adaptive, result, predict_at, *, window=None):
    """Compare every additional observation, including off-grid snap diagnostics."""
    contacts = motion["contacts"]
    profile = support_sweep._Profile(cuts, motion["mass_segments"], contacts,
                                     motion["support_options"], standalone=True, window=window)
    known = set(adaptive)
    largest = Fraction(0)
    for row in rows:
        t = row["frame"]
        if t not in known:
            active = profile.active(t)
            predicted = predict_at(profile.mass, contacts, t)
            actual = profile.read(row, t, active)[2]
            ideal = profile.read(predicted, t, active)[2]
            largest = max(largest, max(support_sweep._dist2(a, b) for a, b in zip(actual, ideal)))
    result["max_additional_error_m"] = support_sweep._round(support_sweep._sqrt(largest, True), True)
    if largest > Fraction(1e-5)**2 and result["status"] == "PASS":
        result.update(status="UNKNOWN", reason="model_disagreement", leaves=[],
                      min_margin_m=None, max_drift_m=None)
