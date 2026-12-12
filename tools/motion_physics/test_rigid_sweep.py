"""Analytic controls for the ideal rigid sweep; no Blender dependency."""
from fractions import Fraction
import json
import math
import unittest
from unittest.mock import patch

if __package__:
    from . import rigid_sweep, surface
else:
    import rigid_sweep
    import surface


def gap(x, y=0, z=0):
    return [(0, 0, 0)], [(x, y, z)], None


def check(sample, **kwargs):
    return rigid_sweep.assess([0, 1], [0, 0], [[0, 0], [0, 0]], sample, **kwargs)


class TestSweep(unittest.TestCase):
    def test_orientation_must_not_flip_between_endpoints(self):
        result = check(lambda t: gap(1 - 2*t), max_depth=0)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["unresolved_interval"], [0, 1])
        self.assertIsNone(result["min_margin_m"])
        self.assertEqual(result["leaves"], [])
        # These two trajectories pass with the same directed axis throughout.
        for sign in (-1, 1):
            result = check(lambda t: gap(sign*(1 + 2*t)))
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["leaves"][0][2], [sign, 0, 0])
            self.assertLessEqual(result["min_margin_m"], 1 - 2*2e-5)
            self.assertGreater(result["min_margin_m"], .99995)

    def test_projection_uses_all_points_not_only_centres(self):
        def contained(_):
            return [(-3, -3, -3), (3, 3, 3)], [(1, 1, 1)], None
        result = check(contained, max_depth=3)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIsNone(result["witness"])
        self.assertEqual(result["probes"], 9)

    def test_diagonal_norm_and_strict_clearance(self):
        # Endpoint XYZ boxes overlap. The only gap is 1 / sqrt(2).
        def diagonal(_):
            return [(1, 0, 0), (0, 1, 0)], [(0, 2, 0), (2, 0, 0)], None
        result = check(diagonal, clearance_m=.7)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["leaves"][0][2], [1, 1, 0])
        self.assertLessEqual(result["min_margin_m"], 1/math.sqrt(2) - .7 - 4e-5)
        self.assertEqual(check(diagonal, clearance_m=.71, max_depth=0)["status"], "UNKNOWN")
        # Exactly clearance + two reserves is NOT a separation.
        params = dict(clearance_m=.25, reserve_m=.125, max_depth=0)
        self.assertEqual(check(lambda _: gap(.5), **params)["status"], "UNKNOWN")
        x = math.nextafter(.5, 1.)
        result = check(lambda _: gap(x), **params)
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(0 < Fraction(result["min_margin_m"]) <= Fraction(x) - Fraction(1, 2))

    def test_gap_cannot_use_a_rounded_up_diagonal_projection(self):
        # These two segments intersect at (-e, e, e). A rounded projection
        # onto (1, 1, 1) would *invent* a gap larger than both reserves.
        e = 2**-43
        a = [(8192, e, -8192), (-8192, e, 8192)]
        b = [(8192, -8192, e), (-8192, 8192, e)]
        self.assertEqual([x + y + z for x, y, z in a + b], [0., 0., e, e])
        result = check(lambda _: (a, b, None), reserve_m=e/10, max_depth=0)
        self.assertEqual(result["status"], "UNKNOWN")

    def test_both_chord_errors_count_and_angles_do_not_wrap(self):
        # Equal and opposite half-turns bring both points to the origin
        # despite a positive x gap at both cuts.
        hit = {"triangle_indices": [3, 7]}
        def pair(t):
            a = math.pi*t
            return ([(-1 + math.sin(a), math.cos(a), 0)],
                    [(1 - math.sin(a), math.cos(a), 0)], hit if t == .5 else None)
        result = rigid_sweep.assess([0, 1], [1, 1], [(0, 0), (math.pi, -math.pi)], pair)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["witness"], {"frame": .5, "evidence": hit})
        result = rigid_sweep.assess([0, 1], [1, 0], [(-math.pi, 0), (math.pi, 0)],
                                    lambda t: gap(1 - math.cos(2*math.pi*(t-.5))), max_depth=0)
        self.assertEqual(result["status"], "UNKNOWN")

    def test_mixed_piecewise_angular_and_linear_coverage(self):
        # Translation cancels from the chord error, but not from the gap.
        cuts = [10, 11, 12]
        def arc(t):
            u = 1 - abs(t-11)
            return gap(1.01 + math.cos(math.pi*u) + .01*u, math.sin(math.pi*u))
        result = rigid_sweep.assess(cuts, [0, 1], [(0, 0), (0, math.pi), (0, 0)], arc)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["reason"], "rigid_chord_bound")
        self.assertEqual(result["probes"], result["intervals"] + 1)
        self.assertGreater(result["intervals"], 2)
        self.assertEqual(len(result["leaves"]), result["intervals"])
        self.assertEqual(result["min_margin_m"], min(leaf[3] for leaf in result["leaves"]))
        self.assertEqual(result["leaves"][0][0], 10)
        self.assertEqual(result["leaves"][-1][1], 12)
        for i, (start, end, axis, margin) in enumerate(result["leaves"]):
            if i:
                self.assertEqual(result["leaves"][i-1][1], start)
            self.assertFalse(start < 11 < end)
            self.assertGreater(margin, 0)
            for step in range(33):
                t = start + (end-start)*step/32
                self.assertGreater(math.dist(*[a[0] for a in arc(t)[:2]]), margin)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_budget_and_precision_limits_never_grant_a_pass(self):
        result = check(lambda _: gap(0), max_probes=13)
        self.assertEqual((result["status"], result["probes"]), ("UNKNOWN", 13))
        self.assertEqual(result["reason"], "probe_limit")
        result = rigid_sweep.assess([1., math.nextafter(1., 2.)], (0, 0), [(0, 0)]*2,
                                    lambda _: gap(0))
        self.assertEqual((result["status"], result["probes"]), ("UNKNOWN", 2))
        self.assertEqual(result["reason"], "time_resolution")
        with patch.object(rigid_sweep, "_MAX_VERTICES", 4):
            self.assertEqual(check(lambda _: gap(1))["status"], "PASS")
            result = check(lambda _: gap(0))
            self.assertEqual((result["status"], result["reason"]), ("UNKNOWN", "vertex_limit"))

    def test_real_hit_wins_over_another_unresolved_interval(self):
        # A thin horizontal triangle is pierced by a translating upright
        # triangle. Every 1/64 frame appears strictly separated.
        def sample(t):
            x = t - 1733/4096
            a = [(-5e-5, -1, 0), (5e-5, -1, 0), (0, 1, 0)]
            b = [(x, -.5, -1), (x, -.5, 1), (x, .5, 0)]
            row = surface.audit_sample([a], [b])
            self.assertNotEqual(row["status"], "UNKNOWN")
            return a, b, row if row["status"] == "FAIL" else None
        self.assertTrue(all(sample(i/64)[2] is None for i in range(65)))
        result = check(sample)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["witness"]["frame"], 1733/4096)
        self.assertEqual(result["witness"]["evidence"]["witness_m"], [0, 0, 0])
        self.assertEqual(result["reason"], "transverse_intersection")
        self.assertLess(result["probes"], 65)
        self.assertEqual(result["leaves"], [])
        # Unresolved left interval must not hide a hit on the right under
        # either depth-first or breadth-first implementations.
        hit = result["witness"]["evidence"]

        def continued(t):
            return [(0, 0, 0)], [(0, 0, 0)], hit if t == 1.5 else None
        result = rigid_sweep.assess([0, 1, 2], (0, 0), [(0, 0)]*3, continued, max_depth=1)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["witness"]["frame"], 1.5)

    def test_invalid_contracts_and_unsupported_samples_are_unknown(self):
        for args in (
            {"max_depth": True}, {"max_depth": -1}, {"max_depth": 13}, {"max_probes": 1026},
            {"reserve_m": 0}, {"reserve_m": math.inf}, {"clearance_m": -1}, {"clearance_m": True}
        ):
            with self.subTest(args=args):
                self.assertEqual(check(lambda _: gap(1), **args)["status"], "UNKNOWN")
        for cuts, radii, angles in (
            ([0], [0, 0], [(0, 0)]), ([1, 1], [0, 0], [(0, 0)]*2),
            ([1, 0], [0, 0], [(0, 0)]*2), ([0, 1], [0, 0], [(0, 0)]),
            ([0, 1], [-1, 0], [(0, 0)]*2), ([0, 1], [0, math.nan], [(0, 0)]*2),
            ([0, 1], [0, 0], [(0, True)]*2), ([False, 1], [0, 0], [(0, 0)]*2)
        ):
            result = rigid_sweep.assess(cuts, radii, angles, lambda _: gap(1))
            self.assertEqual((result["status"], result["probes"]), ("UNKNOWN", 0))
        for bad in (math.nan, True, "5", 10**800, 10001, math.inf):
            self.assertEqual(check(lambda _: gap(bad))["status"], "UNKNOWN")
        def unavailable(_):
            raise ValueError("native region unsupported")
        for sample in (unavailable, lambda _: ([], [], None), lambda _: None,
                       lambda t: ([(0, 0, 0)]*(1+int(t)), [(1, 0, 0)], None)):
            self.assertEqual(check(sample)["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
