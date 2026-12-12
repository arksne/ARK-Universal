"""Key-derived probes and independently checked subframe partitions, no Blender."""
import contextlib
import io
import json
import math
from pathlib import Path
import unittest

if __package__:
    from . import keyed_sweep as ks, repair_sweep as guard, repair_key, rigid_sweep
    from .test_run_surface import sample
else:
    import keyed_sweep as ks
    import repair_sweep as guard
    import repair_key
    import rigid_sweep
    from test_run_surface import sample

EXAMPLES = Path(__file__).resolve().parent / "examples"


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.surface = json.loads((EXAMPLES / "repair_surface.json").read_bytes())
        self.cuts = [10, 11-3/256, 11, 11+3/256, 12]
        self.channels = [["sleeve.loc", 0, self.cuts], ["sleeve.rot", 1, self.cuts]]
        self.spec = dict(bone="Sleeve", channel="rotation_euler", frame=11, values=[-math.pi])
        self.hashes = dict(blend_sha256="1"*64, motion_profile_sha256="2"*64,
                           surface_profile_sha256="3"*64, spec_sha256="4"*64)
        self.schedule = ks.schedule(self.channels, 10, 12)

    def test_tight_motion_breaks_keep_every_operator_time_and_neighbor_midpoint(self):
        skin, reason = ks.profile(self.surface, self.schedule)
        self.assertIsNone(reason)
        expected = set(self.surface["frames"]) | set(self.cuts)
        expected.update((a+b)/2 for a, b in zip(self.cuts, self.cuts[1:]))
        self.assertEqual(skin["frames"], sorted(expected))
        self.assertEqual(self.schedule["cuts"], self.cuts)
        self.assertEqual(skin["regions"], self.surface["regions"])
        self.assertNotEqual(skin["frames"], self.surface["frames"])
        self.assertTrue(ks.can_bound(self.cuts))
        self.assertEqual(ks.progress(self.cuts, 11-3/512), 1.5)
        self.assertEqual(ks.progress(self.cuts, 11+3/512), 2.5)
        self.assertEqual(ks.progress(self.cuts, 12), 4.)
        for t in [9, 12.1, True, math.nan]:
            with self.assertRaises(ValueError):
                ks.progress(self.cuts, t)

    def test_union_of_mixed_channels_does_not_fake_synchronization(self):
        channels = [["a", 0, [10, 11, 12]], ["a", 1, [10+11/256, 10+14/256, 10+17/256]]]
        schedule = ks.schedule(channels, 10, 12)
        result, reason = ks.profile(self.surface, schedule)
        self.assertIsNone(reason)
        self.assertIn(10.0546875, result["frames"])
        self.assertIn(10+12.5/256, result["frames"])
        self.assertFalse(ks.can_bound([10, 10+1/512, 11, 12]))
        self.assertFalse(ks.can_bound([1022, 1023, 1024, 1025]))
        self.assertFalse(ks.can_bound([10, 12]))
        self.assertFalse(ks.can_bound([False, 1, 2]))

    def test_overflow_and_aliased_time_do_not_cull_or_round_the_plan(self):
        dense = ks.schedule([["a", 0, [10 + i/256 for i in range(80)]]], 10, 12)
        self.assertEqual(ks.profile(self.surface, dense), (None, "keyed_profile_budget"))
        not_exact = ks.schedule([["a", 0, [10 + 1/1048576]]], 10, 12)
        self.assertEqual(ks.profile(self.surface, not_exact), (None, "keyed_time_precision"))
        # Both endpoints are binary32, but the second native midpoint (1+x)/2
        # cannot even be formed in binary64 without losing the offset.
        tiny = ks.schedule([["a", 0, [2.**-80]]], 0, 2)
        self.assertEqual(ks.profile({"frames": [0, 1, 2]}, tiny), (None, "keyed_time_precision"))

    def test_no_unvalidated_curves_or_irregular_times(self):
        invalid = [None, [], self.channels[::-1], [self.channels[0]]*2, [["", 1, [11]]],
                   [["a", 3, [11]]], [["a", True, [11]]], [["a", 1, [True]]], [["a", 1, [0]]],
                   [["a", 1, [10, 10]]], [["a", 1, [10.1]]], [["a", 1, [math.inf]]],
                   [["a", 1, [11, 10]]], [["a", 0, []]]]
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                ks.schedule(rows, 10, 12)

    def test_schedule_envelope_binds_all_bytes_and_disallows_hidden_knots(self):
        data = dict(schema="ark.keyed-schedule.v1", **self.hashes, first=10, last=12,
                    blender="4.3.2", unchanged_sha256="f"*64, key_count=10, **self.schedule)
        ks.check_schedule(data, self.hashes, 10, 12)
        for key, bad in [("schema", "bad"), ("first", 10.), ("channels", self.channels[:1][::-1]*2),
                         ("cuts", [10, 11, 12]), ("key_count", 9), ("key_count", True),
                         ("blender", ""), ("extra", 0), ("cuts", [False, 11, 12]),
                         ("unchanged_sha256", "?"*64)] + [(k, "0"*64) for k in self.hashes]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ks.check_schedule(dict(data, **{key: bad}), self.hashes, 10, 12)

    def test_only_native_crossings_generate_keyed_diagnostics(self):
        hit = sample(10.0546875, "FAIL")
        result = dict(samples=[sample(10, "PASS"), hit, sample(11, "UNKNOWN")])
        schedule = ks.schedule([["a", 0, [10, 10.0546875, 12]]], 10, 12)
        rows = ks.crossings(result, schedule)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["frame"], hit["frame"])
        self.assertEqual(rows[0]["face_indices"], hit["face_indices"])
        self.assertEqual(rows[0]["kind"], "key")
        self.assertEqual(rows[0]["bracket_1_64"], [10+12/256, 10+16/256])
        self.assertTrue(all(x >= 0 for x in rows[0]["bounds_overlap_m"]))
        times = [10, 10.0546875, 11]
        ks.require_exact(result, times)
        with self.assertRaises(ValueError):
            ks.require_exact(result, times[:2])
        hit["evaluated_frame"] += .0000001
        with self.assertRaises(ValueError):
            ks.require_exact(result, times)


    def test_inserted_integer_break_is_not_an_authored_key(self):
        schedule = ks.schedule([["a", 0, [10, 10.25, 11, 13]]], 10, 13)
        hits = ks.crossings(dict(samples=[sample(t, "FAIL") for t in (10.125, 11, 12)]), schedule)
        self.assertEqual([h["kind"] for h in hits], ["midpoint", "key", "requested"])

    def test_user_probe_that_cannot_be_evaluated_exactly_must_not_be_rounded(self):
        skin = dict(self.surface, frames=sorted(self.surface["frames"] + [10.1]))
        self.assertEqual(ks.profile(skin, self.schedule), (None, "keyed_time_precision"))

    def test_modes_are_not_silently_combined(self):
        flags = ["--blend", "--spec", "--surface-profile", "--motion-profile", "--report", "--out"]
        args = [value for flag in flags for value in (flag, "never-used")]
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            repair_key.main(args + ["--require-keyed-sweep", "--require-rigid-sweep"])
        self.assertEqual(error.exception.code, 2)


class KeySupportTests(unittest.TestCase):
    def setUp(self):
        self.times = [10, 10.25, 11, 11+3/512, 12]
        self.profile = {"mass_segments": [{"bone": "Body", "kg": 80}, {"bone": "Load", "kg": 20}],
                        "contacts": [{"id": "L", "start": 10, "end": 12},
                                     {"id": "R", "start": 10, "end": 11}],
                        "support_options": {"min_margin_m": .01, "max_drift_m": .005}}

    def rows(self, load=0., drift=0.):
        records = []
        for t in self.times:
            bones = {}
            for name in ("Body", "Load"):
                x = load if name == "Load" and t == self.times[3] else 0.
                bones[name] = {"head": [x, 0, 1], "tail": [x, 0, 2]}
            contacts = {}
            for c in self.profile["contacts"]:
                if c["start"] <= t <= c["end"]:
                    offset = drift if c["id"] == "L" and t == self.times[3] else 0.
                    contacts[c["id"]] = [[x+offset, y, 0] for x in (-.1, .1) for y in (-.2, .2)]
            records.append(dict(frame=t, bones=bones, contacts=contacts))
        return records

    def test_subframe_support_uses_original_anchor_through_handoff(self):
        ordinary = ks.support(self.rows(), self.times, self.profile)
        self.assertEqual(ordinary["status"], "PASS")
        self.assertEqual([r["frame"] for r in ordinary["frames"]], self.times)
        shifted = ks.support(self.rows(drift=.03), self.times, self.profile)
        self.assertEqual(shifted["status"], "FAIL")
        self.assertAlmostEqual(shifted["max_drift_m"], .03)
        self.assertEqual(shifted["frames"][3]["issues"], ["contact_drift"])
        self.assertEqual(shifted["frames"][3]["active_contacts"], ["L"])
        self.assertEqual(shifted["frames"][4]["issues"], [])

    def test_load_outside_support_only_between_integers(self):
        report = ks.support(self.rows(load=.65), self.times, self.profile)
        self.assertEqual(report["status"], "FAIL")
        self.assertAlmostEqual(report["min_margin_m"], -.03)
        self.assertEqual([r["frame"] for r in report["frames"] if not r["ok"]], self.times[3:4])

    def test_uncovered_times_and_missing_observations_never_approve(self):
        self.profile["contacts"] = [dict(id="L", start=10, end=11), dict(id="R", start=12, end=12)]
        rows = self.rows()
        self.assertEqual(ks.support(rows, self.times, self.profile)["status"], "UNKNOWN")
        for altered in (rows[:-1], rows[::-1], [dict(rows[0], frame=True)] + rows[1:],
                        [dict(rows[0], bones={})] + rows[1:],
                        [dict(rows[0], extra=1)] + rows[1:]):
            with self.assertRaises(ValueError):
                ks.support(altered, self.times, self.profile)


class CoverTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(bone="Sleeve", channel="rotation_euler", frame=11, values=[-3.14])
        self.hashes = dict(blend_sha256="1"*64, motion_profile_sha256="2"*64,
                           surface_profile_sha256="3"*64, spec_sha256="4"*64)
        self.cuts = [10, 11-3/256, 11, 11+3/256, 12]
        self.skin = dict(blender="4.3.2", regions=[{"object": "A"}, {"object": "B"}],
                         samples=[sample(t, "PASS") for t in sorted(ks.events(self.cuts))])
        leaves = [[a, b, [1, 0, 0], .005] for a, b in zip(self.cuts, self.cuts[1:])]
        self.row = dict(schema="ark.keyed-sweep.v1", **self.hashes,
                        scope=guard.KEYED_SCOPE, blender=self.skin["blender"], cuts=self.cuts,
                        regions=self.skin["regions"], first=10, last=12,
                        topology_sha256=self.skin["samples"][0]["topology_sha256"],
                        bones=["Torso", "Sleeve"], angles_rad=[[0, 0], [0, 0], [0, -3.14], [0, 0], [0, 0]],
                        reserve_m=2e-5, max_probe_error_m=1e-6, radii_m=[.2, .3],
                        status="PASS", reason="rigid_chord_bound", probes=5, intervals=4,
                        leaves=leaves, min_margin_m=.005, witness=None, unresolved_interval=None)

    def check(self, row):
        guard.check_receipt(row, self.hashes, self.skin, 10, 12, self.spec, cuts=self.cuts)

    def test_only_dyadic_subdivision_of_true_key_intervals_accepted(self):
        self.check(self.row)
        leaves = self.row["leaves"]
        a, b, axis, margin = leaves[1]
        t = (a+b)/2
        self.check(dict(self.row, intervals=5, probes=6,
                        leaves=leaves[:1] + [[a, t, axis, margin], [t, b, axis, margin]] + leaves[2:]))
        for t in (a + (b-a)/3, a + 1/16384, b + 1/256):
            with self.assertRaises(ValueError):
                self.check(dict(self.row, intervals=5, probes=6,
                                leaves=leaves[:1] + [[a, t, axis, margin], [t, b, axis, margin]] + leaves[2:]))
        with self.assertRaises(ValueError):
            self.check(dict(self.row, intervals=3, probes=4, leaves=leaves[:1]+[[a, self.cuts[3], axis, margin]]+leaves[3:]))

    def test_stale_integer_model_or_wrong_angular_key_rejected(self):
        for key, value in [("cuts", [10, 11, 12]), ("schema", "ark.rigid-sweep.v1"),
                           ("scope", guard.RIGID_SCOPE), ("angles_rad", [[0, 0]]*5),
                           ("angles_rad", [[0, 0], [0, -3.14], [0, 0]])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(dict(self.row, **{key: value}))
        with self.assertRaises(ValueError):
            guard.check_receipt(self.row, self.hashes, self.skin, 10, 12, self.spec)

    def test_time_resolution_refuses_a_too_fine_split_instead_of_aliasing(self):
        calls = []

        def sample_at(t):
            calls.append(t)
            return [[0, 0, 0]], [[0, 0, 0]], None

        args = ([0, 3/256], [1, 1], [[0, 0], [0, 0]], sample_at)
        result = rigid_sweep.assess(*args, frame_ticks=4096)
        self.assertEqual((result["status"], result["reason"]), ("UNKNOWN", "time_resolution"))
        self.assertEqual(sorted(calls), [i*3/4096 for i in range(17)])
        for budget in (0, 4097, True, 256.0, 3000):
            self.assertEqual(rigid_sweep.assess(*args, frame_ticks=budget)["reason"], "invalid_input")

    def test_missing_native_neighbor_cannot_validate_a_positive_receipt(self):
        self.skin["samples"] = [s for s in self.skin["samples"] if s["frame"] in self.cuts]
        with self.assertRaises(ValueError):
            self.check(self.row)

    def test_swap_mutation_on_unknown_must_not_authorize(self):
        row = dict(self.row, status="UNKNOWN", reason="unsupported", probes=0, intervals=0, leaves=[],
                   topology_sha256=None, min_margin_m=None, bones=None, angles_rad=None, radii_m=None,
                   max_probe_error_m=None)
        self.check(row)
        for key, value in (("status","PASS"), ("cuts", self.cuts[:-1]), ("leaves", self.row["leaves"])):
            with self.assertRaises(ValueError):
                self.check(dict(row, **{key:value}))

if __name__ == "__main__":
    unittest.main()
