"""Portable I/O and evidence tests; real deformation is in blender_repair_smoke.py."""
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import repair_key as repair
    from .test_run_surface import sample
else:
    import repair_key as repair
    from test_run_surface import sample


EXAMPLES = Path(__file__).resolve().parent / "examples"


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="repair check ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.original = root / "before.blend"
        self.original.write_bytes(b"not a scene")
        self.out, self.report = root / "after.blend", root / "result.json"
        self.spec = root / "edit.json"
        self.spec.write_bytes((EXAMPLES / "repair_spec.json").read_bytes())
        self.args = ["--blend", str(self.original), "--spec", str(self.spec),
                     "--motion-profile", str(EXAMPLES / "repair_motion.json"),
                     "--surface-profile", str(EXAMPLES / "repair_surface.json"),
                     "--out", str(self.out), "--report", str(self.report), "--blender", "Blender App.exe"]

    def invoke_error(self, expected_launches):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 180)) as worker, \
                contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(repair.main(self.args), 2)
        self.assertEqual(worker.call_count, expected_launches)
        self.assertFalse(stdout.getvalue())
        self.assertEqual(self.original.read_bytes(), b"not a scene")
        return worker.call_args

    def test_existing_outputs_and_locked_plan_fail_before_blender(self):
        for target in (self.out, self.report):
            target.write_bytes(b"keep")
            self.invoke_error(0)
            self.assertEqual(target.read_bytes(), b"keep")
            target.unlink()
        spec = json.loads(self.spec.read_bytes())
        self.spec.write_text(json.dumps({**spec, "lock_frames": [10, 11, 12]}), encoding="utf-8")
        self.invoke_error(0)
        self.spec.write_text('{"frame": 11, "frame": 12}', encoding="utf-8")
        self.invoke_error(0)
        self.assertFalse(self.report.exists() or self.out.exists())

    def test_timeout_stages_nothing_and_no_implicit_scene_open(self):
        args, kwargs = self.invoke_error(1)
        command = list(map(str, args[0]))
        self.assertEqual(command[:9], ["Blender App.exe", "-b", "--factory-startup", "--disable-autoexec",
                                        "-t", "1", "--python-exit-code", "1", "-P"])
        self.assertEqual(command[10], "--")
        for flag in ("--motion-profile", "--surface-profile"):
            self.assertEqual(Path(command[command.index(flag) + 1]).resolve(),
                             Path(self.args[self.args.index(flag) + 1]).resolve())
        self.assertNotIn(str(self.out), command)
        self.assertNotIn(str(self.report), command)
        self.assertTrue(kwargs["check"])
        self.assertLessEqual(kwargs["timeout"], 180)
        self.assertFalse(kwargs.get("shell"))
        self.assertFalse(self.out.exists() or self.report.exists())

    def test_sweep_flag_keeps_existing_startup_guards(self):
        self.args.append("--require-rigid-sweep")
        self.invoke_error(1)
        self.assertFalse(self.report.exists() or self.out.exists())

    def test_publish_exact_bytes_no_replace_and_rollback_on_late_collision(self):
        staged = self.original.parent / "verified.blend"
        staged.write_bytes(b"verified copy")
        digest = repair.digest(staged)
        self.report.write_bytes(b"late")
        with self.assertRaises(FileExistsError):
            repair.publish(self.report, self.out, b"{}", staged, digest)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.report.read_bytes(), b"late")
        self.report.unlink()
        self.out.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            repair.publish(self.report, self.out, b"{}", staged, digest)
        self.assertEqual(self.out.read_bytes(), b"keep")
        self.assertFalse(self.report.exists())
        self.out.unlink()
        with self.assertRaises(ValueError):
            repair.publish(self.report, self.out, b"{}", staged, "0" * 64)
        self.assertFalse(self.report.exists() or self.out.exists())
        repair.publish(self.report, self.out, b"{}", staged, digest)
        self.assertEqual(self.out.read_bytes(), staged.read_bytes())
        self.assertEqual(self.report.read_bytes(), b"{}")

    def test_candidate_identity_cannot_be_reused_across_trials(self):
        before = dict(source_sha256="1"*64, spec_sha256="2"*64, original_value=0., key_count=6,
                      unchanged_sha256="3"*64, locked_geometry_sha256="4"*64,
                      locked_frames_checked=[10, 12])
        choice = dict(index=1, value=.125, delta=.125)
        sha = "5"*64
        edited = dict(before, candidate_sha256=sha, index=1, value=.125, changed_keys=1, unchanged_keys=5)
        repair.check_edit(before, edited, choice, sha)
        for field, bad in (("index", True), ("index", 0), ("value", -.125), ("candidate_sha256", "c"*64),
                           ("source_sha256", "a"*64), ("spec_sha256", "d"*64), ("changed_keys", True),
                           ("unchanged_keys", 4), ("unchanged_sha256", "e"*64), ("key_count", 7),
                           ("locked_geometry_sha256", "0"*64), ("locked_frames_checked", [10])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                repair.check_edit(before, {**edited, field: bad}, choice, sha)

    def test_motion_receipt_requires_every_probe_and_original_hash(self):
        clip = {"fps": 24, "frames": [{"frame": i} for i in (10, 11, 12)],
                "collision_options": {"interpolation": "linear_world_endpoints"}}
        hashes = dict(blend_sha256="b" * 64, motion_profile_sha256="d" * 64)
        probe = [{"frame": f + t, "error_m": 0.} for f in (10, 11) for t in (.25, .5, .75)]
        source = dict(interpolation="linear_world_endpoints", first=10, last=12, fps=24,
                      clip_sha256="a" * 64, blend_sha256="b" * 64, spec_sha256="d" * 64,
                      probes=probe, max_chord_error_m=0., chord_limit_m=1e-5,
                      midpoints=[{"frame": 10.5}, {"frame": 11.5}])
        repair.check_motion(clip, "a" * 64, source, hashes)
        for field, bad in (("blend_sha256", "e"*64), ("clip_sha256", "f"*64), ("spec_sha256", "0"*64),
                           ("midpoints", []), ("probes", probe[:-1]), ("probes", list(reversed(probe))),
                           ("max_chord_error_m", .001), ("last", 13), ("fps", 30),
                           ("interpolation", "nonlinear_blender_subframes")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                repair.check_motion(clip, "a" * 64, {**source, field: bad}, hashes)

    def test_half_frame_contact_and_locked_bone_changes_are_blockers(self):
        def row(frame):
            return {"frame": frame, "contacts": {"sole": [[0., 0., 0.]]},
                    "bones": {"Torso": {"head": [0., 0., .9], "tail": [0., 0., 1.5]}}}
        clip = {"locked_bones": ["Torso"], "frames": [row(10), row(11), row(12)]}
        source = dict(scene="Test", blender="4.3.2", armature="Rig", fps=24, gravity_m_s2=[0, 0, -9.81],
                      midpoints=[row(10.5), row(11.5)])
        skin = {"samples": [dict(frame=f, evaluated_frame=f, topology_sha256=["a"*64, "b"*64],
                                  geometry_sha256=["c"*64, "d"*64]) for f in (10, 11, 12)]}
        base = repair.Measurement(clip, source, {}, skin, "f"*64)
        edit = dict(changed_keys=1, unchanged_keys=5, key_count=6)
        def check(after):
            return repair.invariants(base, after, {"lock_frames": [10, 12]}, edit)

        self.assertTrue(all(check(copy.deepcopy(base)).values()))
        changed = copy.deepcopy(base)
        changed.source["midpoints"][0]["contacts"]["sole"][0][0] = .0001
        self.assertFalse(check(changed)["contacts_ok"])
        changed = copy.deepcopy(base)
        changed.source["midpoints"][1]["bones"]["Torso"]["head"][2] += .0001
        self.assertFalse(check(changed)["locks_ok"])

    def test_supplements_fill_each_sixty_fourth_without_replacing_operator_times(self):
        skin = json.loads((EXAMPLES / "repair_surface.json").read_bytes())
        for first, intervals, extras in ((10, 2, []), (10, 2, [10.421875, 11.578125]),
                                         (-8, 3, [-7.987, -6.989])):
            frames = sorted([first + j / 16 for j in range(intervals * 16 + 1)] + extras)
            profiles = repair.supplement_profiles(dict(skin, frames=frames))
            self.assertEqual(len(profiles), intervals)
            times = [f for p in profiles for f in p["frames"]]
            self.assertEqual(times, sorted(set(times) - set(frames)))
            self.assertEqual(sorted(times + frames),
                             sorted({first + j/64 for j in range(intervals*64 + 1)} | set(extras)))
            self.assertTrue(all(1 <= len(p["frames"]) <= 48 and p["regions"] == skin["regions"] for p in profiles))

    def test_supplements_require_every_pass_and_same_target_bytes(self):
        skin = json.loads((EXAMPLES / "repair_surface.json").read_bytes())
        groups = repair.prepare_supplements(skin, self.original.parent)
        primary = dict(schema="ark.surface.report.v1", scene="Test", blender="4.3.2", fps=24,
                       scope=repair.run_surface.blender_surface.SCOPE, blend_sha256=repair.digest(self.original),
                       regions=skin["regions"], samples=[sample(10, "PASS")])

        def read(exe, scene, spec):
            profile, sha = repair.run.read_input(spec)
            times = profile["frames"]
            rows = [sample(frame, status if frame == times[0] else "PASS") for frame in times]
            return dict(primary, samples=rows, status=status, profile_sha256=sha)

        with patch.object(repair.run_surface, "measure", side_effect=read):
            for status in ("PASS", "FAIL", "UNKNOWN"):
                receipts = repair.check_supplements("Blender", self.original, primary, groups)
                self.assertEqual(repair.supplements_pass(receipts, groups), status == "PASS")
                self.assertFalse(repair.supplements_pass(receipts[:-1], groups))
            with self.assertRaises(ValueError):
                repair.check_supplements("Blender", self.original, dict(primary, blend_sha256="9"*64), groups)

    def test_surface_coverage_topology_and_locks_are_not_status_only(self):
        samples = [{"frame": i, "evaluated_frame": i, "geometry_sha256": ["a"*64, "b"*64],
                    "topology_sha256": ["c"*64, "d"*64]} for i in (10, 10.5, 11, 11.5, 12)]
        locks = [10, 12]
        after = copy.deepcopy(samples)
        after[2]["geometry_sha256"][1] = "e"*64
        self.assertTrue(repair.same_surface_locks(samples, after, locks))
        for index, key in ((0, "geometry_sha256"), (-1, "geometry_sha256"),
                           (2, "topology_sha256"), (1, "evaluated_frame"), (3, "frame")):
            changed = copy.deepcopy(after)
            changed[index][key] = None
            self.assertFalse(repair.same_surface_locks(samples, changed, locks))
        self.assertFalse(repair.same_surface_locks(samples, after[:-1], locks))


if __name__ == "__main__":
    unittest.main()
