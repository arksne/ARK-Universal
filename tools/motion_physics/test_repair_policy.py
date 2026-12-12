"""Portable repair policy controls; synthetic reports, not a Blender test."""
import copy
import json
import math
from pathlib import Path
import struct
import unittest

if __package__:
    from . import blender_surface, repair_policy as policy, run
    from .test_run_surface import sample
else:
    import blender_surface
    import repair_policy as policy
    import run
    from test_run_surface import sample


PLAN = dict(rig="Test Rig", bone="Arm", channel="location", axis="X", frame=2,
            values=[.12, .09, .055, .08], lock_frames=[1, 4])
MOTION = dict(schema="ark.motion-physics-blender.v1", armature="Test Rig", first=1, last=4,
              interpolation="linear_world_endpoints", locked_frames=[1, 4], locked_bones=["Body"],
              capsules=[{"bone": "Arm", "radius_m": .04}, {"bone": "Body", "radius_m": .12}])
SURFACE = dict(schema="ark.surface.profile.v1", regions=[{"object": "A"}, {"object": "B"}],
               frames=[1 + k/16 for k in range(49)])


class PlanTests(unittest.TestCase):
    def test_stored_values_and_input_indices_not_author_order(self):
        raw = copy.deepcopy(PLAN)
        choices = policy.prepare_candidates(raw, 0)
        self.assertEqual(raw, PLAN)
        self.assertEqual([c["index"] for c in choices], [2, 3, 1, 0])
        for entry, value in zip(choices, [.055, .08, .09, .12]):
            stored = struct.unpack("f", struct.pack("f", value))[0]
            self.assertEqual(entry["value"], stored)
            self.assertEqual(entry["delta"], stored)
        tied = policy.prepare_candidates(dict(PLAN, values=[-.125, .125, .0625]), 0)
        self.assertEqual([c["index"] for c in tied], [2, 0, 1])

    def test_explicit_pi_turnover_uses_raw_not_wrapped_distance(self):
        raw = dict(PLAN, channel="rotation_euler", axis="Y", values=[-math.pi, 3.])
        a, b = policy.prepare_candidates(raw, math.pi)
        self.assertEqual([a["index"], b["index"]], [1, 0])
        self.assertAlmostEqual(b["value"], -math.pi, places=6)
        self.assertAlmostEqual(b["delta"], math.tau, places=6)
        self.assertEqual(policy.prepare_candidates(policy.validate_spec(raw), math.pi), [a, b])

    def test_no_zero_no_noop_no_duplicates_even_after_rounding(self):
        for values in ([0], [-0.], [1e-8], [.2, .2 + 1e-10], [.1 + 1e-10]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                policy.prepare_candidates(dict(PLAN, values=values), .1)
        explicit = dict(PLAN, values=[0], allow_zero=True)
        self.assertEqual(policy.prepare_candidates(explicit, .1)[0]["value"], 0.)
        with self.assertRaises(ValueError):
            policy.prepare_candidates(explicit, 0)

    def test_closed_finite_request_bounds_and_native_key(self):
        for changes in (
            {"expression": "x"}, {"rig": ""}, {"bone": "a\0b"}, {"rig": "я"*65},
            {"axis": "x"}, {"axis": 1}, {"channel": "scale"}, {"frame": True}, {"frame": 2.},
            {"frame": -1000001}, {"lock_frames": [1]}, {"lock_frames": [1., 4]},
            {"lock_frames": [1, 2, 4]}, {"lock_frames": [1, 4, 4]}, {"lock_frames": [3, 4]},
            {"lock_frames": [1, 5]},
            {"allow_zero": 1}, {"values": None}, {"values": []}, {"values": [.125] * 9},
            {"values": [1.001]}, {"channel": "rotation_euler", "values": [3.15]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                policy.validate_spec({**PLAN, **changes})
        for bad in (True, None, "1", math.inf, -math.inf, math.nan, 10**400):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                policy.validate_spec(dict(PLAN, values=[bad]))
            with self.subTest(original=bad), self.assertRaises(ValueError):
                policy.prepare_candidates(PLAN, bad)
        with self.assertRaises(ValueError):
            policy.prepare_candidates(dict(PLAN, values=[.75]), -.75)
        self.assertEqual(len(policy.prepare_candidates(dict(PLAN, values=[i/8 for i in range(1, 9)]), 0)), 8)

    def test_only_covered_unlocked_key_and_complete_grid(self):
        policy.validate_profiles(PLAN, MOTION, SURFACE)
        policy.validate_profiles(dict(PLAN, lock_frames=[4, 3, 1]), MOTION, SURFACE)
        for changes in ({"armature": "Other"}, {"locked_bones": ["Arm"]}, {"capsules": []},
                        {"locked_frames": [1, 3, 4]}, {"locked_frames": [True, 4]}, {"last": 5}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                policy.validate_profiles(PLAN, {**MOTION, **changes}, SURFACE)
        grid = SURFACE["frames"]
        policy.validate_profiles(PLAN, MOTION, dict(SURFACE, frames=sorted([*grid, 1.421875, 2.578125])))
        for times in (grid[::4], [*grid[:6], *grid[7:]], [0, *grid]):
            with self.subTest(times=times), self.assertRaises(ValueError):
                policy.validate_profiles(PLAN, MOTION, dict(SURFACE, frames=times))


def evidence(baseline=False):
    clip = json.loads((Path(__file__).parent / "examples" / "corrected.json").read_bytes())
    motion = run.analyze(clip)
    motion["input_sha256"] = "c" * 64
    source = dict(schema="ark.motion-physics-source.v1", armature="Test Rig", scene="Test", blender="4.3.2",
                  blend_sha256="b" * 64, spec_sha256="d" * 64, clip_sha256="c" * 64, first=1, last=4,
                  fps=24, interpolation=MOTION["interpolation"])
    status = "FAIL" if baseline else "PASS"
    surface = dict(schema="ark.surface.report.v1", scope=blender_surface.SCOPE, scene="Test", blender="4.3.2",
                   fps=24, regions=SURFACE["regions"], blend_sha256="b" * 64, profile_sha256="e" * 64,
                   samples=[sample(t, status if t == 1.5 else "PASS") for t in SURFACE["frames"]], status=status)
    args = dict(source=source, surface_profile=SURFACE, blend_sha256="b" * 64,
                motion_profile_sha256="d" * 64, surface_profile_sha256="e" * 64)
    if not baseline:
        run.compare(clip, motion, clip, "c" * 64)  # twist can leave every proxy sample identical
        args.update(baseline_sha256="c" * 64, unchanged_keys=True, locks_ok=True, contacts_ok=True)
    return motion, surface, args


class EvidenceTests(unittest.TestCase):
    def test_baseline_requires_proven_crossing_and_nothing_unknown(self):
        proxy, skin, args = evidence(True)
        self.assertTrue(policy.baseline_eligible(proxy, skin, **args))
        for report in (dict(skin, status="PASS"), dict(skin, status="UNKNOWN"), dict(skin, samples=[]),
                       dict(skin, samples=[sample(1, "UNKNOWN"), *skin["samples"][1:]])):
            self.assertFalse(policy.baseline_eligible(proxy, report, **args))
        skin["samples"][8]["surface"]["witness_m"] = None
        self.assertFalse(policy.baseline_eligible(proxy, skin, **args))

    def test_full_proxy_skin_comparison_and_true_native_checks_required(self):
        proxy, skin, args = evidence()
        self.assertTrue(policy.candidate_passes(proxy, skin, **args))
        for key in ("unchanged_keys", "locks_ok", "contacts_ok"):
            for bad in (False, 1, "true", None):
                with self.subTest(key=key, bad=bad):
                    self.assertFalse(policy.candidate_passes(proxy, skin, **{**args, key: bad}))
        for key in ("blend_sha256", "motion_profile_sha256", "surface_profile_sha256", "baseline_sha256"):
            with self.subTest(key=key):
                self.assertFalse(policy.candidate_passes(proxy, skin, **{**args, key: "a" * 64}))

    def test_no_green_aggregate_can_hide_a_missing_or_contradictory_sample(self):
        proxy, skin, args = evidence()
        for target, key, value in (
            (proxy, "comparison", None), (proxy, "status", "FAIL"), (proxy, "input_sha256", "0" * 64),
            (proxy["comparison"], "status", "UNKNOWN"), (proxy["comparison"], "baseline_status", "FAIL"),
            (proxy["comparison"], "changed_contact_samples", 1), (proxy["comparison"], "violation_count", False),
            (proxy["comparison"], "locked_frame_samples", 0), (proxy["comparison"], "contact_anchor_samples", 0),
            (proxy["support"], "status", "FAIL"), (proxy["support"]["frames"][1], "ok", False),
            (proxy["collision"], "status", "UNKNOWN"), (proxy["collision"], "pairs_checked", 0),
            (proxy["collision"], "unresolved_intervals", 1), (skin, "scene", "other"), (skin, "fps", 25),
            (proxy["support"], "min_margin_m", -.1), (proxy["support"]["frames"][0], "margin_m", 0.),
            (proxy["collision"], "max_sampled_penetration_m", 1.), (proxy["collision"], "sample_count", 0),
            (proxy["collision"], "sample_count", True), (proxy["collision"], "pair_count", True),
            (proxy["collision"], "max_sampled_penetration_m", False),
            (proxy["collision"], "min_sampled_clearance_m", math.inf),
            (proxy["support"]["frames"][0], "max_drift_m", False),
            (proxy["profile"]["collision_options"], "interpolation", "constant"),
            (args["source"], "armature", None), (skin["samples"][2], "evaluated_frame", 3.5),
            (skin, "samples", skin["samples"][:-1]), (skin["samples"][1]["surface"], "status", "UNKNOWN"),
            (skin, "status", "UNKNOWN"), (args["source"], "first", True), (args["source"], "clip_sha256", None),
        ):
            old = target[key]
            target[key] = value
            with self.subTest(key=key, value=value):
                self.assertFalse(policy.candidate_passes(proxy, skin, **args))
            target[key] = old

    def test_extra_declared_probes_and_region_pair_must_match_even_on_a_full_grid(self):
        proxy, skin, args = evidence()
        for profile in (dict(SURFACE, regions=list(reversed(SURFACE["regions"]))),
                        dict(SURFACE, frames=sorted([*SURFACE["frames"], 1.421875]))):
            args["surface_profile"] = profile
            self.assertFalse(policy.candidate_passes(proxy, skin, **args))

    def test_contact_drift_below_tolerance_is_still_a_changed_marker(self):
        _, skin, args = evidence()
        original = json.loads((Path(__file__).parent / "examples" / "corrected.json").read_bytes())
        edited = copy.deepcopy(original)
        edited["frames"][1]["contacts"]["sole"][0][0] += .001
        after = run.analyze(edited)
        run.compare(edited, after, original, args["baseline_sha256"])
        self.assertEqual(after["status"], "PASS")
        self.assertEqual(after["comparison"]["changed_contact_samples"], 1)
        after["input_sha256"] = args["source"]["clip_sha256"] = "f" * 64
        self.assertFalse(policy.candidate_passes(after, skin, **args))


if __name__ == "__main__":
    unittest.main()
