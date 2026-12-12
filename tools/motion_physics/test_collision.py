"""Independent controls for bounded self-collision checks on world capsules."""

import copy
import json
import math
import unittest
from unittest.mock import patch

if __package__:
    from . import collision
else:
    import collision


def capsule(name, radius=.05, parent=None):
    return {"bone": name, "radius_m": radius, "parent": parent}


BODY = [capsule("Forearm"), capsule("Spine", .10)]


def bone(head, tail):
    return {"head": head, "tail": tail}


def frame(number, x, y=0.0):
    return {"frame": number, "bones": {
        "Spine": bone([0, 0, .85], [0, 0, 1.4]),
        "Forearm": bone([x, y, .9], [x, y, 1.2]),
    }}


def run(frames, capsules=BODY, **kwargs):
    report = collision.analyze_collisions(frames, capsules, **kwargs)
    json.dumps(report, allow_nan=False)
    return report


class CollisionTests(unittest.TestCase):
    def test_clear_keys_but_crossing_forearm_between_frames(self):
        # Gap at both keys is .15 m; penetration occurs for t in (.25,.75).
        frames = [frame(1, -.3), frame(2, .3)]
        original = copy.deepcopy(frames)
        report = run(frames)
        self.assertEqual(original, frames)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["pair_count"], 1)
        self.assertEqual(report["pairs_checked"], 1)
        self.assertAlmostEqual(report["min_sampled_clearance_m"], -.15)
        self.assertAlmostEqual(report["max_sampled_penetration_m"], .15)
        witness, = report["findings"]
        self.assertEqual(witness["pair"], ["Forearm", "Spine"])
        self.assertEqual(witness["frame"], 1.5)
        self.assertAlmostEqual(witness["penetration_m"], .15)
        self.assertIsNone(witness["correction"]["direction"])

    def test_narrow_off_midpoint_hit_requires_subdivision(self):
        # Radius sum .004 m. At t=0, .25, .50, .75 and 1 the bones are separate.
        small = [capsule("Forearm", .002), capsule("Spine", .002)]
        report = run([frame(10, -1), frame(13, 2)], small)
        self.assertEqual(report["status"], "FAIL")
        hit, = report["findings"]
        self.assertLess(abs(hit["frame"] - 11), .004)
        self.assertAlmostEqual(hit["penetration_m"], .004 - abs(hit["frame"] - 11))

    def test_fast_near_miss_uses_directional_separation_not_path_length(self):
        for y, expected in ((.15, "UNKNOWN"), (.15001, "PASS"), (.14999, "FAIL")):
            with self.subTest(y=y):
                report = run([frame(1, -1., y), frame(2, 2., y)])
                self.assertEqual(report["status"], expected)

    def test_distinct_endpoint_velocities_expose_a_between_key_hit(self):
        # The head stays put. Only the tail moves. The interior line passes
        # through the spine at t=.25, not at either end or the midpoint.
        poses = [frame(1, 1), frame(2, 1)]
        for row, x in zip(poses, (-.6, .6)):
            row["bones"]["Forearm"] = bone([.3, -.5, 1], [x, .5, 1])
        report = run(poses, [capsule("Forearm", .01), capsule("Spine", .01)])
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["findings"][0]["frame"], 1.25)
        self.assertAlmostEqual(report["max_sampled_penetration_m"], .02)

    def test_segment_interiors_caps_and_degenerate_spheres(self):
        # Endpoints alone miss the interior of two perpendicular segments.
        for a, b, expected in (
            ([-1,.1,1], [1,.1,1], .1),
            ([.12,0,1.49], [.12,0,2], .15),
            ([.2,0,1], [.2,0,1], .2),
            ([.1,0,1.2], [.1 + 1e-14,0,.9], .1),
        ):
            with self.subTest(head=a):
                frames = [frame(3, 1), frame(4, 1)]
                for f in frames:
                    f["bones"]["Forearm"] = bone(a, b)
                report = run(frames)
                self.assertAlmostEqual(report["min_sampled_clearance_m"], expected - .15)
                self.assertEqual(report["status"], {.1:"FAIL", .15:"UNKNOWN", .2:"PASS"}[expected])

    def test_strict_buffer_and_recheck_hint_without_changing_the_pose(self):
        frames = [frame(1, .165), frame(2, .165)]
        self.assertEqual(run(frames)["status"], "PASS")
        report = run(frames, clearance_m=.02)
        self.assertEqual(report["status"], "FAIL")
        finding, = report["findings"]
        self.assertEqual(finding["penetration_m"], 0)
        self.assertAlmostEqual(finding["clearance_m"], .015)
        correction = finding["correction"]
        self.assertEqual(correction["bone"], "Forearm")
        self.assertEqual(correction["direction"], [1., 0., 0.])
        self.assertAlmostEqual(correction["minimum_shift_m"], .005)
        x = .165 + correction["minimum_shift_m"] + .001
        self.assertEqual(run([frame(1, x), frame(2, x)], clearance_m=.02)["status"], "PASS")

    def test_direct_parent_exclusion_not_siblings_or_grandparents(self):
        frames = [frame(1, 0), frame(2, 0)]
        for row in frames:
            row["bones"]["Upper"] = row["bones"]["Spine"]
        for parent in ("Spine", "Upper"):
            profile = [capsule("Upper"), capsule("Spine", parent="Upper"),
                       capsule("Forearm", parent=parent)]
            expected = ["Forearm", "Upper" if parent == "Spine" else "Spine"]
            report = run(frames, profile)
            self.assertEqual(report["pair_count"], 1)
            self.assertEqual(report["findings"][0]["pair"], expected)
            self.assertEqual(len(report["excluded_pairs"]), 2)
            self.assertEqual({p["reason"] for p in report["excluded_pairs"]}, {"adjacent"})
            excluded = run(frames, profile, allowed_pairs=[expected[::-1]])
            self.assertEqual(excluded["pair_count"], 0)
            self.assertEqual(excluded["status"], "UNKNOWN")
            self.assertIn("allowed", {p["reason"] for p in excluded["excluded_pairs"]})

    def test_pair_specific_contact_does_not_hide_other_conflicts(self):
        frames = [frame(1, 0), frame(2, 0)]
        for row in frames:
            row["bones"]["Hand"] = row["bones"]["Spine"]
        report = run(frames, BODY + [capsule("Hand")], allowed_pairs=[["Spine", "Forearm"]])
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["pair_count"], 2)
        self.assertEqual([row["pair"] for row in report["excluded_pairs"]], [["Forearm", "Spine"]])

    def test_no_certification_for_unsupported_motion_or_ambiguous_contact(self):
        frames = [frame(1, 1), frame(2, 1)]
        for mode in ("rotating_bones", "smooth", "step", "bezier"):
            report = run(frames, interpolation=mode)
            self.assertEqual(report["status"], "UNKNOWN")
            self.assertEqual(report["pairs_checked"], 0)
            self.assertTrue(report["reason"])
        for x in (.15, .15 + 1e-10, .15 - 1e-10):
            report = run([frame(1, x), frame(2, x)])
            self.assertEqual(report["status"], "UNKNOWN")
            self.assertEqual(report["findings"][0]["interval"], [1, 2])

    def test_bounded_search_never_returns_false_pass(self):
        clear = [frame(1, 1), frame(2, 1)]
        for constant in ("MAX_PAIR_FRAMES", "MAX_SAMPLES"):
            with patch.object(collision, constant, 1):
                report = run(clear)
                self.assertEqual(report["status"], "UNKNOWN")
                self.assertTrue(report["reason"])
        small = [capsule("Forearm", 1e-7), capsule("Spine", 1e-7)]
        report = run([frame(1, -1), frame(2, 2)], small)
        self.assertEqual(report["status"], "UNKNOWN")
        lo, hi = report["findings"][0]["interval"]
        self.assertLessEqual(lo, 1 + 1/3)
        self.assertGreaterEqual(hi, 1 + 1/3)

    def test_last_clear_sample_cannot_extend_a_subdivision_budget(self):
        # Root needs refinement; the left cell at .25 is clear. No budget is
        # left for the right half. It contains a hit at .9, so PASS is wrong.
        small = [capsule("Spine", .01), capsule("Forearm", .01)]
        with patch.object(collision, "MAX_INTERVAL_SAMPLES", 2):
            report = run([frame(1, -.9), frame(2, .1)], small)
        self.assertEqual(report["sample_count"], 4)
        self.assertEqual(report["status"], "UNKNOWN")
        self.assertEqual(report["findings"][0]["interval"], [1.5, 2])
        self.assertEqual(report["reason"], "subdivision_budget")

    def test_budget_covers_both_halves_before_refining_the_left(self):
        # The tail moves four times as fast as the head. The first half
        # needs refinement but the second half has a direct witness at .75.
        poses = [frame(1, 1), frame(2, 1)]
        for row, x in zip(poses, (.75, -.25)):
            row["bones"]["Forearm"] = bone([x, 0, 1], [4*x, 0, 1.1])
        with patch.object(collision, "MAX_INTERVAL_SAMPLES", 3):
            report = run(poses)
        self.assertEqual(report["sample_count"], 5)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["findings"][0]["frame"], 1.75)

    def test_exhaustion_or_truncation_does_not_erase_a_known_failure(self):
        with patch.object(collision, "MAX_SAMPLES", 1):
            report = run([frame(1, .1), frame(2, .2)])
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["reason"], "sample_budget")
        self.assertEqual(report["pairs_checked"], 0)
        self.assertEqual(report["findings"][0]["frame"], 1)
        many = [capsule(str(i), (i + 1) / 100) for i in range(10)]
        poses = [{"frame": i, "bones": {c["bone"]: bone([0,0,0], [0,0,0]) for c in many}}
                 for i in (1, 2)]
        report = run(poses, many)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["pairs_checked"], 45)
        self.assertEqual(len(report["findings"]), 32)
        self.assertTrue(report["findings_truncated"])
        self.assertEqual(report["findings"][0]["pair"], ["8", "9"])

    def test_bad_shapes_metadata_and_units_are_not_silently_coerced(self):
        frames = [frame(1, 1), frame(2, 1)]
        for value in (True, 0, -1, "1", math.nan, math.inf, 10**500):
            with self.assertRaises(ValueError):
                run(frames, [capsule("Forearm", value)] + BODY[1:])
        for value in (True, "1", math.nan, math.inf, 10**500):
            with self.assertRaises(ValueError):
                run([frame(1, value), frame(2, 1)])
            with self.assertRaises(ValueError):
                run(frames, clearance_m=value)
        for profile in ([], BODY + BODY, [capsule("Forearm", parent="Missing")],
                        [capsule("Forearm", parent="Spine"), capsule("Spine", parent="Forearm")],
                        [capsule("Missing")], [{"bone":"Forearm", "radius_m":.05}],
                        [dict(BODY[0], locked=True), BODY[1]]):
            with self.assertRaises(ValueError):
                run(frames, profile)
        for allowed in ([["Forearm","Spine"], ["Spine","Forearm"]], [["Spine","Spine"]],
                        [["Spine","Missing"]], [1], None):
            with self.assertRaises(ValueError):
                run(frames, allowed_pairs=allowed)
        for mode in (None, True, "", "a" * 129):
            with self.assertRaises(ValueError):
                run(frames, interpolation=mode)
        for rows in ([], frames[:1], frames[::-1], frames * 301, [frame(True, 1), frames[1]],
                     [frames[0], frames[0]], [frames[0], {"frame":2, "bones":{}}]):
            with self.assertRaises(ValueError):
                run(rows)


if __name__ == "__main__":
    unittest.main()
