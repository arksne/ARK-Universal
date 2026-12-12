"""Sampled triangle proofs; no Blender or third-party packages required."""
from itertools import permutations
import json
import math
import unittest
from unittest.mock import patch

if __package__:
    from . import surface
else:
    import surface


FLAT = ((-2, -2, 0), (2, -2, 0), (0, 2, 0))
UPRIGHT = ((0, -2, -2), (0, -2, 2), (0, 2, 0))
DISTANT = ((4, 0, 1), (5, 1, 0), (6, 0, 1))
LINE = ((0, 0, 0), (1, 1, 1), (2, 2, 2))


def box(r):
    vertices = [(x, y, z) for x in (-r, r) for y in (-r, r) for z in (-r, r)]
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    return [(vertices[a], vertices[b], vertices[c]) for i, j, k, l in faces
            for a, b, c in ((i, j, k), (i, k, l))]


class TestSample(unittest.TestCase):
    def check(self, left, right, status, reason):
        result = surface.audit_sample(left, right)
        self.assertEqual(result["status"], status)
        self.assertEqual(result["reason"], reason)
        self.assertEqual(result["triangle_counts"], [len(left), len(right)])
        self.assertEqual(result["separating_axis"] is not None, status == "PASS")
        self.assertEqual(result["witness_m"] is not None, status == "FAIL")
        self.assertEqual(result["triangle_indices"] is not None, status == "FAIL")
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        return result

    def test_crossing_witness_and_original_indices(self):
        # The second triangle slices z=0 between y=0 and y=2/3.
        patch_b = ((0, 0, -2), (0, 2, -2), (0, 0, 1))
        result = self.check([DISTANT, FLAT], [FLAT, patch_b], "FAIL", "transverse_intersection")
        self.assertEqual(result["triangle_indices"], [1, 1])
        self.assertEqual(result["witness_m"], [0, 1/3, 0])
        self.assertEqual([result["tested_pairs"], result["aabb_candidates"]], [4, 2])

    def test_order_winding_and_vertex_on_plane(self):
        for a in permutations(FLAT):
            for b in permutations(UPRIGHT):
                for x, y in ((a, b), (b, a)):
                    result = self.check([x], [y], "FAIL", "transverse_intersection")
                    self.assertEqual(result["witness_m"], [0, 0, 0])

    def test_separation_axis_oriented_from_left_to_right(self):
        for a, b, sign in ((FLAT, DISTANT, 1), (DISTANT, FLAT, -1)):
            result = self.check([a], [b], "PASS", "separating_axis")
            self.assertEqual(result["separating_axis"], [sign, 0, 0])
            self.assertEqual(result["tested_pairs"], 0)

    def test_diagonal_gap_even_when_floating_projection_loses_it(self):
        tiny = math.ulp(0.)
        self.assertEqual(10000 + tiny, 10000)
        a = ((10000, 0, 0), (9999, 1, 0), (9998, 1.5, 0))
        b = ((10000, tiny, 0), (9999, 1.5, 0), (10000, 2, 0))
        result = self.check([a], [b], "PASS", "separating_axis")
        self.assertEqual(result["separating_axis"], [1, 1, 0])
        self.check([a], [(a[0], *b[1:])], "UNKNOWN", "unresolved_overlap")

    def test_no_crossings_does_not_rule_out_containment(self):
        for a, b in ((1, .25), (.25, 1)):
            result = self.check(box(a), box(b), "UNKNOWN", "unresolved_overlap")
            self.assertEqual([result["tested_pairs"], result["aabb_candidates"]], [144, 0])

    def test_contact_and_coplanar_overlap_are_not_separation_or_piercing(self):
        for triangle in (FLAT, ((-1, -1, 0), (1, -1, 0), (0, 1, 0)),
                         (FLAT[0], FLAT[1], (0, 0, 1)),
                         ((0, 2, -1), (0, 2, 1), (0, 4, 0))):
            self.check([FLAT], [triangle], "UNKNOWN", "unresolved_overlap")

    def test_degeneracy_cannot_pass_or_hide_a_crossing_elsewhere(self):
        self.check([LINE], [DISTANT], "UNKNOWN", "degenerate_triangle")
        self.check([FLAT], [(UPRIGHT[0],) * 3], "UNKNOWN", "degenerate_triangle")
        result = self.check([LINE, FLAT], [UPRIGHT], "FAIL", "transverse_intersection")
        self.assertEqual(result["triangle_indices"], [1, 0])

    def test_work_limits_preserve_unknown_and_accept_exact_boundary(self):
        for name, reason in (("MAX_PAIRS", "pair_budget"), ("MAX_CANDIDATES", "candidate_budget")):
            with patch.object(surface, name, 1):
                self.check([FLAT], [FLAT, UPRIGHT], "UNKNOWN", reason)
                self.check([FLAT], [UPRIGHT, FLAT], "FAIL", "transverse_intersection")
                self.check([FLAT], [FLAT], "UNKNOWN", "unresolved_overlap")

    def test_reject_invalid_or_excess_input_even_after_valid_crossing(self):
        invalid = [None, [], [FLAT] * (surface.MAX_TRIANGLES + 1), [[]], [FLAT[:2]],
                   [(FLAT[0], FLAT[1], [0, 1])], [FLAT, (None, *FLAT[1:])]]
        for x in (True, False, "1", math.nan, math.inf, -math.inf, 10001, -10001, 10**500):
            invalid.append([FLAT, ((x, 0, 0), *FLAT[1:])])
        for region in invalid:
            with self.assertRaises(ValueError):
                surface.audit_sample(region, [UPRIGHT])
            with self.assertRaises(ValueError):
                surface.audit_sample([UPRIGHT], region)


if __name__ == "__main__":
    unittest.main()
