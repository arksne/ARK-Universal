"""Portable receipt and dispatch checks. The native smoke runs separately."""
import contextlib
import copy
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import repair_key, repair_support
else:
    import repair_key
    import repair_support


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.hashes = dict(blend_sha256="a"*64, motion_profile_sha256="b"*64,
                           surface_profile_sha256="c"*64, spec_sha256="d"*64)
        self.cuts = [10, 10.5, 11, 12]
        self.markers = [[-.1, -.1, 0], [.1, -.1, 0], [.1, .1, 0], [-.1, .1, 0]]
        self.motion = dict(first=10, last=12, mass_segments=[dict(bone="Body", kg=1.)],
                           contacts=[dict(id=k, bone=k, start=t, end=t + 1, markers_local_m=self.markers)
                                     for t, k in [(10, "Left"), (11, "Right")]],
                           support_options={"min_margin_m": .01, "max_drift_m": .005})
        self.frames = [self.native(t) for t in (10, 11, 12)]
        self.spec = dict(bone="Body", channel="rotation_euler", axis="Y", frame=11)
        self.keyed = dict(status="PASS", frames=[dict(frame=t, margin_m=.1, max_drift_m=0.,
                                                      active_contacts=list(self.native(t)["contacts"]))
                                                  for t in self.cuts])
        tracks = {name: dict(angles_rad=[0., 0., 0., 0.], axis=1, length_m=1.)
                  for name in ("Body", "Left", "Right")}
        self.row = dict(schema="ark.support-sweep.v1", scope=repair_support.SUPPORT_SCOPE,
                        blender="4.3.2", first=10, last=12, **self.hashes, cuts=self.cuts,
                        reserve_m=2e-5, tracks=tracks, status="PASS", reason="support_chord_bound",
                        probes=5, intervals=3, min_margin_m=.08, max_drift_m=.002,
                        witness=None, max_probe_error_m=1e-7, unresolved_interval=None,
                        leaves=[[10, 10.25, ["Left"], .09, .001],
                                [10.25, 10.5, ["Left"], .08, .002],
                                [10.5, 11, ["Left"], .09, .001],
                                [11, 12, ["Right"], .09, .001]])

    def native(self, t, x=0.):
        active = {c["id"]: self.markers for c in self.motion["contacts"] if c["start"] <= t <= c["end"]}
        return dict(frame=t, bones={"Body": {"head": [x, 0., 0.], "tail": [x, 0., 1.]}}, contacts=active)

    def check(self, row):
        repair_support.check_receipt(row, self.hashes, self.motion, self.cuts, self.frames,
                                     self.keyed, "4.3.2", self.spec, 0.)

    def reject(self, row, **changes):
        for name, value in changes.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.check(dict(row, **{name: value}))

    def test_strict_identity_budget_model_and_edited_ordinate(self):
        self.check(self.row)
        for field in self.row:
            with self.subTest(missing=field), self.assertRaises(ValueError):
                self.check({k: v for k, v in self.row.items() if k != field})
        self.reject(self.row, **{k: "0"*64 for k in self.hashes})
        self.reject(self.row, first=10., last=13, blender="4.4.0", scope="", schema="ark.keyed-sweep.v1",
                    reason="sampled", probes=True, intervals=4, max_probe_error_m=1.01e-5,
                    min_margin_m=.09, max_drift_m=.001, cuts=[10, 11, 12], tracks={}, reserve_m=1e-7,
                    witness={}, unresolved_interval=[10, 10.5], extra=True)
        for field, value in (("axis", True), ("axis", 2), ("angles_rad", [0., 0., .1, 0.]),
                             ("angles_rad", [0., True, 0., 0.]), ("angles_rad", [0., 0., 0.]),
                             ("length_m", math.nan), ("length_m", 0.)):
            tracks = copy.deepcopy(self.row["tracks"])
            tracks["Body"][field] = value
            self.reject(self.row, tracks=tracks)

    def test_no_skipped_cuts_or_union_of_contacts_at_handoff(self):
        for i, field, value in ((0, 0, 10.125), (1, 1, 10.4), (2, 2, ["Left", "Right"]),
                                (3, 2, ["Left"]), (0, 2, []), (0, 3, True), (0, 4, -1.), (2, 4, 0.)):
            leaves = copy.deepcopy(self.row["leaves"])
            leaves[i][field] = value
            self.reject(self.row, leaves=leaves)
        for edge in (10.125, 10.75):
            leaves = copy.deepcopy(self.row["leaves"])
            leaves[1][1] = leaves[2][0] = edge
            self.reject(self.row, leaves=leaves)
        for field, option in (("min_margin_m", .081), ("max_drift_m", .0019)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                with patch.dict(self.motion["support_options"], {field: option}):
                    self.check(self.row)
        for field, bad in (("margin_m", .02), ("max_drift_m", .003)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                with patch.dict(self.keyed["frames"][0], {field: bad}):
                    self.check(self.row)

    def test_replay_native_failure_instead_of_trusting_a_flag(self):
        witness = dict(frame=10.25, active_contacts=["Left"], com_m=[.2, 0., .5], margin_m=-.1,
                       max_drift_m=0., issues=["outside_margin"], observed=self.native(10.25, .2))
        fail = dict(self.row, status="FAIL", reason="native_support_violation", leaves=[],
                    min_margin_m=None, max_drift_m=None, witness=witness)
        self.check(fail)
        for field, value in (("issues", []), ("com_m", [0., 0., 0.]), ("active_contacts", ["Right"]),
                             ("margin_m", -.2), ("frame", 10.375), ("observed", self.native(10.25)),
                             ("max_drift_m", False)):
            self.reject(fail, witness=dict(witness, **{field: value}))
        self.reject(fail, witness=None, leaves=self.row["leaves"], min_margin_m=.1, status="PASS",
                    unresolved_interval=[10, 10.5])

    def test_inconsistent_local_bound_is_not_hidden_by_a_conservative_global_extremum(self):
        leaves = copy.deepcopy(self.row["leaves"])
        leaves[0][3] = .2
        self.reject(self.row, leaves=leaves)
        with patch.dict(self.keyed["frames"][1], {"max_drift_m": .0015}), self.assertRaises(ValueError):
            self.check(self.row)
        # At the switch the ending foot could have more drift than the incoming one.
        leaves[0][3] = .09
        leaves[-1][4] = .0001
        with patch.dict(self.keyed["frames"][2], {"max_drift_m": .0005}):
            self.check(dict(self.row, leaves=leaves))

    def test_region_angle_history_and_support_model_must_agree_at_every_key(self):
        rigid = dict(bones=["Torso", "Body"], angles_rad=[[0., 0.] for _ in self.cuts])
        args = (self.row, self.hashes, self.motion, self.cuts, self.frames, self.keyed, "4.3.2",
                self.spec, 0., rigid)
        repair_support.check_receipt(*args)
        rigid["angles_rad"][1][1] = .2
        with self.assertRaises(ValueError):
            repair_support.check_receipt(*args)

    def test_check_support_reads_fresh_worker_and_rechecks_saved_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            blend, receipt = Path(folder) / "test.blend", Path(folder) / "test.json"
            blend.write_bytes(b"original")
            hashes = dict(self.hashes, blend_sha256=repair_key.digest(blend))
            measurement = repair_key.Measurement(dict(frames=self.frames), {"blender": "4.3.2"}, {}, {}, "")
            controls = ["--spec", "spec.json", "--motion-profile", "motion.json", "--surface-profile", "skin.json"]
            actual = dict(self.row, **hashes)

            def fake_worker(*cmd):
                self.assertEqual(cmd, ("Blender", "blender_support_sweep.py", "--blend", blend,
                                       *controls, "--report", receipt))
                receipt.write_bytes(repair_key.encode(actual))
                if altered:
                    blend.write_bytes(b"unexpected")

            args = ("Blender", blend, controls, receipt, hashes, measurement, self.spec, 0., self.motion,
                    self.cuts, dict(keyed_support=self.keyed))
            with patch.object(repair_key, "blender", side_effect=fake_worker):
                altered = False
                self.assertEqual(repair_key.check_support(*args), actual)
                altered = True
                with self.assertRaisesRegex(ValueError, "scene changed"):
                    repair_key.check_support(*args)

    def test_unsupported_and_unresolved_are_not_certificates(self):
        unknown = dict(self.row, status="UNKNOWN", reason="time_budget", leaves=[],
                       min_margin_m=None, max_drift_m=None, unresolved_interval=[10, 10.5])
        self.check(unknown)
        self.reject(unknown, witness={}, min_margin_m=.02, unresolved_interval=[10, 11], status="PASS")
        unsupported = dict(unknown, probes=0, intervals=0, reason="unsupported", max_probe_error_m=None,
                           tracks=None, unresolved_interval=None)
        self.check(unsupported)
        self.reject(unsupported, probes=2, witness={}, status="PASS", intervals=1)


class DispatchTests(unittest.TestCase):
    def test_modes_are_exclusive_and_a_missing_schedule_never_downgrades(self):
        examples = Path(__file__).resolve().parent / "examples"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src, out, report = root / "src.blend", root / "out.blend", root / "result.json"
            src.write_bytes(b"not a scene")
            args = ["--require-support-sweep", "--blend", str(src), "--report", str(report),
                    "--out", str(out), "--spec", str(examples / "repair_spec.json"),
                    "--motion-profile", str(examples / "repair_motion.json"),
                    "--surface-profile", str(examples / "repair_surface.json")]
            for flag in ("--require-rigid-sweep", "--require-keyed-sweep"):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    repair_key.main([*args, flag])
            failure = ({"cuts": [10, 11, 12]}, None, "keyed_profile_budget", None)
            with patch.object(repair_key, "discover_keys", return_value=failure), \
                    patch.object(repair_key, "blender") as worker, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(repair_key.main(args), 1)
            worker.assert_not_called()
            self.assertFalse(out.exists())
            receipt = json.loads(report.read_bytes())
            self.assertEqual(receipt["schema"], "ark.motion-repair.support.v1")
            self.assertEqual(receipt["status"], "UNKNOWN")
            self.assertIs(receipt["coverage"]["support_sweep_required"], True)
            self.assertIs(receipt["coverage"]["keyed_sweep_required"], True)


if __name__ == "__main__":
    unittest.main()
