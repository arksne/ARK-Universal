"""End-to-end controls for the portable motion audit (no Blender needed)."""
import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from . import run
else:
    import run


HERE = Path(__file__).resolve().parent
CLEAR = HERE / "examples" / "corrected.json"
CROSSING = HERE / "examples" / "crossing.json"


def example(path=CLEAR):
    return json.loads(path.read_bytes())


class TestAudit(unittest.TestCase):
    def test_between_frame_collision_has_a_bounded_hint_not_an_edit(self):
        clip = example(CROSSING)
        original = copy.deepcopy(clip)
        report = run.analyze(clip)
        self.assertEqual(clip, original)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["support"]["status"], "PASS")
        self.assertEqual(report["support"]["total_kg"], 60)
        self.assertAlmostEqual(report["support"]["frames"][0]["com_m"][0], -.04)
        self.assertEqual(report["collision"]["status"], "FAIL")
        finding = report["collision"]["findings"][0]
        self.assertEqual(set(finding["pair"]), {"Arm", "Body"})
        self.assertLess(2, finding["frame"])
        self.assertLess(finding["frame"], 3)
        self.assertGreater(finding["penetration_m"], .1)
        hint = report["hints"][0]
        self.assertEqual(hint["bone"], "Arm")
        self.assertAlmostEqual(math.hypot(*hint["delta_m"]), .05)
        self.assertGreater(hint["delta_m"][1], 0.)
        self.assertNotIn("correction", finding)
        self.assertIsNone(report["comparison"])

    def test_declared_locks_suppress_motion_suggestions_even_without_baseline(self):
        for key, locks in (("locked_frames", [2]), ("locked_bones", ["Arm", "Body"])):
            with self.subTest(key=key):
                report = run.analyze(dict(example(CROSSING), **{key: locks}))
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(report["hints"], [])

    def test_hint_uses_opposite_normal_when_only_the_second_bone_can_move(self):
        source = dict(example(CROSSING), locked_bones=["Arm"])
        report = run.analyze(source)
        hint, = report["hints"]
        self.assertEqual(hint["bone"], "Body")
        self.assertAlmostEqual(hint["delta_m"][1], -.05)

    def test_partial_coverage_is_visible_even_on_pass(self):
        clip = example()
        for row in clip["frames"]:
            row["bones"]["Extra"] = copy.deepcopy(row["bones"]["Body"])
        report = run.analyze(clip)
        self.assertEqual(report["status"], "PASS")
        for check in ("support", "collision"):
            self.assertEqual(report[check]["ignored_bones"], ["Extra"])

    def test_weight_not_raw_bone_count_and_drift_reject_an_otherwise_clear_path(self):
        clip = example()
        clip["mass_segments"][1]["kg"] = 54
        clip["frames"][1]["contacts"]["sole"][2][2] += .01
        result = run.analyze(clip)
        self.assertEqual(result["collision"]["status"], "PASS")
        self.assertEqual(result["status"], "FAIL")
        self.assertAlmostEqual(result["support"]["frames"][1]["margin_m"], -.05)
        self.assertAlmostEqual(result["support"]["max_drift_m"], .01)
        self.assertIn("contact_drift", result["support"]["frames"][1]["issues"])
        self.assertEqual({h["frame"] for h in result["hints"]}, {2, 3})
        for hint in result["hints"]:
            self.assertLessEqual(math.hypot(*hint["delta_m"]), .050000001)

    def test_missing_evidence_is_not_a_pass_and_does_not_hide_failures(self):
        empty = example()
        empty["contacts"] = []
        for f in empty["frames"]:
            f["contacts"] = {}
        self.assertEqual(run.analyze(empty)["status"], "UNKNOWN")
        excluded = dict(example(), allowed_pairs=[["Arm", "Body"]])
        self.assertEqual(run.analyze(excluded)["status"], "UNKNOWN")
        excluded["mass_segments"][1]["kg"] = 54
        self.assertEqual(run.analyze(excluded)["status"], "FAIL")
        other = example()
        other["collision_options"]["interpolation"] = "cubic"
        self.assertEqual(run.analyze(other)["status"], "UNKNOWN")

    def test_strict_schema_no_defaults_for_units_keys_or_interpolation(self):
        clip = example()
        for name, value in (
            ("schema", "v2"), ("units", "cm"), ("fps", True), ("fps", 0),
            ("fps", math.inf), ("frames", clip["frames"][:1]), ("allow_pairs", []),
            ("locked_frames", [True]), ("locked_frames", [9]), ("locked_frames", [2, 2]),
            ("locked_bones", ["unknown"]), ("locked_bones", ["Arm", "Arm"]),
            ("support_options", {"max_drift": 10}), ("collision_options", {}),
            ("collision_options", {"interpolation": "linear_world_endpoints", "clearance": 1}),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                run.analyze(dict(clip, **{name: value}))
        for bad in (False, math.nan, 1e5):
            clip = example()
            for f in clip["frames"]:
                f["bones"]["Other"] = {"head": [0, 0, 0], "tail": [bad, 1, 0]}
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                run.analyze(clip)


class TestCommand(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / "source data.json"
        self.out = self.folder / "report data.json"

    def invoke(self, source, code, baseline=None, out=None):
        cmd = [sys.executable, "-B", str(HERE / "run.py"), "--input", str(source),
               "--report", str(out or self.out)]
        if baseline:
            cmd.extend(["--baseline", str(baseline)])
        result = subprocess.run(cmd, cwd=self.folder, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        if code != 2:
            report = json.loads((out or self.out).read_bytes())
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["status"], report["status"])
            self.assertEqual(receipt["report_sha256"],
                             hashlib.sha256((out or self.out).read_bytes()).hexdigest())
            return report

    def test_verified_replay_binds_both_inputs_and_never_overwrites(self):
        report = self.invoke(CLEAR, 0, CROSSING)
        self.assertEqual(report["schema"], "ark.motion-physics-report.v1")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["input_sha256"], hashlib.sha256(CLEAR.read_bytes()).hexdigest())
        diff = report["comparison"]
        self.assertEqual(diff["baseline_sha256"], hashlib.sha256(CROSSING.read_bytes()).hexdigest())
        self.assertEqual(diff["baseline_status"], "FAIL")
        self.assertEqual(diff["status"], "PASS")
        self.assertEqual(diff["violations"], [])
        self.assertEqual(diff["locked_bone_samples"], 4)
        self.assertEqual(diff["locked_frame_samples"], 2)
        self.assertEqual(diff["contact_anchor_samples"], 1)
        self.assertEqual(diff["changed_contact_samples"], 0)
        self.assertEqual(report["hints"], [])
        second = self.folder / "second.json"
        self.invoke(CLEAR, 0, CROSSING, second)
        self.assertEqual(self.out.read_bytes(), second.read_bytes())
        self.invoke(CROSSING, 2)
        self.assertEqual(self.out.read_bytes(), second.read_bytes())

    def test_clearing_geometry_by_moving_a_lock_or_anchor_is_not_a_pass(self):
        for variant in ("bone", "frame", "anchor"):
            clip = example()
            if variant == "bone":
                clip["frames"][2]["bones"]["Body"]["tail"][0] += .001
            elif variant == "frame":
                clip["frames"][0]["bones"]["Arm"]["tail"][0] += .001
            else:
                for f in clip["frames"]:
                    f["contacts"]["sole"][0][0] += .001
            with self.subTest(variant=variant):
                self.source.write_text(json.dumps(clip), encoding="utf-8")
                report = self.invoke(self.source, 1, CROSSING, self.folder / (variant + ".json"))
                self.assertEqual(report["support"]["status"], "PASS")
                self.assertEqual(report["collision"]["status"], "PASS")
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(report["comparison"]["status"], "FAIL")
                self.assertTrue(report["comparison"]["violations"])

    def test_invalid_or_noncomparable_inputs_leave_no_report(self):
        for raw in (b"[]", b"{", b"\xff", b'{"units":"m","units":"cm"}',
                    CLEAR.read_bytes().replace(b'"fps": 24', b'"fps": NaN'),
                    CLEAR.read_bytes().replace(b'"fps": 24', b'"fps": 24, "fps": 24'),
                    json.dumps(dict(example(), locked_frames=[])).encode(),
                    json.dumps(dict(example(), allowed_pairs=[["Arm", "Body"]])).encode()):
            self.source.write_bytes(raw)
            self.invoke(self.source, 2, CROSSING)
            self.assertFalse(self.out.exists())
            self.assertEqual(self.source.read_bytes(), raw)

    def test_oversized_document_rejected_before_evaluation(self):
        with self.source.open("xb") as stream:
            stream.write(CLEAR.read_bytes())
            # Even a syntactically valid clip must respect the byte limit.
            stream.write(b" " * (run.MAX_BYTES + 1 - stream.tell()))
        self.invoke(self.source, 2)
        self.assertFalse(self.out.exists())

    def test_unknown_is_a_nonzero_measured_report_not_an_input_error(self):
        self.source.write_text(json.dumps(dict(example(), allowed_pairs=[["Arm", "Body"]])),
                               encoding="utf-8")
        self.assertEqual(self.invoke(self.source, 1)["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
