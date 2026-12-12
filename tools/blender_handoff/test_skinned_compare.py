"""Portable controls for skinned GLB verification; no Blender or model calls."""
import copy
import math
import unittest

from measure import validate_frames
from skinned_compare import compare, verify_source


def control():
    vertices = []
    for i, (x, y) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        point = [x, y, 0]
        weights = {"Root": 0.25, "Tip": 0.75} if y else {"Root": 1}
        vertices.append({"rest": point, "uv": [x, y], "weights": weights,
                         "positions": [point[:], [x, y, y * 0.5], [x, y, 0]]})
    return {"fps": 24, "bones": {"Root": None, "Tip": "Root"},
            "triangles": 2, "materials": ["Fabric"], "vertices": vertices,
            "faces": [["Fabric", 0, 1, 2], ["Fabric", 2, 3, 0]]}


class SkinnedCompareTests(unittest.TestCase):
    def test_transport_reordering_and_split_corners(self):
        expected = control()
        actual = copy.deepcopy(expected)
        actual["vertices"].reverse()
        # Split an otherwise identical corner and cyclically rotate each triangle.
        actual["vertices"].append(copy.deepcopy(actual["vertices"][3]))
        actual["faces"] = [["Fabric", 0, 4, 1], ["Fabric", 2, 1, 3]]
        actual["vertices"][1]["positions"][1][1] += 1e-6
        report = compare(expected, actual, 3)
        self.assertEqual(report["triangles"], 2)
        self.assertEqual(report["corners"], 4)
        self.assertGreater(report["max_position_error"], 0)
        self.assertGreater(report["deformation"], 0.1)

    def test_changed_topology_uv_material_or_bone(self):
        for field, value in (("bones", {"Root": None, "Tip": None}),
                             ("materials", ["Paint"]), ("fps", 30),
                             ("triangles", 3), ("faces", [["Fabric", 0, 2, 1], ["Fabric", 2, 3, 0]])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare(control(), dict(control(), **{field: value}), 3)
        for field, value in (("uv", [0.5, 0]), ("rest", [0, 0.01, 0]),
                             ("weights", {}), ("weights", {"Root": 0.9}),
                             ("weights", {"Root": 0.75, "Tip": 0.25}),
                             ("weights", {"Other": 1}), ("weights", {"Root": True}),
                             ("weights", {"Root": math.nan})):
            actual = control()
            actual["vertices"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                compare(control(), actual, 3)

    def test_static_translated_or_wrong_samples(self):
        for offset in (0, 1):
            actual = control()
            for vertex in actual["vertices"]:
                vertex["positions"][1][2] = offset
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                compare(actual, actual, 3)  # Matching rigid-only motion isn't skin deformation.
        for z in (math.inf, math.nan, True, 0.75):
            actual = control()
            actual["vertices"][2]["positions"][1][2] = z
            with self.subTest(z=z), self.assertRaises(ValueError):
                compare(control(), actual, 3)
        with self.assertRaises(ValueError):
            compare(control(), control(), 4)

    def test_changed_normalized_weights_and_ambiguous_uv(self):
        actual = control()
        actual["vertices"][2]["weights"] = {"Root": 0.5, "Tip": 0.5}
        with self.assertRaisesRegex(ValueError, "skin weights"):
            compare(control(), actual, 3)
        # Two spatially coincident corners are safe if distinct UVs identify them.
        seam = control()
        corner = copy.deepcopy(seam["vertices"][0])
        corner["uv"] = [0.5, 0]
        seam["vertices"].append(corner)
        seam["faces"][1][-1] = 4
        self.assertEqual(compare(seam, seam, 3)["corners"], 5)
        corner["uv"] = [0.000001, 0]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            compare(seam, seam, 3)

    def test_digest_and_frame_contract(self):
        source = {"schema": "ark.skinned-glb.v1", "glb_sha256": "a" * 64,
                  "blend_sha256": "b" * 64, "frames": [1, 7, 13], "measurements": control()}
        verify_source(source, "a" * 64)
        for field, value in (("schema", "other"), ("glb_sha256", "b" * 64),
                             ("blend_sha256", "-"), ("frames", [1, 7, 7])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_source(dict(source, **{field: value}), "a" * 64)
        for frames in ([1, 2], [True, 2, 3], [-1, 0, 1], [1, 3, 2], [0, 1, 4096],
                       list(range(65))):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                validate_frames(frames)
        validate_frames([0, 10, 4095])
        for fps in (False, math.inf, 0, 29.97):
            source["measurements"]["fps"] = fps
            with self.subTest(fps=fps), self.assertRaises(ValueError):
                verify_source(source, "a" * 64)
