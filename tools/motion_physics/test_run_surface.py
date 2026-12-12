"""Portable orchestration controls, not a Blender or skinning test."""
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import blender_surface, run_surface, surface
else:
    import blender_surface
    import run_surface
    import surface


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sample(frame, status):
    left = [[0, 0, 0], [4, 0, 0], [0, 4, 0]]
    right = {"PASS": [[x, y, 1] for x, y, _ in left], "UNKNOWN": left,
             "FAIL": [[1, .25, -1], [1, .25, 1], [1, 1.75, 1]]}[status]
    result = surface.audit_sample([left], [right])
    assert result["status"] == status
    return {
        "frame": frame, "evaluated_frame": frame, "surface": result,
        "face_indices": [3, 7] if status == "FAIL" else None,
        "witness_triangles_m": [left, right] if status == "FAIL" else None,
        "topology_sha256": ["a" * 64, "b" * 64], "geometry_sha256": ["0" * 64, "1" * 64],
        "bounds_m": [[[fn(v) for v in zip(*tri)] for fn in (min, max)] for tri in (left, right)],
    }


class SurfaceLauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="surface check ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.blend = root / "take 3.blend"
        self.profile = root / "check regions.json"
        self.report = root / "surface result.json"
        self.spec = {"schema": "ark.surface.profile.v1",
                     "regions": [{"object": "Torso"}, {"object": "Sleeve"}], "frames": [1, 1.5, 2]}
        self.blend.write_bytes(b"portable mock, not a Blender file")
        self.profile.write_text(json.dumps(self.spec), encoding="utf-8")
        self.args = ["--blend", str(self.blend), "--profile", str(self.profile),
                     "--report", str(self.report), "--blender", str(root / "Blender App.exe")]

    def receipt(self, status="PASS"):
        return {"schema": "ark.surface.report.v1", "blend_sha256": sha(self.blend),
                "profile_sha256": sha(self.profile), "blender": "4.3.2", "scene": "Mock",
                "scope": blender_surface.SCOPE, "fps": 24, "regions": self.spec["regions"],
                "samples": [sample(1, "PASS"), sample(1.5, status), sample(2, "PASS")],
                "status": status}

    def invoke(self, receipt, side_effect=None, expected=2, launched=True):
        def worker(cmd, **options):
            self.assertTrue(options["check"])
            self.assertLessEqual(options["timeout"], 180)
            self.assertFalse(options.get("shell"))
            args = list(map(str, cmd))
            self.assertEqual(args[:8], [self.args[-1], "-b", "--factory-startup", "--disable-autoexec",
                                        "-t", "1", "--python-exit-code", "1"])
            self.assertEqual(args[8], "-P")
            self.assertEqual(Path(args[9]).resolve(), Path(blender_surface.__file__).resolve())
            self.assertEqual(args[10:16], ["--", "--blend", str(self.blend),
                                           "--profile", str(self.profile), "--report"])
            staged = Path(args[16])
            self.assertFalse(staged.exists())
            self.assertNotEqual(staged, self.report)
            if receipt is not None:
                text = receipt if isinstance(receipt, str) else json.dumps(receipt)
                staged.write_text(text, encoding="utf-8")
            if side_effect:
                side_effect()
            return subprocess.CompletedProcess(cmd, 0)

        output = io.StringIO()
        with patch.object(subprocess, "run", side_effect=worker) as launch, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run_surface.main(self.args), expected)
        self.assertEqual(launch.call_count, int(launched))
        if expected == 2:
            self.assertEqual(output.getvalue(), "")
            return
        summary = json.loads(output.getvalue())
        self.assertEqual(summary["report_sha256"], sha(self.report))
        self.assertEqual(summary["status"], receipt["status"])
        self.assertEqual(summary["scope"], blender_surface.SCOPE)
        for status, key in (("FAIL", "failed_frames"), ("UNKNOWN", "unknown_frames")):
            self.assertEqual(summary[key], [s["frame"] for s in receipt["samples"]
                                            if s["surface"]["status"] == status])
        self.assertEqual(json.loads(self.report.read_bytes()), receipt)

    def test_pass_is_sampled_only(self):
        self.invoke(self.receipt(), expected=0)

    def test_failed_subframe_survives_unknown_elsewhere(self):
        receipt = self.receipt("FAIL")
        receipt["samples"][0] = sample(1, "UNKNOWN")
        self.invoke(receipt, expected=1)

    def test_unknown_is_not_success(self):
        self.invoke(self.receipt("UNKNOWN"), expected=1)

    def test_malformed_or_aliased_profile_never_launches(self):
        for content in ('{"schema":1,"schema":2}', '{"frames":[NaN]}',
                        json.dumps({**self.spec, "frames": [True]}),
                        json.dumps({**self.spec, "frames": [1.5, 1.5]}),
                        json.dumps({**self.spec, "regions": [{"object": "Suit"}] * 2})):
            with self.subTest(content=content):
                self.profile.write_text(content, encoding="utf-8")
                self.invoke(None, launched=False)
                self.assertFalse(self.report.exists())

    def test_no_overwrite_including_late_race(self):
        def reserve():
            self.report.write_bytes(b"other")
        self.invoke(self.receipt(), reserve)
        self.assertEqual(self.report.read_bytes(), b"other")
        self.invoke(None, launched=False)
        self.assertEqual(self.report.read_bytes(), b"other")

    def test_failure_or_changed_sources_never_publish(self):
        def timeout():
            raise subprocess.TimeoutExpired("blender", 180)

        def failed():
            raise subprocess.CalledProcessError(1, "blender")

        for effect in (timeout, failed, lambda: self.profile.write_bytes(self.profile.read_bytes() + b" "),
                       lambda: self.blend.write_bytes(b"replacement")):
            with self.subTest(effect=effect):
                self.invoke(self.receipt(), effect)
                self.assertFalse(self.report.exists())

    def test_worker_receipt_must_be_complete_bound_and_ordered(self):
        for corrupt in (lambda r: r.update(schema="other"), lambda r: r.update(scope="whole scene"),
                        lambda r: r.update(blend_sha256="0" * 64), lambda r: r.update(profile_sha256="1" * 64),
                        lambda r: r.update(status="PASS"), lambda r: r["regions"].reverse(),
                        lambda r: r["samples"].pop(), lambda r: r["samples"].reverse(),
                        lambda r: r["samples"][0].update(frame=True),
                        lambda r: r["samples"][1].update(evaluated_frame=1.51),
                        lambda r: r["samples"][1].update(geometry_sha256=[]),
                        lambda r: r["samples"][1]["topology_sha256"].reverse()):
            with self.subTest(corrupt=corrupt):
                receipt = self.receipt("UNKNOWN")
                corrupt(receipt)
                self.invoke(receipt)
                self.assertFalse(self.report.exists())
        for malformed in (None, "{", "null", '{"status":"FAIL","status":"PASS"}'):
            self.invoke(malformed)
            self.assertFalse(self.report.exists())

    def test_missing_metadata_or_unrequested_proxy_claims_never_pass(self):
        base = self.receipt()
        for corrupt in (lambda r: r.pop("blender"), lambda r: r.update(fps=True), lambda r: r.update(scene=""),
                        lambda r: r.update(proxy_status="PASS"), lambda r: r["samples"][0]["surface"].pop("tested_pairs"),
                        lambda r: r["samples"][0]["surface"].update(aabb_candidates=1),
                        lambda r: r["samples"][1]["surface"].update(triangle_counts=[2, 1]),
                        lambda r: r["samples"][0]["surface"].update(separating_axis=[0, 0, -1]),
                        lambda r: r["samples"][0].update(evaluated_frame=1.0000001)):
            with self.subTest(corrupt=corrupt):
                receipt = copy.deepcopy(base)
                corrupt(receipt)
                self.invoke(receipt)
                self.assertFalse(self.report.exists())

    def test_worker_must_provide_replayable_witness(self):
        for corrupt in (lambda s: s.update(face_indices=[True, 7]),
                        lambda s: s.update(witness_triangles_m=None),
                        lambda s: s["surface"].update(triangle_indices=[0, 1]),
                        lambda s: s["surface"].update(witness_m=[0., 0., 0.]),
                        lambda s: s["witness_triangles_m"][1][0].__setitem__(2, 1)):
            with self.subTest(corrupt=corrupt):
                receipt = self.receipt("FAIL")
                corrupt(receipt["samples"][1])
                self.invoke(receipt)
                self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()
