"""Portable runner transcripts for the read-only Blender support CLI."""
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
    from . import run_support, test_support_audit
else:
    import run_support
    import test_support_audit


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="support audit ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.blend = root / "Balance take.blend"
        self.profile = root / "опора.json"
        self.report = root / "report.json"
        self.blend.write_bytes(b"portable control, not a Blender scene")
        motion = test_support_audit.profile()
        motion["mass_segments"][0]["fraction"] = 0.
        self.profile.write_text(json.dumps(motion), encoding="utf-8")
        self.args = ["--blend", str(self.blend), "--motion-profile", str(self.profile),
                     "--report", str(self.report), "--blender", str(root / "Blender app.exe")]

    def receipt(self):
        roots = {name: dict(basis=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]],
                            centres=[[0.,0.,0.] for _ in range(3)],
                            length=1., axis=0, angles=[0.,0.,0.]) for name in ("Body", "Foot")}
        return dict(schema="ark.support-native.v1", blend_sha256=digest(self.blend),
                    motion_profile_sha256=digest(self.profile), scene="Simple", armature="Balance Rig",
                    blender="4.3.2", action="Take", fps=24, first=1, last=3, gravity_m_s2=[0.,0.,-9.81],
                    channels=[['pose.bones["Body"].location', 0, [1., 2., 3.]]], cuts=[1,2,3],
                    roots=roots, model_reason=None, adaptive=[1,2,3],
                    frames=[test_support_audit.native(t) for t in (1, 1.5, 2, 2.5, 3)])

    def invoke(self, first, expected=2, effect=None, launches=None):
        original = (digest(self.blend), digest(self.profile))
        staged = []

        def fake(cmd, **options):
            self.assertTrue(options["check"])
            self.assertFalse(options.get("shell"))
            self.assertEqual(options["timeout"], 180)
            self.assertEqual(cmd[:9], [self.args[-1], "-b", "--factory-startup", "--disable-autoexec",
                                      "-t", "1", "--python-exit-code", "1", "-P"])
            self.assertEqual(Path(cmd[9]).name, "blender_support_audit.py")
            self.assertEqual(cmd[10:16], ["--", "--blend", str(self.blend),
                                         "--motion-profile", str(self.profile), "--report"])
            receipt = copy.deepcopy(first)
            target = Path(cmd[16])
            self.assertNotEqual(target, self.report)
            self.assertNotIn(target, staged)
            self.assertFalse(target.exists())
            staged.append(target)
            if len(staged) == 2:
                self.assertEqual(cmd[17], "--times")
                self.assertEqual(json.loads(Path(cmd[18]).read_bytes()), [r["frame"] for r in first["frames"]])
                receipt["adaptive"] = []
            else:
                self.assertEqual(len(cmd), 17)
            if effect:
                effect(len(staged), receipt)
            if receipt is not None:
                value = receipt if isinstance(receipt, str) else json.dumps(receipt)
                target.write_text(value, encoding="utf-8")

        output, errors = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "run", side_effect=fake) as proc, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            self.assertEqual(run_support.main(self.args), expected, errors.getvalue())
        if launches is not None:
            self.assertEqual(proc.call_count, launches)
        self.assertTrue(all(not p.exists() for p in staged))
        if expected == 2:
            self.assertEqual(output.getvalue(), "")
            self.assertTrue(errors.getvalue())
            return
        self.assertEqual(proc.call_count, 2)
        result, summary = json.loads(self.report.read_bytes()), json.loads(output.getvalue())
        self.assertEqual(original, (digest(self.blend), digest(self.profile)))
        self.assertEqual(original, (result["blend_sha256"], result["motion_profile_sha256"]))
        self.assertEqual(result["schema"], "ark.support-audit.v1")
        self.assertEqual(result["status"], summary["status"])
        self.assertEqual(result["reason"], summary["reason"])
        self.assertEqual(summary["report_sha256"], digest(self.report))
        self.assertTrue(result["rechecked"])
        self.assertEqual(result["witness"], result["timeline"]["witness"])
        return result

    def test_pass_uses_only_support_model_and_independent_observations(self):
        result = self.invoke(self.receipt(), expected=0)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["timeline"]["status"], "CLEAR_AT_SAMPLES")
        self.assertEqual(result["sweep"]["probes"], 3)
        self.assertAlmostEqual(result["sweep"]["min_margin_m"], .1-2e-5)
        self.assertEqual(result["coverage"]["collision"], "NOT_TESTED")
        self.assertEqual(result["coverage"]["locks"], "NOT_TESTED")
        self.assertEqual(result["observations"], self.receipt()["frames"])
        limits = result["coverage"]["sweep_options"]
        self.assertEqual(limits, {"max_depth":12, "max_probes":1025, "reserve_m":2e-5})

    def test_no_model_still_measures_known_violation_without_a_repair(self):
        row = dict(self.receipt(), model_reason="unmodeled", roots=None, adaptive=[])
        row["frames"][1] = test_support_audit.native(1.5, .25)
        result = self.invoke(row, expected=1)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["witness"]["observed"], row["frames"][1])
        self.assertAlmostEqual(result["witness"]["margin_m"], -.15)
        self.assertIsNone(result["sweep"])

    def test_no_model_is_not_sampled_approval(self):
        row = dict(self.receipt(), model_reason="unsupported parent", roots=None, adaptive=[])
        result = self.invoke(row, expected=1)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertIsNone(result["witness"])

    def test_unvisited_midpoint_disagreement_prevents_proof(self):
        row = self.receipt()
        row["frames"][1] = test_support_audit.native(1.5, .005)
        result = self.invoke(row, expected=1)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(result["reason"], "model_disagreement")
        self.assertEqual(result["sweep"]["leaves"], [])

    def test_chronological_violation_beats_later_adaptive_hit(self):
        row = self.receipt()
        row["roots"]["Body"]["centres"] = [[x,0,0] for x in (0., .20, 0.)]
        row["frames"] = [test_support_audit.native(t, .2*(1-abs(t-2))) for t in (1,1.5,2,2.5,3)]
        row["adaptive"] = [1,2]
        result = self.invoke(row, expected=1)
        self.assertEqual(result["witness"]["frame"], 1.5)
        self.assertEqual(result["sweep"]["witness"]["frame"], 2)
        self.assertEqual(result["status"], "FAIL")

    def test_no_overwrite_even_after_successful_replay(self):
        def raced(i, row):
            if i == 2:
                self.report.write_bytes(b"existing")
        self.invoke(self.receipt(), effect=raced, launches=2)
        self.assertEqual(self.report.read_bytes(), b"existing")
        self.invoke(self.receipt(), launches=0)
        self.assertEqual(self.report.read_bytes(), b"existing")

    def test_malformed_profile_refuses_before_blender(self):
        for value in ("{", '{"bad":true, "bad":true}', '{"kg":NaN}', '{"mass_segments":[]}'):
            with self.subTest(profile=value):
                self.profile.write_text(value, encoding="utf-8")
                self.invoke(None, launches=0)
                self.assertFalse(self.report.exists())

    def test_scheduling_and_provenance_corruption_rejects(self):
        for mutate in (lambda r: r.update(schema="unknown"), lambda r: r.update(scene=""),
                       lambda r: r.update(blend_sha256="0"*64), lambda r: r.update(motion_profile_sha256="0"*64),
                       lambda r: r.update(fps=True), lambda r: r.update(first=True), lambda r: r.update(action=None),
                       lambda r: r.update(status="PASS"), lambda r: r.update(gravity_m_s2=[False,0,-9]),
                       lambda r: r.update(cuts=[1,3]), lambda r: r.update(adaptive=[1,3]),
                       lambda r: r["channels"][0][2].insert(1, 1.25), lambda r: r["frames"].pop(1),
                       lambda r: r["frames"].reverse(), lambda r: r["frames"][0].update(frame=True),
                       lambda r: r["frames"][0]["bones"]["Body"]["tail"].__setitem__(1, True),
                       lambda r: r["roots"].pop("Foot"), lambda r: r["roots"]["Body"].update(axis=True),
                       lambda r: r["roots"]["Foot"]["basis"][0].__setitem__(0,-1),
                       lambda r: r["roots"]["Body"].update(angles=[0.,0.]),
                       lambda r: r["roots"]["Body"].update(centres=[[0.,0.,12.]]*3)):
            with self.subTest(case=mutate):
                data = self.receipt()
                mutate(data)
                self.invoke(data)
                self.assertFalse(self.report.exists())

    def test_integer_resampling_cannot_fake_synchronized_bone_channels(self):
        for mutate in (lambda r: r["channels"][0][2].pop(1),
                       lambda r: r["channels"][0].__setitem__(1, 3),
                       lambda r: r["roots"]["Foot"].update(axis=1),
                       lambda r: r["roots"]["Foot"]["angles"].__setitem__(1, .25),
                       lambda r: r["roots"]["Body"]["centres"][1].__setitem__(1, .1)):
            row = self.receipt()
            mutate(row)
            self.invoke(row)
            self.assertFalse(self.report.exists())

    def test_second_load_must_observe_same_scene_schedule_and_every_pose(self):
        for mutate in (lambda r: r.update(armature="other"), lambda r: r.update(action="Other"),
                       lambda r: r.update(blend_sha256="f"*64), lambda r: r.update(fps=30),
                       lambda r: r.update(adaptive=[1,2]), lambda r: r["frames"].pop(2),
                       lambda r: r["frames"][2]["contacts"]["L"][0].__setitem__(0, .03),
                       lambda r: r["frames"][1].update(frame=1.51),
                       lambda r: r["roots"]["Foot"].update(length=2.)):
            with self.subTest(case=mutate):
                self.invoke(self.receipt(), effect=lambda i, row: mutate(row) if i == 2 else None, launches=2)
                self.assertFalse(self.report.exists())

    def test_no_result_after_worker_or_input_failure(self):
        for value in (None, "null", "{", '{"result":1,"result":1}'):
            self.invoke(value, launches=1)
            self.assertFalse(self.report.exists())

        def timeout(i, row):
            raise subprocess.TimeoutExpired("blender", 180)
        self.invoke(self.receipt(), effect=timeout, launches=1)
        for path in (self.profile, self.blend):
            self.invoke(self.receipt(), effect=lambda i, row: path.write_bytes(path.read_bytes()+b" ") if i == 2 else None)
            self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()
