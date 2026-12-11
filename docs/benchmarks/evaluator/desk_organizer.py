"""Score trusted evaluator measurements, not Blender assets or participant code."""
import json
import math
import sys


def _probes():
    """Yield (id, world x mm, world y mm, expected first-hit z mm or None)."""
    yield "slot.center", -40, -24, None
    for side, dx in (("left", -23), ("right", 23)):
        for end, dy in (("front", -3), ("rear", 3)):
            yield f"slot.corner.{side}.{end}", -40 + dx, -24 + dy, None
    for side, dx, dy in (("left", -27, 0), ("right", 27, 0),
                         ("front", 0, -7), ("rear", 0, 7)):
        yield f"slot.base.{side}", -40 + dx, -24 + dy, 10

    yield "cup.center", 42, 8, 10
    for radius, z in ((12, 10), (16, 58), (20, 10)):
        for i in range(8):
            angle = math.tau * i / 8
            yield (f"cup.r{radius}.{i}", 42 + radius * math.cos(angle),
                   8 + radius * math.sin(angle), z)

    yield "tab.center", -40, 38, 28
    for name, dx, dy, z in (("top.left", -10, 0, 28), ("top.right", 10, 0, 28),
                            ("base.left", -14, 0, 10), ("base.right", 14, 0, 10),
                            ("base.front", 0, -4, 10), ("base.rear", 0, 4, 10)):
        yield f"tab.{name}", -40 + dx, 38 + dy, z


def probe_points():
    """Coordinates for downward rays from z=80 mm, for evaluator use only."""
    return [(name, x, y) for name, x, y, _ in _probes()]


def _number(value):
    # JSON integers are exact and finite (do not coerce to float or accept bool).
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _fields(obj, names):
    if not isinstance(obj, dict) or obj.keys() != set(names):
        raise ValueError(f"expected fields: {', '.join(names)}")


def score(measurements):
    """Return sampled pass/fail with failing IDs; raise ValueError for invalid data."""
    _fields(measurements, ("schema", "units", "bounds", "hits"))
    if measurements["schema"] != "desk-organizer-v1/measurements-1" or measurements["units"] != "mm":
        raise ValueError("expected desk-organizer-v1/measurements-1 in mm")
    bounds = measurements["bounds"]
    if (not isinstance(bounds, list) or len(bounds) != 2
            or any(not isinstance(row, list) or len(row) != 3
                   or not all(_number(n) for n in row) for row in bounds)):
        raise ValueError("bounds must contain finite min/max XYZ triples")
    if any(lo > hi for lo, hi in zip(*bounds)):
        raise ValueError("reversed bounds")

    expected = {name: z for name, _, _, z in _probes()}
    measured = {}
    if not isinstance(measurements["hits"], list):
        raise ValueError("hits must be a list")
    for hit in measurements["hits"]:
        _fields(hit, ("id", "z"))
        name, z = hit["id"], hit["z"]
        if not isinstance(name, str) or name not in expected or name in measured:
            raise ValueError(f"unknown or repeated probe: {name!r}")
        if z is not None and not _number(z):
            raise ValueError(f"{name}: expected finite z or null")
        measured[name] = z
    if expected.keys() != measured.keys():
        raise ValueError("missing probes: " + ", ".join(sorted(expected.keys() - measured.keys())))

    mismatches = []
    for side, row, target in zip(("min", "max"), bounds, ((-80, -45, 0), (80, 45, 58))):
        for axis, actual, ideal in zip("xyz", row, target):
            if not ideal - 1 <= actual <= ideal + 1:
                mismatches.append(f"bounds.{side}.{axis}")
    for name, ideal in expected.items():
        actual = measured[name]
        if ideal is None or actual is None:
            matches = ideal is actual
        else:
            matches = ideal - 1 <= actual <= ideal + 1
        if not matches:
            mismatches.append(name)
    return {"status": "sampled_fail" if mismatches else "sampled_pass", "mismatches": mismatches}


def _unique_object(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError(f"repeated field: {name}")
        obj[name] = value
    return obj


def check_stream(source, output):
    try:
        report = score(json.load(source, object_pairs_hook=_unique_object))
    except ValueError as error:
        report = {"status": "invalid_input", "error": str(error)}
    print(json.dumps(report), file=output)
    return {"sampled_pass": 0, "sampled_fail": 1, "invalid_input": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(check_stream(sys.stdin, sys.stdout))
