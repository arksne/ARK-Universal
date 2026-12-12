"""Analytic controls for the world-space, fixed-contact support audit."""

import copy
import json
import math
import unittest

if __package__:
    from .support import audit_support
else:
    from support import audit_support


def sole(x=0., y=0., z=0., w=.1, h=.2):
    return [[x + dx, y + dy, z] for dx in (-w, w) for dy in (-h, h)]


def frame(i, x=0., y=0., load=0., feet=None):
    return {
        "frame": i,
        "bones": {
            "body": {"head": [x, y, .5], "tail": [x, y, 1.5]},
            "load": {"head": [load, 0., 1.], "tail": [load, 0., 3.]},
        },
        "contacts": {"sole": sole()} if feet is None else feet,
    }


def interval(start=1, end=1, name="sole"):
    return {"id": name, "start": start, "end": end}


BODY = [{"bone": "body", "kg": 60}]
PROFILE = BODY + [{"bone": "load", "kg": 20, "fraction": .25}]


class TestSupport(unittest.TestCase):
    def test_moving_load_and_correction(self):
        frames = [frame(1), frame(2, load=.8)]
        source = copy.deepcopy(frames)
        options = {"min_margin_m": .02}
        report = audit_support(frames, PROFILE, [interval(1, 2)], options)
        self.assertEqual(source, frames)
        self.assertEqual(report["total_kg"], 80)
        self.assertFalse(report["ok"])
        self.assertAlmostEqual(report["min_margin_m"], -.1)
        a, b = report["frames"]
        self.assertTrue(a["ok"])
        self.assertEqual(a["com_m"], [0., 0., 1.125])
        self.assertAlmostEqual(a["margin_m"], .1)
        self.assertEqual(b["issues"], ["outside_margin"])
        self.assertAlmostEqual(b["com_m"][0], .2)
        self.assertAlmostEqual(b["target_com_xy_m"][0], .08)
        self.assertAlmostEqual(b["delta_com_xy_m"][0], -.12)
        self.assertAlmostEqual(b["delta_com_xy_m"][1], 0.)
        # Only the 60 kg body shifts; a root translation would move both feet too.
        fixed = frame(2, x=-.16, load=.8)
        verified = audit_support([fixed], PROFILE, [interval(2, 2)], options)
        self.assertTrue(verified["ok"])
        self.assertAlmostEqual(verified["min_margin_m"], .02)
        json.dumps(report, allow_nan=False)

    def test_unprofiled_bones_are_explicit_not_inferred(self):
        r = audit_support([frame(1, load=40.)], BODY, [interval()], {})
        self.assertTrue(r["ok"])
        self.assertEqual(r["total_kg"], 60)
        self.assertEqual(r["ignored_bones"], ["load"])
        self.assertEqual(r["frames"][0]["com_m"], [0., 0., 1.])

    def test_corner_distance_is_not_just_worst_edge(self):
        r = audit_support([frame(1, .4, .6)], BODY, [interval()], {})
        row = r["frames"][0]
        self.assertAlmostEqual(row["margin_m"], -.5)
        self.assertAlmostEqual(row["delta_com_xy_m"][0], -.3)
        self.assertAlmostEqual(row["delta_com_xy_m"][1], -.4)

    def test_boundary_and_small_support_with_unreachable_margin(self):
        f = frame(1, x=.1)
        self.assertTrue(audit_support([f], BODY, [interval()], {})["ok"])
        for m, feasible in ((.1, True), (.11, False)):
            r = audit_support([f], BODY, [interval()], {"min_margin_m": m})
            row = r["frames"][0]
            self.assertFalse(row["ok"])
            if feasible:
                self.assertAlmostEqual(row["target_com_xy_m"][0], 0.)
            else:
                self.assertIn("infeasible_margin", row["issues"])
                self.assertIsNone(row["target_com_xy_m"])
                self.assertIsNone(row["delta_com_xy_m"])

    def test_drift_does_not_carry_support_along_or_reset_each_frame(self):
        fs = [frame(i, x=.095 + d, feet={"sole": sole(d)})
              for i, d in enumerate([0., .01, .02, .03], 1)]
        r = audit_support(fs, BODY, [interval(1, 4)], {"max_drift_m": .015})
        self.assertAlmostEqual(r["max_drift_m"], .03)
        self.assertAlmostEqual(r["min_margin_m"], -.025)
        last = r["frames"][-1]
        self.assertCountEqual(last["issues"], ["contact_drift", "outside_margin"])
        self.assertEqual(last["drift"][0]["id"], "sole")
        self.assertAlmostEqual(last["drift"][0]["delta_m"][0], -.03)
        self.assertNotIn("contact_drift", r["frames"][1]["issues"])

    def test_vertical_drift_and_sole_pivot_do_not_hide_behind_stationary_origin(self):
        for axis in (0, 1, 2):
            fs = [frame(1), frame(2)]
            fs[1]["contacts"]["sole"][3][axis] += .01
            fs[1]["contacts"]["sole"][0][axis] -= .01
            report = audit_support(fs, BODY, [interval(1, 2)], {})
            self.assertFalse(report["ok"])
            self.assertAlmostEqual(report["max_drift_m"], .01)
            self.assertEqual(report["frames"][1]["issues"], ["contact_drift"])

    def test_one_to_two_feet_and_replant(self):
        a, b, c = sole(-.3), sole(.3), sole(.5)
        fs = [frame(5, -.3, feet={"A": a}), frame(6, feet={"A": a, "B": b}),
              frame(7, .3, feet={"B": b}), frame(8, .4, feet={"A": c, "B": b})]
        windows = [interval(8, 8, "A"), interval(6, 8, "B"), interval(5, 6, "A")]
        result = audit_support(fs, BODY, windows, {})
        self.assertTrue(result["ok"])
        self.assertEqual(result["max_drift_m"], 0.)
        self.assertEqual([f["active_contacts"] for f in result["frames"]],
                         [["A"], ["A", "B"], ["B"], ["A", "B"]])
        self.assertAlmostEqual(result["frames"][1]["margin_m"], .2)

    def test_missing_or_collinear_support_never_passes_as_balanced(self):
        fs = [frame(1, feet={}), frame(2, feet={"sole": [[x, 0., 0.] for x in range(4)]})]
        r = audit_support(fs, BODY, [interval(2, 2)], {})
        self.assertFalse(r["ok"])
        self.assertIsNone(r["min_margin_m"])
        self.assertEqual(r["frames"][0]["issues"], ["no_support"])
        self.assertEqual(r["frames"][1]["issues"], ["degenerate_support"])
        for row in r["frames"]:
            self.assertIsNone(row["target_com_xy_m"])
        json.dumps(r, allow_nan=False)

    def test_rotated_collinear_contacts_do_not_gain_spurious_area(self):
        for angle in (.01, .3, .7, .8):
            for dx, dy in ((0., 0.), (1300., -1100.)):
                c, s = math.cos(angle), math.sin(angle)
                markers = [[dx + i * .05 * c, dy + i * .05 * s, 0.]
                           for i in (-3, -2, -1, 1, 2, 3)]
                f = frame(1, dx, dy, feet={"sole": markers})
                result = audit_support([f], BODY, [interval()], {})
                self.assertFalse(result["ok"])
                self.assertEqual(result["frames"][0]["issues"], ["degenerate_support"])
                # Same line gains measurable width with opposing off-axis points.
                markers.extend([[dx - k * s, dy + k * c, 0.] for k in (.001, -.001)])
                self.assertTrue(audit_support([f], BODY, [interval()], {})["ok"])

    def test_plant_survives_another_foot_landing(self):
        fs = [frame(1, feet={"A": sole()}),
              frame(2, feet={"A": sole(.03), "B": sole(.25)})]
        windows = [interval(1, 2, "A"), interval(2, 2, "B")]
        result = audit_support(fs, BODY, windows, {})
        self.assertFalse(result["ok"])
        self.assertEqual(result["frames"][1]["issues"], ["contact_drift"])
        self.assertAlmostEqual(result["max_drift_m"], .03)

    def test_static_load_share_bounds_and_transfer(self):
        # Each rectangular sole has extent 5 cm about x = +/-20 cm.
        # Left share f permits x between .15 - .40*f and .25 - .40*f.
        feet = {"L": sole(-.2, w=.05), "R": sole(.2, w=.05)}
        fs = [frame(i, x=x, feet=feet) for i, x in enumerate((0., .12, -.2), 1)]
        r = audit_support(fs, BODY, [interval(1, 3, k) for k in feet], {})
        for row, (lo, hi) in zip(r["frames"], ((.375, .625), (.075, .325), (.875, 1.))):
            bounds = row["vertical_share_bounds"]
            self.assertAlmostEqual(bounds["L"][0], lo)
            self.assertAlmostEqual(bounds["L"][1], hi)
            self.assertAlmostEqual(bounds["R"][0], 1. - hi)
            self.assertAlmostEqual(bounds["R"][1], 1. - lo)

    def test_share_bounds_use_both_axes_and_do_not_force_an_equal_split(self):
        feet = {"L": sole(-.2, -.2, w=.1, h=.1), "R": sole(.2, .2, w=.1, h=.1)}
        windows = [interval(1, 1, k) for k in feet]
        # X permits L=[.25,.75], Y permits L=[0,.375]; both must hold.
        r = audit_support([frame(1, y=.15, feet=feet)], BODY, windows, {})
        bounds = r["frames"][0]["vertical_share_bounds"]["L"]
        self.assertAlmostEqual(bounds[0], .25)
        self.assertAlmostEqual(bounds[1], .375)
        overlapping = {"L": sole(), "R": sole()}
        r = audit_support([frame(1, feet=overlapping)], BODY, windows, {})
        self.assertEqual(r["frames"][0]["vertical_share_bounds"]["L"], [0., 1.])

    def test_no_vertical_shares_for_unassessed_or_unreliable_feet(self):
        feet = {"L": sole(-.2), "R": sole(.2)}
        windows = [interval(1, 2, k) for k in feet]
        for f in [frame(2, .5, feet=feet), frame(2, feet={**feet, "L": sole(-.22)}),
                  frame(2, feet={**feet, "L": sole(-.2, z=.001)})]:
            r = audit_support([frame(1, feet=feet), f], BODY, windows, {})
            self.assertIsNone(r["frames"][1]["vertical_share_bounds"])
        for markers in ({"L": sole(-.2), "R": sole(.2, z=.03)},
                        {"L": sole(), "R": [[.2, 0., 0.]]}, {"L": sole()}):
            r = audit_support([frame(1, feet=markers)], BODY,
                              [interval(1, 1, k) for k in markers], {})
            self.assertIsNone(r["frames"][0]["vertical_share_bounds"])

    def test_invalid_profiles_options_and_intervals_are_rejected(self):
        fs = [frame(1), frame(2)]
        windows = [interval(1, 2)]
        for bad in [[], BODY + BODY, [{"bone": "?", "kg": 1}], [{"bone": "body"}],
                    [{"bone": "", "kg": 1}], [{"bone": "body", "kg": 1, "fraction": 2}],
                    [{"bone": "body", "kg": 1, "fraction": -.01}]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit_support(fs, bad, windows, {})
        for value in (False, "1", math.nan, math.inf, -1, None):
            for key in ("kg", "fraction"):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    audit_support(fs, [dict(BODY[0], **{key: value})], windows, {})
            for key in ("min_margin_m", "max_drift_m"):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    audit_support(fs, BODY, windows, {key: value})
        for bad in ([interval(2, 1)], [interval(0, 1)], [interval(1, 3)], [interval(True, 2)],
                    [interval(1, 2), interval(2, 2)], [interval(1, 1), interval(2, 2)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit_support(fs, BODY, bad, {})

    def test_missing_frames_invalid_coordinates_and_changing_marker_count(self):
        for bad in [[], [frame(1), frame(3)], [frame(1), frame(1)],
                    [frame(True), frame(2)], [frame(1), frame(2, x=math.nan)],
                    [frame(1), frame(2, x=False)], [frame(1), frame(2, feet={})],
                    [frame(1), frame(2, feet={"sole": sole()[:2]})],
                    [frame(1), frame(2, feet={"sole": sole(z=math.inf)})]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                audit_support(bad, BODY, [interval(1, 2)], {})


if __name__ == "__main__":
    unittest.main()
