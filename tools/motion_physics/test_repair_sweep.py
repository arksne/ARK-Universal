"""Portable checks for sweep receipts. These do not open Blender."""
import copy
import math
import unittest

if __package__:
    from . import repair_sweep
    from .test_run_surface import sample
else:
    import repair_sweep
    from test_run_surface import sample


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(bone="Sleeve", channel="location", frame=11, values=[.08])
        self.hashes = dict(blend_sha256="1" * 64, motion_profile_sha256="2" * 64,
                           surface_profile_sha256="3" * 64, spec_sha256="4" * 64)
        self.surface = dict(blender="4.3.2", regions=[{"object": "A"}, {"object": "B"}],
                            samples=[sample(10, "PASS"), sample(12, "PASS")])
        self.receipt = dict(schema="ark.rigid-sweep.v1", **self.hashes,
                            scope=repair_sweep.RIGID_SCOPE, blender=self.surface["blender"],
                            regions=self.surface["regions"], first=10, last=12,
                            topology_sha256=self.surface["samples"][0]["topology_sha256"],
                            bones=["Torso", "Sleeve"], angles_rad=[[0, 0], [0, 3.14], [0, 0]],
                            reserve_m=2e-5, max_probe_error_m=1e-6, radii_m=[.2, .3],
                            status="PASS", reason="rigid_chord_bound", probes=4, intervals=3,
                            leaves=[[10, 11, [1, 0, 0], .003],
                                    [11, 11.5, [0, 1, 1], .004],
                                    [11.5, 12, [-1, 1, 0], .005]],
                            min_margin_m=.003, witness=None, unresolved_interval=None)

    def check(self, receipt):
        repair_sweep.check_receipt(receipt, self.hashes, self.surface, 10, 12, self.spec)

    def reject(self, receipt, changes):
        for field, value in changes:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.check(dict(receipt, **{field: value}))

    def test_identity_and_scope_bindings_are_mandatory(self):
        self.check(self.receipt)
        for key in self.receipt:
            with self.subTest(omitted=key), self.assertRaises(ValueError):
                self.check({k: v for k, v in self.receipt.items() if k != key})
        self.reject(self.receipt, [(k, "0" * 64) for k in self.hashes] + [
            ("schema", "ark.surface.report.v1"), ("scope", "sampled only"),
            ("blender", "4.4.0"), ("regions", self.receipt["regions"][::-1]),
            ("first", 9), ("last", 12.0), ("topology_sha256", ["a" * 64] * 2), ("extra", 0)])
        self.surface["blender"] = "4.4.0"
        self.reject(self.receipt, [("blender", "4.4.0")])

    def test_passing_requires_a_positive_reserved_margin_and_complete_counters(self):
        self.reject(self.receipt, [
            ("reserve_m", 0.), ("reserve_m", True), ("max_probe_error_m", 3e-5),
            ("max_probe_error_m", -1e-5), ("max_probe_error_m", math.nan),
            ("radii_m", [.1]), ("radii_m", [True, .2]), ("radii_m", [math.inf, .2]),
            ("radii_m", [11., .2]), ("radii_m", [.2, 0.]), ("bones", ["Torso", ""]),
            ("bones", ["Torso", "Cuff"]), ("bones", ["Sleeve", "Sleeve"]), ("angles_rad", [[0, 0], [0, 0]]),
            ("angles_rad", [[0, 0], [0, 10], [0, 0]]), ("angles_rad", [[0, 0], [0, True], [0, 0]]),
            ("min_margin_m", True), ("min_margin_m", .005), ("min_margin_m", None),
            ("intervals", True), ("intervals", 4), ("probes", 1026), ("probes", 3),
            ("reason", "sampled_clear"), ("status", "UNKNOWN"), ("status", "FAIL"),
            ("witness", {}), ("unresolved_interval", [11., 12.]), ("leaves", [])])
        self.spec.update(channel="rotation_euler", values=[3.14])
        self.check(self.receipt)
        self.reject(self.receipt, [("angles_rad", [[0, 0], [0, -3.14], [0, 0]])])

    def test_contiguous_dyadic_coverage_checked_not_just_status(self):
        for i, value in ((0, 11.125), (0, 10.875), (1, 11), (1, 12.5), (1, 11.3),
                         (2, [0, 0, 0]), (2, [True, 0, 1]), (2, [2, 0, 1]), (2, None),
                         (3, 0.), (3, math.nan)):
            leaves = copy.deepcopy(self.receipt["leaves"])
            leaves[1][i] = value
            self.reject(self.receipt, [("leaves", leaves)])
        # A gapless partition crossing a change of angular velocity is invalid.
        for split in (11.125, 11.3, 11.75):
            left = [10, split, [1, 0, 0], .003]
            right = [split, 12, [1, 0, 0], .004]
            self.reject(dict(self.receipt, intervals=2, probes=3), [("leaves", [left, right])])

    def test_failure_requires_an_in_range_replayable_crossing(self):
        evidence = sample(10.5, "FAIL")
        witness = {"frame": 10.5, "evidence": evidence}
        fail = dict(self.receipt, status="FAIL", reason="transverse_intersection",
                    leaves=[], min_margin_m=None, witness=witness, intervals=0)
        self.check(fail)
        moved = copy.deepcopy(evidence)
        moved["surface"]["witness_m"] = [20., 0., 0.]
        self.reject(fail, [("witness", None), ("reason", "budget"),
                           ("witness", dict(witness, frame=11.5)),
                           ("witness", dict(witness, frame=15, evidence=sample(15, "FAIL"))),
                           ("witness", dict(witness, evidence=moved)),
                           ("witness", dict(witness, evidence=sample(10.5, "PASS")))])

    def test_unknown_is_neither_an_intersection_nor_a_certificate(self):
        unknown = dict(self.receipt, status="UNKNOWN", reason="depth_budget", intervals=0,
                       min_margin_m=None, leaves=[], unresolved_interval=[10, 10.5])
        self.check(unknown)
        self.reject(unknown, [("unresolved_interval", [12, 13]), ("witness", {}),
                              ("min_margin_m", .01), ("reason", ""), ("status", "PASS")])
        unsupported = dict(unknown, reason="unsupported_skin", probes=0, topology_sha256=None,
                           max_probe_error_m=None, radii_m=None, unresolved_interval=None, bones=None, angles_rad=None)
        self.check(unsupported)
        self.reject(unsupported, [("status", "PASS"), ("status", "FAIL"), ("intervals", 1)])


if __name__ == "__main__":
    unittest.main()
