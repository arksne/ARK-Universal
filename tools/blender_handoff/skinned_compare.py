"""Portable comparison of two measured surfaces. No Blender dependency."""
from collections import Counter, defaultdict
from itertools import product
import math
import re

from measure import validate_frames


SPACE = 1e-4  # Blender world units, absolute
ATTRIBUTE = 1e-5  # UV and weight components


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _vector(value, size):
    _require(isinstance(value, list) and len(value) == size and all(map(_number, value)),
             "expected a finite coordinate vector")
    return tuple(value)


def verify_source(source, digest):
    _require(source["schema"] == "ark.skinned-glb.v1", "unexpected source schema")
    for field in ("glb_sha256", "blend_sha256"):
        _require(re.fullmatch(r"[0-9a-f]{64}", source[field]), "malformed source digest")
    _require(source["glb_sha256"] == digest, "GLB digest differs from export")
    validate_frames(source["frames"])
    fps = source["measurements"]["fps"]
    _require(_number(fps) and 1 <= fps <= 32767 and int(fps) == fps, "unsupported frame rate")


def _surface(data, samples):
    """Collapse pure vertex splits, never collapse different UVs or skin bindings."""
    corners, ids, lookup = [], [], {}
    for v in data["vertices"]:
        key = _vector(v["rest"], 3) + _vector(v["uv"], 2)
        w = v["weights"]
        _require(isinstance(w, dict) and w and w.keys() <= data["bones"].keys()
                 and all(_number(x) and 0 < x <= 1 for x in w.values())
                 and abs(math.fsum(w.values()) - 1) <= ATTRIBUTE,
                 "expected normalized weights on known joints")
        _require(len(v["positions"]) == samples, "incorrect sample count")
        for p in v["positions"]:
            _vector(p, 3)
        if key not in lookup:
            lookup[key] = len(corners)
            corners.append(v)
        i = lookup[key]
        _require(v == corners[i], "ambiguous coincident UV corners")
        ids.append(i)
    faces = data["faces"]
    _require(type(data["triangles"]) is int and data["triangles"] == len(faces) > 0,
             "incorrect triangle count")
    used = set()
    for mat, *face in faces:
        _require(len(face) == 3 and all(type(i) is int and 0 <= i < len(ids) for i in face)
                 and len({ids[i] for i in face}) == 3, "invalid triangle")
        used.update(face)
    _require(len(used) == len(ids), "unreferenced vertex")
    _require(data["materials"] == sorted({f[0] for f in faces}), "incorrect materials")
    return corners, ids


def _triangles(data, ids):
    # Compare oriented triangles and their assigned material, independent of order.
    def key(material, a, b, c):
        x, y, z = ids[a], ids[b], ids[c]
        return material, min((x, y, z), (y, z, x), (z, x, y))
    return Counter(key(*f) for f in data["faces"])


def _match(source, imported):
    """Index spatial neighbours, then disambiguate UV seams without rounding cells."""
    def cell(v):
        return tuple(math.floor(x / SPACE) for x in v["rest"])

    index = defaultdict(list)
    for i, v in enumerate(source):
        index[cell(v)].append(i)
    result = []
    for v in imported:
        cells = product(*(range(x - 1, x + 2) for x in cell(v)))
        hits = [i for c in cells for i in index.get(c, ())
                if math.dist(source[i]["rest"], v["rest"]) <= SPACE
                and math.dist(source[i]["uv"], v["uv"]) <= ATTRIBUTE]
        _require(len(hits) == 1, "missing or ambiguous rest/UV correspondence")
        result.append(hits[0])
    _require(len(result) == len(set(result)) == len(source), "different surface corner counts")
    return result


def _motion(vertices):
    # A changed span witnesses non-rigid motion; translation or rotation alone cannot.
    positions = [v["positions"] for v in vertices]
    anchors = {pick(range(len(positions)), key=lambda i: positions[i][0][axis])
               for axis in range(3) for pick in (min, max)}
    change = 0.0
    for i in anchors:
        a = positions[i]
        for b in positions:
            rest = math.dist(a[0], b[0])
            change = max(change, max(abs(math.dist(x, y) - rest) for x, y in zip(a, b)))
    _require(change > SPACE, "no measurable non-rigid deformation at sampled frames")
    return change


def _bounds(vertices, samples):
    for frame in range(samples):
        points = [v["positions"][frame] for v in vertices]
        yield [f(axis) for axis in zip(*points) for f in (min, max)]


def compare(source, imported, samples):
    """Require correspondence and compare all per-corner samples. Return measured errors."""
    _require(source["bones"] == imported["bones"] and len(source["bones"]) >= 2,
             "joint hierarchy differs or needs at least two joints")
    _require(abs(source["fps"] - imported["fps"]) <= ATTRIBUTE, "different sample rate")
    left, l_ids = _surface(source, samples)
    right, r_ids = _surface(imported, samples)
    mapping = _match(left, right)
    _require(_triangles(source, l_ids) == _triangles(imported, [mapping[i] for i in r_ids]),
             "triangles, winding or material assignments differ")
    weight_error = position_error = 0.
    for i, actual in zip(mapping, right):
        expected = left[i]
        w, v = expected["weights"], actual["weights"]
        _require(w.keys() == v.keys(), "joint influences changed")
        weight_error = max(weight_error, max(abs(w[k] - v[k]) for k in w))
        position_error = max(position_error, max(map(math.dist, expected["positions"],
                                                     actual["positions"])))
    _require(weight_error <= ATTRIBUTE, "skin weights changed")
    _require(position_error <= SPACE, "sampled world-space positions changed")
    bounds = list(_bounds(right, samples))
    bound_error = max(abs(x - y) for a, b in zip(_bounds(left, samples), bounds)
                      for x, y in zip(a, b))
    _require(bound_error <= SPACE, "sampled bounds changed")
    return {"bones": imported["bones"], "materials": imported["materials"],
            "triangles": imported["triangles"], "corners": len(right),
            "max_weight_error": weight_error, "max_position_error": position_error,
            "max_bound_error": bound_error, "bounds_xyz_min_max": bounds,
            "source_deformation": _motion(left), "deformation": _motion(right)}
