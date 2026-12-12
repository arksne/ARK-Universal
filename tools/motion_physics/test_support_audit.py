"""Read-only support scheduling and replay controls, no Blender."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

if __package__:
    from . import keyed_sweep, support_sweep, support_audit
else:
    import keyed_sweep
    import support_sweep
    import support_audit


def profile(count=3):
    path = Path(__file__).with_name("examples") / "repair_motion.json"
    data = json.loads(path.read_bytes())
    data.update(first=1, last=count, locked_frames=[], locked_bones=[], capsules=[], allowed_pairs=[],
                mass_segments=[dict(bone="Body", kg=60)], contacts=[
                    dict(id="L", bone="Foot", start=1, end=count,
                         markers_local_m=[[x, y, 0] for x in (-.1, .1) for y in (-.2, .2)])])
    return data


def native(t, x=0.):
    return dict(frame=t, bones={"Body": {"head": [x, 0, 0], "tail": [x, 1, 0]}},
                contacts={"L": profile()["contacts"][0]["markers_local_m"]})


class StandaloneBoundTests(unittest.TestCase):
    def test_long_synchronized_track_is_not_a_repair_window(self):
        cuts = list(range(1, 65))
        data = profile(64)
        data["mass_segments"][0]["fraction"] = 0
        tracks = {name: dict(axis=2, angles_rad=[0.]*64, length_m=1.) for name in ("Body", "Foot")}
        args = cuts, data["mass_segments"], data["contacts"], data["support_options"], tracks, lambda t: (native(t), native(t))
        self.assertFalse(keyed_sweep.can_bound(cuts))
        self.assertEqual(support_sweep.assess(*args)["status"], "UNKNOWN")
        extended = support_sweep.assess(*args, standalone=True)
        self.assertEqual(extended["status"], "PASS")
        self.assertEqual(extended["intervals"], 63)
        self.assertEqual(extended["probes"], 64)
        self.assertAlmostEqual(extended["min_margin_m"], .1-2e-5)
        self.assertEqual(support_sweep.assess(*args)["status"], "UNKNOWN")

    def test_native_only_support_preserves_exact_thresholds_outside_sweep_domain(self):
        data = profile(600)
        data["mass_segments"][0]["fraction"] = 0
        p = support_sweep._Profile(list(range(1, 601)), data["mass_segments"], data["contacts"],
                                   data["support_options"], native=True)
        for t, x in ((1, 0.), (600, .095)):
            row, active = native(t, x), p.active(t)
            com, markers, _ = p.read(row, t, active)
            if t == 1:
                p.anchors.update(markers)
            sample = p.witness(row, active, com, markers, all_samples=True)
            self.assertEqual(sample["issues"], [] if t == 1 else ["outside_margin"])
            self.assertAlmostEqual(sample["margin_m"], .1-x)
            self.assertEqual(p.witness(row, active, com, markers), None if t == 1 else sample)


class ScheduleTests(unittest.TestCase):
    def test_paste_ready_profile_without_capsules(self):
        template = Path(__file__).with_name("examples") / "support_only.json"
        data = json.loads(template.read_bytes())
        support_audit.validate_motion(data)
        self.assertEqual(data["capsules"], [])
        self.assertEqual([c["kg"] for c in data["mass_segments"]], [60,20])
        self.assertEqual([c["id"] for c in data["contacts"]], ["Foot.L.edge","Foot.L.flat","Foot.R"])

    def test_intermediate_evidence_size_includes_escaped_names_and_lf(self):
        obj = {"rig": "Тест"}
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode("ascii")
        with patch.object(support_audit, "MAX_BYTES", len(data)):
            self.assertEqual(support_audit.encode(obj), data)
        with patch.object(support_audit, "MAX_BYTES", len(data)-1), self.assertRaises(ValueError):
            support_audit.encode(obj)

    def test_complete_probe_sets_only_at_work_limits(self):
        for count, samples in ((544, 1087), (545, 545), (1088, 1088), (1089, 2)):
            keys = [1+i/2048 for i in range(count-1)] + [2]
            cuts, fixed, reason = support_audit.schedule(profile(2), [["Track",0,keys]])
            self.assertEqual((len(cuts), len(fixed), reason), (count, samples, "cut_budget"))
            self.assertEqual(len(fixed), len(set(fixed)))

    def test_long_and_short_time_domains_must_stay_distinct(self):
        for cuts in ([1], [1,3], [1,1.125,3], [1,1.125,1.125,2], [1,1+1/512,2],
                     [1,True,2], [1,2,3.5], [1024,1025], list(range(65))):
            self.assertFalse(support_sweep.standalone_window(cuts))
        for cuts in ([1,2], [-1024,-1023], [1023,1024], [1,1+1/256,2], list(range(64))):
            self.assertTrue(support_sweep.standalone_window(cuts))

    def test_profile_no_embedded_proxy_or_locks_required(self):
        data = profile()
        support_audit.validate_motion(data)
        for patch in (dict(mass_segments=[]), dict(contacts=data["contacts"]*2),
                      dict(allowed_pairs=[["A","B"]]), dict(clearance_m=True),
                      dict(locked_frames=[False]), dict(locked_bones=["B", "B"]),
                      dict(armature="A\x00B"), dict(support_options={"drfit": .05}),
                      dict(capsules=[{"bone":"Body","radius_m":0}])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                support_audit.validate_motion(dict(data, **patch))

    def test_all_knot_midpoints_including_integer_pieces(self):
        original = [1., 2.-3/256, 2., 2.+3/256, 3.]
        cuts, fixed, reason = support_audit.schedule(profile(), [["Body", 0, original]])
        self.assertIsNone(reason)
        self.assertEqual(cuts, original)
        self.assertEqual(fixed, sorted(original + [(x+y)/2 for x, y in zip(cuts, cuts[1:])]))
        self.assertEqual(support_audit.schedule(profile(2), [])[1], [1, 1.5, 2])

    def test_over_budget_retains_real_native_knots_but_not_approval(self):
        for length in (65, 122, 600):
            channels = [["Body", 0, [length-1, length-.5, length]]]
            cuts, fixed, reason = support_audit.schedule(profile(length), channels)
            self.assertEqual(reason, "cut_budget")
            self.assertTrue(set(cuts) <= set(fixed))
            self.assertIn(length-.5, fixed)
            self.assertLessEqual(len(fixed), 1088)
        dense = [1 + i/2048 for i in range(1100)]
        cuts, fixed, reason = support_audit.schedule(profile(), [["Body", 0, dense]])
        self.assertEqual(reason, "cut_budget")
        self.assertEqual(fixed, [1,2,3])
        self.assertEqual(len(cuts), 1102)

    def test_precision_failures_never_round_or_drop_a_key_into_a_pass(self):
        cases = ((1+1/512, "time_lattice"), (1+1/8388608, "time_precision"))
        for t, reason in cases:
            cuts, fixed, found = support_audit.schedule(profile(), [["Body", 0, [t]]])
            self.assertEqual(found, reason)
            self.assertIn(t, fixed)
            self.assertEqual(cuts, [1,t,2,3])
        data = dict(profile(), first=-1, last=1)
        self.assertEqual(support_audit.schedule(data, [["Body", 1, [-2.**-80]]])[1], [-1, 0, 1])

    def test_channel_schedule_validation(self):
        for c in (None, [[False, 1, [1]]], [["x", True, [1]]], [["x", -1, [2]]],
                  [["x", 0, [1,2,2]]], [["x", 1, [1.1]]], [["x",0,[False]]], [["x",2,[]]],
                  [["x",0,[4]]], [["x",1,[1]], ["x",1,[2]]], [["x", 0, [2]], ["a",0,[1]]]):
            with self.subTest(channels=c), self.assertRaises(ValueError):
                support_audit.schedule(profile(), c)


if __name__ == "__main__":
    unittest.main()
