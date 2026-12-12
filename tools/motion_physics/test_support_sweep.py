"""Independent analytic controls for the narrow, ideal support path."""
from copy import deepcopy
from fractions import Fraction
import json
import math
import unittest

if __package__:
    from . import keyed_sweep, support_sweep
else:
    import keyed_sweep
    import support_sweep


def plant(name="L", start=10, end=12, x=0, w=.25, h=.5):
    markers = [[x+a, b, 0] for a in (-w, w) for b in (-h, h)]
    return dict(id=name, bone=name, start=start, end=end, markers_local_m=markers)


class SupportSweepTests(unittest.TestCase):
    def setUp(self):
        self.cuts = [10, 11, 12]
        self.contacts = [plant()]
        self.masses = [dict(bone="load", kg=1, fraction=0)]
        self.options = dict(min_margin_m=.01, max_drift_m=.005)
        self.angles = {}
        self.move = lambda name, t: (0, 0, 0)
        self.calls = []

    def tracks(self):
        return {name: dict(angles_rad=self.angles.get(name, [0]*len(self.cuts)), axis=2, length_m=1)
                for name in {s["bone"] for s in self.masses + self.contacts}}

    def row(self, t):
        # Unit rods along +Y and local markers rotated about Z.
        def place(name, point):
            phase = self.angles.get(name, [0]*len(self.cuts))
            for a, b, lo, hi in zip(self.cuts, self.cuts[1:], phase, phase[1:]):
                if a <= t <= b:
                    angle = lo + (hi-lo)*(t-a)/(b-a)
                    c, s = math.cos(angle), math.sin(angle)
                    x, y, z = point
                    return [u+v for u, v in zip(self.move(name, t), (c*x-s*y, s*x+c*y, z))]
            raise ValueError("off schedule")

        bones = {s["bone"]: dict(head=place(s["bone"], (0, 0, 0)), tail=place(s["bone"], (0, 1, 0)))
                 for s in self.masses}
        contacts = {p["id"]: [place(p["bone"], v) for v in p["markers_local_m"]]
                    for p in self.contacts if p["start"] <= t <= p["end"]}
        return dict(frame=t, bones=bones, contacts=contacts)

    def probe(self, t):
        self.calls.append(t)
        return self.row(t), self.row(t)

    def assess(self, **kw):
        params = dict(cuts=self.cuts, mass_segments=self.masses, contacts=self.contacts,
                      options=self.options, tracks=self.tracks(), probe=self.probe)
        result = support_sweep.assess(**{**params, **kw})
        json.dumps(result, allow_nan=False)
        if result["status"] != "PASS":
            self.assertEqual(result["leaves"], [])
            self.assertIsNone(result["min_margin_m"])
            self.assertIsNone(result["max_drift_m"])
        return result

    def keyed_status(self):
        times = sorted(keyed_sweep.events(self.cuts))
        profile = dict(mass_segments=self.masses, support_options=self.options, contacts=self.contacts)
        return keyed_sweep.support([self.row(t) for t in times], times, profile)["status"]

    def spin(self, bone):
        self.cuts = [10, 11-3/256, 11, 11+3/256, 12]
        self.angles[bone] = [-math.tau, -math.tau, math.tau, -math.tau, -math.tau]

    def test_hidden_weight_excursion_between_clear_knots_and_midpoints(self):
        self.spin("load")
        self.masses = [dict(bone="body", kg=1, fraction=0), dict(bone="load", kg=3, fraction=.4)]
        self.assertEqual(self.keyed_status(), "PASS")
        r = self.assess()
        self.assertEqual((r["status"], r["reason"]), ("FAIL", "native_support_violation"))
        w = r["witness"]
        self.assertEqual(w["issues"], ["outside_margin"])
        self.assertIn(w["frame"], self.calls)
        self.assertEqual(w["observed"], self.row(w["frame"]))
        self.assertLess(w["margin_m"], .01)
        self.assertEqual(w["active_contacts"], ["L"])
        self.assertEqual(w["frame"]*4096 % 1, 0)

    def test_pivoting_sole_hidden_between_clear_contact_samples(self):
        self.spin("L")
        self.assertEqual(self.keyed_status(), "PASS")
        r = self.assess()
        self.assertEqual(r["status"], "FAIL")
        w = r["witness"]
        self.assertEqual(w["issues"], ["contact_drift"])
        self.assertAlmostEqual(w["max_drift_m"], math.hypot(.5, 1))
        self.assertEqual(w["frame"], 11-9/1024)

    def test_weighted_curvature_and_all_dyadic_leaves_bound_dense_oracle(self):
        self.spin("load")
        self.masses = [dict(bone="body", kg=3, fraction=0), dict(bone="load", kg=1, fraction=.7)]
        self.angles["L"] = [0, .001, .003, -.003, 0]
        r = self.assess()
        self.assertEqual((r["status"], r["reason"]), ("PASS", "support_chord_bound"))
        self.assertGreater(r["probes"], len(self.cuts))
        self.assertEqual(r["probes"], len(r["leaves"])+1)
        self.assertEqual(r["intervals"], len(self.cuts)-1)
        self.assertEqual(len(set(self.calls)), r["probes"])
        self.assertEqual(r["min_margin_m"], min(leaf[3] for leaf in r["leaves"]))
        self.assertEqual(r["max_drift_m"], max(leaf[4] for leaf in r["leaves"]))
        previous = 10
        for a, b, active, lower, upper in r["leaves"]:
            self.assertEqual((a, active), (previous, ["L"]))
            self.assertTrue(keyed_sweep.span(a, b, self.cuts))
            previous = b
            for i in range(33):
                row = self.row(a+(b-a)*i/32)
                x, y, _ = row["bones"]["load"]["tail"]
                margin = min(.25-.175*abs(x), .5-.175*abs(y))
                drift = max(math.dist(p, q) for p, q in zip(plant()["markers_local_m"], row["contacts"]["L"]))
                self.assertLessEqual(lower, margin)
                self.assertGreaterEqual(upper, drift)
        self.assertEqual(previous, 12)

    def test_axial_rotation_does_not_orbit_mass_or_on_axis_marker(self):
        self.masses[0]["fraction"] = .25
        self.contacts.append(dict(id="toe", bone="load", start=10, end=12, markers_local_m=[[0, .25, 0]]))
        tracks = self.tracks()
        tracks["load"].update(axis=1, angles_rad=[-6, 6, -6])
        r = self.assess(tracks=tracks, max_probes=3)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["probes"], 3)

    def test_handoff_does_not_borrow_new_foot_at_left_limit(self):
        self.contacts = [plant("A", end=11, x=-.25, w=.1), plant("B", start=11, x=.25, w=.1)]
        self.move = lambda name, t: ((t-11)*.25 if name == "load" else 0, 0, 0)
        self.assertEqual(self.keyed_status(), "PASS")
        r = self.assess()
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual((r["witness"]["frame"], r["witness"]["active_contacts"]), (10.5, ["A"]))

    def test_fixed_anchor_over_support_changes_and_separate_replant(self):
        self.contacts = [plant("L", end=10), plant("R"), plant("L", start=12, x=.3)]
        self.move = lambda name, t: (0, 0, .003*(t-10) if name == "R" else 0)
        r = self.assess()
        self.assertEqual(r["status"], "FAIL")
        self.assertAlmostEqual(r["witness"]["max_drift_m"], .006)
        self.options["max_drift_m"] = .007
        r = self.assess()
        self.assertEqual(r["status"], "PASS")
        self.assertEqual([leaf[2] for leaf in r["leaves"]], [["R"], ["R"]])
        self.assertGreaterEqual(r["max_drift_m"], .006)

    def test_distinct_shapes_degenerate_gaps_and_nonvertical_drift(self):
        for contacts in ([], [plant(end=10), plant("R", start=11)], [plant(w=0)],
                         [plant(w=math.ulp(.5))]):
            self.contacts = contacts
            r = self.assess()
            self.assertEqual(r["status"], "UNKNOWN")
            self.assertIsNone(r["witness"])
        self.contacts = [plant(), plant("R", x=.25)]
        self.move = lambda name, t: (.003*(t-10) if name == "L" else 0, 0, 0)
        self.assertEqual(self.assess()["witness"]["issues"], ["contact_drift"])

    def test_native_corner_distance_not_most_negative_plane(self):
        self.move = lambda name, t: (.55, .9, 0) if name == "load" else (0, 0, 0)
        w = self.assess()["witness"]
        self.assertAlmostEqual(w["margin_m"], -.5)

    def test_one_ulp_and_exact_thresholds_never_round_to_proof(self):
        self.options = dict(min_margin_m=.125, max_drift_m=.125)
        for delta in (math.nextafter(.125, 0), .125, math.nextafter(.125, 1)):
            self.move = lambda name, t: (delta, 0, 0) if name == "load" else (0, 0, min(1, t-10)*delta)
            r = self.assess(max_depth=0)
            if delta > .125:
                self.assertEqual(r["status"], "FAIL")
                self.assertEqual(r["witness"]["issues"], ["outside_margin"])
            else:
                self.assertEqual(r["status"], "UNKNOWN")
                self.assertIsNone(r["witness"])
            self.move = lambda name, t: (0, 0, min(1, t-10)*delta if name == "L" else 0)
            r = self.assess(max_depth=0)
            self.assertEqual(r["status"], "FAIL" if delta > .125 else "UNKNOWN")

    def test_probe_budget_depth_and_exact_time_lattice(self):
        self.cuts = [10, 10+3/256, 11, 12]
        self.move = lambda name, t: (.25 if name == "load" and t == 10 else 0, 0, 0)
        self.options["min_margin_m"] = 0
        for params, reason in ((dict(max_probes=3), "probe_limit"), (dict(max_probes=4), "probe_limit"),
                               (dict(max_depth=0), "depth_limit"), ({}, "time_resolution")):
            self.calls.clear()
            r = self.assess(**params)
            self.assertEqual((r["status"], r["reason"]), ("UNKNOWN", reason))
            self.assertIsNotNone(r["unresolved_interval"])
            self.assertEqual(len(self.calls), r["probes"])
            self.assertTrue(all(t*4096 % 1 == 0 for t in self.calls))

    def test_malformed_inputs_refuse_before_probe(self):
        valid = self.tracks()
        for kw in (dict(cuts=[10, 12]), dict(cuts=[10, 10+1/512, 11, 12]), dict(cuts=[False, 1, 2]),
                   dict(mass_segments=[]), dict(mass_segments=[dict(bone="load", kg=True)]),
                   dict(options=dict(max_drift_m=math.nan)), dict(options=dict(foo=0)),
                   dict(contacts=self.contacts*2), dict(contacts=[plant(start=True)]),
                   dict(contacts=[dict(plant(), markers_local_m=[[0, math.inf, 0]])]),
                   dict(reserve_m=False), dict(reserve_m=0), dict(max_depth=-1), dict(max_depth=True),
                   dict(max_probes=1026), dict(tracks={}), dict(probe=None)):
            with self.subTest(kw=kw):
                self.assertEqual(self.assess(**kw)["reason"], "invalid_input")
        for bad in (dict(axis=True), dict(axis=3), dict(length_m=0), dict(length_m=math.nan),
                    dict(angles_rad=[0, True, 0]), dict(angles_rad=[0, 0]), dict(angles_rad=[0, 7, 0])):
            tracks = deepcopy(valid)
            tracks["load"].update(bad)
            self.assertEqual(self.assess(tracks=tracks)["reason"], "invalid_input")
        self.assertEqual(self.calls, [])

    def test_bad_probe_and_model_disagreement_never_become_witnesses(self):
        for patch in (dict(contacts={}), dict(bones={}), dict(frame=11), dict(extra=0),
                      dict(contacts={"L": [[1, 0, 0]]}),
                      dict(bones={"load": dict(head=[False, 0, 0], tail=[0, 1, 0])})):
            r = self.assess(probe=lambda t: (self.row(t), dict(self.row(t), **patch)))
            self.assertEqual(r["status"], "UNKNOWN")
            self.assertIsNone(r["witness"])

        def mismatch(t):
            a, b = self.probe(t)
            b["bones"]["load"]["head"][0] = .8
            return a, b

        r = self.assess(probe=mismatch)
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertIsNone(r["witness"])

    def test_replay_from_integer_anchors_rejects_fictitious_times_and_poses(self):
        self.spin("L")
        w = self.assess()["witness"]
        frames = [self.row(i) for i in (10, 11, 12)]
        for row in frames:
            row["bones"]["unprofiled"] = row["bones"]["load"]
        args = self.cuts, self.masses, self.contacts, self.options, frames
        self.assertEqual(support_sweep.replay_witness(*args, w["observed"]), w)
        self.assertIsNone(support_sweep.replay_witness(*args, self.row(11)))
        # A width of 3/256 can reach multiples of 3/4096, not one tick.
        for frame in (11-1/4096, 11):
            bad = dict(w["observed"], frame=frame)
            with self.assertRaises(ValueError):
                support_sweep.replay_witness(*args, bad)

    def test_fixed_native_anchor_and_exact_per_point_disagreement(self):
        def shifted(t):
            model, native = self.probe(t)
            for p in native["contacts"]["L"]:
                p[0] += 5e-6
            return model, native

        r = self.assess(probe=shifted)
        self.assertEqual(r["status"], "PASS")
        self.assertLess(r["min_margin_m"], .25-24e-6)
        self.assertGreater(r["max_drift_m"], 24e-6)
        for z in (1e-5, math.nextafter(1e-5, 1.)):
            def changed(t):
                model, native = self.probe(t)
                native["bones"]["load"]["tail"][2] = z
                return model, native

            r = self.assess(probe=changed)
            self.assertEqual(r["status"], "PASS" if z == 1e-5 else "UNKNOWN")
            self.assertEqual(r["max_probe_error_m"], z)

    def test_dyadic_square_root_bounds_for_extreme_and_oblique_inputs(self):
        for power in (-2148, -1024, -140, -1, 0, 8, 21):
            for j in range(1, 32):
                value = Fraction(2)**power * Fraction(j, 33-j)
                lo = support_sweep._sqrt(value, False)
                hi = support_sweep._sqrt(value, True)
                self.assertLessEqual(lo*lo, value)
                self.assertGreaterEqual(hi*hi, value)
                self.assertLessEqual(Fraction(support_sweep._round(lo, False))**2, value)
                self.assertGreaterEqual(Fraction(support_sweep._round(hi, True))**2, value)

    def test_reported_bounds_round_out_not_to_nearest(self):
        r = self.assess()
        self.assertEqual(r["status"], "PASS")
        self.assertLessEqual(Fraction(r["min_margin_m"]), Fraction(.25)-Fraction(2e-5))
        self.assertGreaterEqual(Fraction(r["max_drift_m"]), Fraction(2e-5))


if __name__ == "__main__":
    unittest.main()
