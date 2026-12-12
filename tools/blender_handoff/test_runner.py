"""Portable orchestration tests. The subprocess double does not measure Blender."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import run


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class HandoffRunnerTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name).resolve()
        self.output = self.work / "new handoff [1]"
        self.calls = []
        self.mutate = lambda stage: None
        self.demo = ["--demo", "--out", str(self.output)]

    def blender(self, cmd, **kwargs):
        self.assertFalse(kwargs.get("shell", False))
        self.assertTrue(kwargs["check"])
        self.assertGreater(kwargs["timeout"], 0)
        self.assertEqual(cmd[0], "blender")
        self.assertIn("--factory-startup", cmd[:cmd.index("-P")])
        self.assertIn("--disable-autoexec", cmd[:cmd.index("-P")])
        self.assertEqual(cmd[cmd.index("--python-exit-code") + 1], "1")
        stage = Path(cmd[cmd.index("-P") + 1]).stem
        self.calls.append(stage)
        args = cmd[cmd.index("--") + 1:]
        out = self.output
        if stage == "make_fixture":
            self.blend = Path(args[args.index("--blend") + 1])
            self.blend.write_bytes(b"fixture")
        elif stage == "export_skinned_glb":
            self.assertEqual(Path(args[args.index("--blend") + 1]), self.blend)
            self.assertIn("--mesh=Ribbon", args)
            self.assertIn("--armature=Rig", args)
            self.assertEqual(args[args.index("--frames") + 1:], ["1", "7", "13"])
            self.assertEqual(Path(args[args.index("--glb") + 1]), out / "asset.glb")
            self.assertEqual(Path(args[args.index("--source") + 1]), out / "source.json")
            (out / "asset.glb").write_bytes(b"example glb")
            source = {"schema": "ark.skinned-glb.v1", "frames": [1, 7, 13],
                      "blend_sha256": digest(self.blend), "glb_sha256": digest(out / "asset.glb")}
            (out / "source.json").write_text(json.dumps(source), encoding="utf-8")
        else:
            self.assertEqual(stage, "verify_skinned_glb")
            for flag, file in [("--glb", "asset.glb"), ("--source", "source.json"),
                               ("--report", "report.json")]:
                self.assertEqual(Path(args[args.index(flag) + 1]), out / file)
            report = {"schema": "ark.skinned-glb.verification.v1", "pass": True,
                      "frames": [1, 7, 13], "source_sha256": digest(out / "source.json"),
                      "blend_sha256": digest(self.blend), "glb_sha256": digest(out / "asset.glb")}
            (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
        self.mutate(stage)

    def invoke(self, args):
        stdout = io.StringIO()
        with patch.object(subprocess, "run", side_effect=self.blender), \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
            code = run.main(["--blender", "blender", *args])
        return code, stdout.getvalue()

    def test_demo_and_custom_use_separate_processes_and_bound_files(self):
        code, stdout = self.invoke(self.demo)
        self.assertEqual(code, 0)
        self.assertIs(json.loads(stdout)["pass"], True)
        self.assertEqual(self.calls, ["make_fixture", "export_skinned_glb", "verify_skinned_glb"])
        original = self.blend.read_bytes()
        self.calls.clear()
        self.output = self.work / "custom"
        code, _ = self.invoke(["--blend", str(self.blend), "--mesh", "Ribbon",
                               "--armature", "Rig", "--frames", "1", "7", "13",
                               "--out", str(self.output)])
        self.assertEqual(code, 0)
        self.assertEqual(self.calls, ["export_skinned_glb", "verify_skinned_glb"])
        self.assertEqual(self.blend.read_bytes(), original)

    def test_existing_directory_is_never_reused(self):
        self.output.mkdir()
        saved = self.output / "asset.glb"
        saved.write_bytes(b"prior work")
        self.assertNotEqual(self.invoke(self.demo)[0], 0)
        self.assertEqual(saved.read_bytes(), b"prior work")
        self.assertEqual(self.calls, [])

    def test_changed_and_missing_outputs_cannot_pass(self):
        for i, (stage, file) in enumerate([
                ("export_skinned_glb", "asset.glb"), ("export_skinned_glb", "fixture.blend"),
                ("verify_skinned_glb", "source.json"), ("verify_skinned_glb", "asset.glb"),
                ("verify_skinned_glb", "fixture.blend"), ("verify_skinned_glb", "report.json")]):
            with self.subTest(stage=stage, file=file):
                self.output = self.work / str(i)
                def alter(current):
                    if current == stage:
                        path = self.output / file
                        if file == "report.json":
                            path.unlink()
                        else:
                            path.write_bytes(path.read_bytes() + b" ")
                self.mutate = alter
                self.calls.clear()
                code, _ = self.invoke(["--demo", "--out", str(self.output)])
                self.assertNotEqual(code, 0)
                self.assertEqual(self.calls[-1], stage)

    def test_zero_exit_is_not_evidence(self):
        for i, update in enumerate([{"pass": False}, {"pass": 1}, {"pass": "true"},
                                    {"schema": "other"}, {"frames": [1, 6, 13]},
                                    {"source_sha256": "0" * 64}]):
            with self.subTest(update=update):
                self.output = self.work / str(i)
                def alter(stage):
                    if stage == "verify_skinned_glb":
                        path = self.output / "report.json"
                        data = json.loads(path.read_bytes())
                        path.write_text(json.dumps({**data, **update}), encoding="utf-8")
                self.mutate = alter
                self.assertNotEqual(self.invoke(["--demo", "--out", str(self.output)])[0], 0)

    def test_failed_export_stops_before_verification(self):
        def fail(stage):
            if stage == "export_skinned_glb":
                raise subprocess.CalledProcessError(1, "blender")
        self.mutate = fail
        self.assertNotEqual(self.invoke(self.demo)[0], 0)
        self.assertEqual(self.calls, ["make_fixture", "export_skinned_glb"])

    def test_timeout_does_not_publish_success(self):
        def timeout(stage):
            if stage == "verify_skinned_glb":
                raise subprocess.TimeoutExpired("blender", 300)
        self.mutate = timeout
        code, stdout = self.invoke(self.demo)
        self.assertNotEqual(code, 0)
        self.assertIs(json.loads(stdout)["pass"], False)

    def test_invalid_request_starts_nothing(self):
        for args in [["--demo", "--frames", "1", "7", "13"], ["--blend", "sample.blend"],
                     ["--blend", "sample.blend", "--mesh", "Ribbon", "--armature", "Rig",
                      "--frames", "1", "7", "7"]]:
            with self.assertRaises(SystemExit) as error:
                self.invoke(args + ["--out", str(self.output)])
            self.assertEqual(error.exception.code, 2)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.output.exists())
