"""Portable controls for the native support timeline; no Blender required."""
from copy import deepcopy
import json
import math
import unittest

if __package__:
    from . import support, support_sweep, support_timeline
else:
    import support
    import support_sweep
    import support_timeline


def plant(name="L", start=10, end=12, x=0., half=.25):
    points = [[x+dx, y, 0.] for dx in (-half, half) for y in (-.5, .5)]
    return dict(id=name, bone=name, start=start, end=end, markers_local_m=points)


def pose(motion, t, x=0.):
    bones = {s["bone"]: dict(head=[x, 0., .5], tail=[x, 0., 1.5])
             for s in motion["mass_segments"]}
    contacts = {p["id"]: deepcopy(p["markers_local_m"]) for p in motion["contacts"]
                if p["start"] <= t <= p["end"]}
    return dict(frame=t, bones=bones, contacts=contacts)


class SupportTimelineTests(unittest.TestCase):
    def setUp(self):
        self.motion = dict(first=10, last=12, mass_segments=[dict(bone="body", kg=60)],
                           contacts=[plant()], support_options=dict(min_margin_m=.01, max_drift_m=.005))
        self.cuts = [10, 11, 12]
        self.adaptive = []
        self.times = [10, 10.5, 11, 11.5, 12]

    def summarize(self, rows):
        source = deepcopy((self.motion, rows, self.cuts, self.adaptive))
        result = support_timeline.summarize(self.motion, rows, self.cuts, self.adaptive, 24)
        self.assertEqual(source, (self.motion, rows, self.cuts, self.adaptive))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertNotEqual(result["status"], "PASS")
        return result

    def test_timing_load_target_and_exact_first_witness(self):
        self.motion["mass_segments"].append(dict(bone="load", kg=20, fraction=.25))
        self.cuts = [10, 10.25, 11, 12]
        self.adaptive = [10, 10.125, 10.1875, 10.25, 11, 12]
        times = [10, 10.125, 10.1875, 10.25, 10.625, 11, 11.5, 12]
        rows = [pose(self.motion, t) for t in times]
        for row in (rows[2], rows[-1]):
            row["bones"]["load"] = dict(head=[1., 0., 1.], tail=[2., 0., 3.])
        r = self.summarize(rows)
        self.assertEqual((r["status"], r["total_kg"]), ("FAIL", 80.))
        self.assertEqual(r["witness"]["observed"], rows[2])
        self.assertEqual(r["witness"]["issues"], ["outside_margin"])
        self.assertEqual(r["min_margin_m"], -.0625)
        self.assertEqual([f["frame"] for f in r["frames"]], times)
        self.assertEqual([f["time_s"] for f in r["frames"]], [(t-10)/24 for t in times])
        self.assertEqual([f["source"] for f in r["frames"]],
                         ["integer", "midpoint", "adaptive", "key", "midpoint", "integer", "midpoint", "integer"])
        bad = r["frames"][2]
        self.assertEqual(bad["com_m"], [.3125, 0., 1.125])
        self.assertAlmostEqual(bad["target_com_xy_m"][0], .24)
        self.assertAlmostEqual(bad["delta_com_xy_m"][0], -.0725)
        self.assertTrue(all("observed" not in f for f in r["frames"]))

    def test_static_two_patch_shares_and_old_integer_semantics(self):
        self.motion["contacts"] = [plant("R", x=.25, half=.0625), plant("L", x=-.25, half=.0625)]
        rows = [pose(self.motion, t, (t-10)/8) for t in self.times]
        r = self.summarize(rows)
        self.assertEqual(r["status"], "CLEAR_AT_SAMPLES")
        self.assertEqual(r["gaps"], [])
        self.assertIsNone(r["witness"])
        # Each footprint extends 1/16 m either side of its centre. At the
        # midpoint COM x=1/8, the left share f must satisfy |1/8 - f/2| <= 1/16.
        self.assertEqual(r["frames"][2]["vertical_share_bounds"], {"L": [.125, .375], "R": [.625, .875]})
        windows = [dict(id=c["id"], start=10, end=12) for c in self.motion["contacts"]]
        old = support.audit_support(rows[::2], self.motion["mass_segments"], windows, self.motion["support_options"])
        for frame, new in zip(old["frames"], r["frames"][::2]):
            self.assertEqual(frame, {k: new[k] for k in frame})
        rows[2]["contacts"]["L"][0][2] += .001
        self.assertIsNone(self.summarize(rows)["frames"][2]["vertical_share_bounds"])

    def test_fixed_anchor_survives_support_change_and_replant(self):
        self.motion["contacts"] = [plant("L", end=10), plant("R"), plant("L", start=12, x=.5)]
        rows = [pose(self.motion, t) for t in self.times]
        for i, row in enumerate(rows):
            row["contacts"]["R"][2][2] += .0015*i
        r = self.summarize(rows)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["witness"]["frame"], 12)
        self.assertEqual(r["witness"]["issues"], ["contact_drift"])
        self.assertAlmostEqual(r["max_drift_m"], .006)
        self.assertEqual(r["gaps"], [])
        left, right = r["frames"][-1]["contact_drifts"]
        self.assertEqual((left["id"], left["start"], left["distance_m"]), ("L", 12, 0))
        self.assertEqual((right["id"], right["start"], right["marker"]), ("R", 10, 2))
        self.assertAlmostEqual(right["delta_m"][2], -.006)
        self.assertEqual(len(r["frames"][-1]["drift"]), 1)
        self.assertEqual([(c["id"], c["start"]) for c in r["plants"]], [("L", 10), ("L", 12), ("R", 10)])

    def test_open_gaps_never_borrow_endpoint_only_feet(self):
        for extra, reason in (([], "no_support"), ([plant("line", half=0)], "degenerate_support")):
            self.motion["contacts"] = [plant("L", end=10), plant("R", start=11), *extra]
            r = self.summarize([pose(self.motion, t) for t in self.times])
            self.assertEqual(r["status"], "UNKNOWN")
            self.assertIsNone(r["witness"])
            self.assertEqual(r["gaps"], [dict(start=10, end=11, reason=reason,
                                             active_contacts=[dict(id="line", start=10)] if extra else [])])
            self.assertEqual(r["frames"][1]["issues"], [reason])
            self.assertTrue(all(f["ok"] for f in r["frames"][::2]))
        self.motion["contacts"] = []
        r = self.summarize([pose(self.motion, t) for t in self.times])
        self.assertEqual((r["status"], len(r["gaps"]), r["min_margin_m"]), ("UNKNOWN", 2, None))
        self.assertTrue(all(f["target_com_xy_m"] is None for f in r["frames"]))

    def test_handoff_measures_interior_against_only_the_spanning_foot(self):
        self.motion["contacts"] = [plant("A", end=11, x=-.25, half=.125),
                                   plant("B", start=11, x=.25, half=.125)]
        rows = [pose(self.motion, t, (t-11)/4) for t in self.times]
        r = self.summarize(rows)
        self.assertEqual(r["gaps"], [])
        self.assertTrue(all(f["ok"] for f in r["frames"][::2]))
        self.assertEqual(r["witness"]["frame"], 10.5)
        self.assertEqual(r["witness"]["active_contacts"], ["A"])
        self.assertEqual(r["witness"]["margin_m"], 0.)
        self.assertEqual(r["frames"][2]["active_contacts"], ["A", "B"])
        self.assertEqual(r["frames"][3]["active_contacts"], ["B"])

    def test_corner_distance_and_infeasible_target(self):
        self.motion["support_options"]["min_margin_m"] = .26  # half-width is .25
        rows = [pose(self.motion, t, .55) for t in self.times]
        for row in rows:
            for address in ("head", "tail"):
                row["bones"]["body"][address][1] = .9
        r = self.summarize(rows)
        self.assertAlmostEqual(r["min_margin_m"], -.5)
        self.assertEqual(r["witness"]["issues"], ["outside_margin"])
        self.assertEqual(r["frames"][0]["issues"], ["outside_margin", "infeasible_margin"])
        self.assertIsNone(r["frames"][0]["target_com_xy_m"])
        self.assertIsNone(r["frames"][0]["delta_com_xy_m"])

    def test_degenerate_hull_cannot_hide_measured_drift(self):
        self.motion["contacts"] = [plant(half=0)]
        rows = [pose(self.motion, t) for t in self.times]
        rows[-1]["contacts"]["L"][0][0] += .01
        r = self.summarize(rows)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["witness"]["issues"], ["contact_drift"])
        self.assertEqual(r["frames"][-1]["issues"], ["degenerate_support", "contact_drift"])

    def test_threshold_decisions_use_exact_native_measurements(self):
        self.motion["support_options"] = dict(min_margin_m=.125, max_drift_m=.125)
        for x in (math.nextafter(.125, 0), .125, math.nextafter(.125, 1)):
            rows = [pose(self.motion, t, x) for t in self.times]
            r = self.summarize(rows)
            self.assertEqual(r["status"], "FAIL" if x > .125 else "CLEAR_AT_SAMPLES")
        # The distance rounds to .125 but is strictly greater in squared space.
        rows = [pose(self.motion, t) for t in self.times]
        rows[-1]["contacts"]["L"][1][2] = .125
        rows[-1]["contacts"]["L"][1][0] += 2**-38
        r = self.summarize(rows)
        self.assertEqual((r["max_drift_m"], r["status"]), (.125, "FAIL"))
        self.assertEqual(r["frames"][-1]["drift"][0]["marker"], 1)
        replayed = support_sweep.replay_witness(self.cuts, self.motion["mass_segments"], self.motion["contacts"],
                                               self.motion["support_options"], rows[::2], rows[-1])
        self.assertEqual(r["witness"], replayed)

    def test_long_integer_only_and_unsupported_precision_do_not_claim_coverage(self):
        self.motion.update(first=-30, last=569, contacts=[plant(start=-30, end=569)])
        self.cuts = list(range(-30, 570))
        rows = [pose(self.motion, t) for t in self.cuts]
        r = self.summarize(rows)
        self.assertTrue(r["integer_only"])
        self.assertEqual((r["status"], r["frames"][-1]["time_s"]), ("UNKNOWN", 599/24))
        rows[-1]["bones"]["body"]["head"][0] = .8
        self.assertEqual(self.summarize(rows)["witness"]["frame"], 569)
        # A positive key fits binary32 but its next midpoint is unrepresentable.
        self.motion.update(first=0, last=1, contacts=[plant(start=0, end=1)])
        self.cuts = [0., 2**-100, 1.]
        r = self.summarize([pose(self.motion, t) for t in self.cuts])
        self.assertEqual((r["integer_only"], r["status"]), (False, "UNKNOWN"))
        # A negative key may round its subframe up to 1.0 before evaluation.
        self.motion.update(first=-1, last=0, contacts=[plant(start=-1, end=0)])
        self.cuts = [-1., -(2**-100), 0.]
        r = self.summarize([pose(self.motion, t) for t in (-1, 0)])
        self.assertEqual((r["integer_only"], r["status"]), (True, "UNKNOWN"))
        with self.assertRaises(ValueError):
            self.summarize([pose(self.motion, t) for t in self.cuts])

    def test_dense_schedule_still_surfaces_small_measured_excursion(self):
        self.motion.update(first=1, last=65, contacts=[plant(start=1, end=65)])
        self.cuts = list(range(1, 66))
        rows = [pose(self.motion, t/2) for t in range(2, 131)]
        self.assertEqual(self.summarize(rows)["status"], "UNKNOWN")
        rows[-2]["contacts"]["L"][2][2] = .006
        r = self.summarize(rows)
        self.assertEqual((r["status"], r["witness"]["frame"]), ("FAIL", 64.5))

    def test_reject_cross_clip_adjacent_and_invalid_or_unbounded_profiles(self):
        rows = [pose(self.motion, t) for t in self.times]
        for patch in (dict(first=True), dict(last=10**200), dict(first=-10**200), dict(last=610),
                      dict(contacts=[plant(start=9)]), dict(contacts=[plant(end=13)]),
                      dict(contacts=[plant(end=10), plant(start=11)]), dict(contacts=[plant(start=True)]),
                      dict(contacts=[{}]), dict(contacts=[None]), dict(contacts=[plant()]*601),
                      dict(contacts=[dict(plant(), markers_local_m=[[0, 0, 0]]*129)]),
                      dict(contacts=[dict(plant(), markers_local_m=[[0, 0, 0]])]),
                      dict(contacts=[dict(plant(), markers_local_m=[[0, 0, math.inf]])]),
                      dict(mass_segments=[dict(bone="body", kg=True)]),
                      dict(support_options={"max_drift_m": math.inf})):
            with self.subTest(fields=list(patch)), self.assertRaises(ValueError):
                support_timeline.summarize(dict(self.motion, **patch), rows, self.cuts, [], 24)

    def test_reject_missing_unsorted_cross_clip_inexact_or_extra_samples(self):
        rows = [pose(self.motion, t) for t in self.times]
        args = dict(motion=self.motion, rows=rows, cuts=self.cuts, adaptive=[], fps=24)
        for patch in (dict(adaptive=[10.25]), dict(adaptive=[10, 10]), dict(adaptive=[10]*1026),
                      dict(cuts=[10, 12]), dict(cuts=[10, 11, 13]), dict(cuts=[10, True, 11, 12]),
                      dict(cuts=[10]*33369), dict(rows=[rows[0]]*1089),
                      dict(rows=rows[1:]), dict(rows=rows[::-1]), dict(rows=rows[:2]+rows[3:]),
                      dict(rows=rows[::2]), dict(rows=rows[:1]+rows[2:]),
                      dict(rows=rows[:1]+[dict(rows[1], frame=10.1)]+rows[2:]),
                      dict(rows=rows[:-1]+[dict(rows[-1], frame=12.25)]),
                      dict(rows=[dict(rows[0], contacts={})]+rows[1:]),
                      dict(rows=[dict(rows[0], frame=math.nan)]+rows[1:]),
                      dict(rows=[dict(rows[0], extra=0)]+rows[1:]),
                      dict(rows=[dict(rows[0], bones={})]+rows[1:]),
                      dict(fps=False), dict(fps=0), dict(fps=1001), dict(fps=24.0)):
            with self.subTest(fields=list(patch)), self.assertRaises(ValueError):
                support_timeline.summarize(**{**args, **patch})


if __name__ == "__main__":
    unittest.main()
