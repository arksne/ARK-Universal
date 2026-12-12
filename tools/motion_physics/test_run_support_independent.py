"""Saved-pair receipt, witness and replay gates, without invoking Blender."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import run_support, support_audit, support_timeline
    from .test_run_support import digest
    from .test_support_independent import channel, link, sparse
else:
    import run_support
    import support_audit
    import support_timeline
    from test_run_support import digest
    from test_support_independent import channel, link, sparse


D = 1/16384


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="independent support ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.blend = root / "locked take.blend"
        self.profile = root / "поза.json"
        self.report = root / "support report.json"
        self.blend.write_bytes(b"portable mock, not a Blender file")
        self.joints, self.motion, self.cuts, self.channels = sparse()
        self.near = [1.5-D, 1.5+D, 2.5-D, 2.5+D]

    def receipt(self):
        self.profile.write_text(json.dumps(self.motion), encoding="utf-8")
        fixed = support_audit.schedule(self.motion, self.channels)[1]
        frames = []
        for t in sorted(fixed+self.near):
            x = .0625 if abs(t-2.5) <= D else min((t-1)/24, (3-t)/8)
            y = .03125 if abs(t-1.5) <= D else min((t-1)/16, (3-t)/48)
            sole = copy.deepcopy(self.motion["contacts"][0]["markers_local_m"])
            frames.append(dict(frame=t, bones=dict(Body=dict(head=[x,y,0], tail=[x,1+y,0])),
                               contacts={"L":sole}))
        return copy.deepcopy(dict(schema="ark.support-native-independent.v1",
            blend_sha256=digest(self.blend), motion_profile_sha256=digest(self.profile),
            first=1, last=3, armature=self.motion["armature"], scene="Study", blender="4.3.2",
            action="Reach", fps=24, gravity_m_s2=[0,0,-9.81], channels=self.channels, cuts=self.cuts,
            model_reason=None, chains=self.joints, adaptive=self.cuts, near_key_times=self.near, frames=frames))

    def check(self, data, code, mutate=None):
        calls = []
        def fake(exe, script, *args):
            self.assertEqual(script, "blender_support_audit.py")
            self.assertEqual(args[:5], ("--blend", self.blend, "--motion-profile", self.profile, "--report"))
            self.assertEqual(args[6], "--independent-keys")
            row = copy.deepcopy(data)
            if calls:
                self.assertEqual(len(args), 9)
                self.assertEqual(args[7], "--times")
                self.assertEqual(json.loads(args[8].read_bytes()), [x["frame"] for x in row["frames"]])
                row["adaptive"] = []
                if mutate:
                    mutate(row)
            else:
                self.assertEqual(len(args), 7)
            calls.append(args[5])
            args[5].write_bytes(support_audit.encode(row))

        cli = ["--independent-keys", "--blend", str(self.blend), "--motion-profile", str(self.profile),
               "--report", str(self.report)]
        out, err = io.StringIO(), io.StringIO()
        with patch.object(run_support, "blender", side_effect=fake), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            self.assertEqual(run_support.main(cli), code, err.getvalue())
        self.assertTrue(calls and not any(p.exists() for p in calls))
        if code == 2:
            self.assertFalse(self.report.exists())
            self.assertTrue(err.getvalue())
            return
        self.assertEqual(len(calls), 2)
        r, summary = json.loads(self.report.read_bytes()), json.loads(out.getvalue())
        self.assertEqual(r["schema"], "ark.support-audit-independent.v1")
        self.assertEqual(digest(self.report), summary["report_sha256"])
        self.assertTrue(r["rechecked"])
        self.assertEqual(r["status"], summary["status"])
        self.assertEqual(r["chains"], data["chains"])
        self.assertEqual(r["observations"], data["frames"])
        return r

    def test_independent_replay_and_budget(self):
        r = self.check(self.receipt(), 0)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["near_key_times"], self.near)
        self.assertEqual(r["coverage"]["sweep_options"]["max_probes"], 1021)
        sources = {row["frame"]: row["source"] for row in r["timeline"]["frames"]}
        self.assertEqual([sources[t] for t in self.near], ["near_key_before", "near_key_after"]*2)
        self.assertEqual(sources[2], "integer")
        self.assertEqual(sources[2.5], "key")
        self.assertEqual(sources[2.75], "midpoint")
        self.assertEqual(len(r["sweep"]["phase_bounds"]), len(self.cuts)-1)
        self.assertLessEqual(r["sweep"]["max_additional_error_m"], 1e-12)
        self.assertNotIn("roots", r)
        self.assertEqual(r["coverage"]["collision"], "NOT_TESTED")

    def test_native_mismatch_at_nonadaptive_near_key_vetoes_pass(self):
        row = self.receipt()
        row["frames"][2]["bones"]["Body"]["tail"][2] += .0002
        result = self.check(row, 1)
        self.assertEqual((result["status"],result["reason"]), ("UNKNOWN","model_disagreement"))
        self.assertEqual(result["sweep"]["leaves"], [])
        self.assertIsNone(result["witness"])

    def test_opposing_slopes_never_cancel_the_snap_budget(self):
        row = self.opposing(safe=True)
        result = self.check(row, 1)
        self.assertEqual((result["status"], result["reason"]), ("UNKNOWN", "phase_reserve"))
        self.assertEqual(result["timeline"]["status"], "CLEAR_AT_SAMPLES")
        self.assertEqual(result["sweep"]["phase_bounds"][1]["com_m"], 32/4096)
        self.assertEqual(result["sweep"]["leaves"], [])
        self.assertIsNone(result["witness"])

    def opposing(self, safe):
        # A redundant knot exists on Body but not Load. Only Body snaps.
        self.motion["mass_segments"].append(dict(bone="Load", kg=60, fraction=0))
        x = .087 if safe else .0895
        self.cuts = [1, 2-3/256, 2, 2+3/256, 3]
        self.channels = [channel("Body",0,self.cuts), channel("Load",0,self.cuts[:2]+self.cuts[3:])]
        self.near = [t+d for t in self.cuts[1:-1] for d in (-D,D)]
        def position(t):
            return max(-.375, min(.375, (t-2)*32))
        for name, _, times in self.channels:
            bone = "Body" if "Body" in name else "Load"
            sign = 1 if bone == "Body" else -1
            self.joints[bone] = dict(link(),offset=[x,0,0],locations=[[[t,sign*position(t)] for t in times],0,0])
        row = self.receipt()
        for frame in row["frames"]:
            t = frame["frame"]
            for path, _, times in self.channels:
                bone = "Body" if "Body" in path else "Load"
                sign = 1 if bone == "Body" else -1
                time = next((q for q in times if abs(q-t) <= D),t)
                p = x+sign*position(time)
                frame["bones"][bone] = dict(head=[p,0,0],tail=[p,1,0])
        return row

    def test_confirmed_earliest_near_key_witness_wins_over_unknown(self):
        result = self.check(self.opposing(safe=False), 1)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["sweep"]["status"], "UNKNOWN")
        self.assertEqual(result["witness"]["frame"], 2-D)
        self.assertEqual(result["witness"]["issues"], ["outside_margin"])
        self.assertAlmostEqual(result["witness"]["margin_m"], .0105-1/1024)
        self.assertLess(result["sweep"]["max_additional_error_m"], 1e-12)

    def test_incomplete_or_injected_schedule_and_malformed_bindings(self):
        for mutation in (
            lambda r: r.update(schema="ark.support-native-chains.v1"),
            lambda r: r.pop("near_key_times"), lambda r: r["near_key_times"].pop(),
            lambda r: r.update(near_key_times=self.near[2:],frames=r["frames"][:2]+r["frames"][3:4]+r["frames"][5:]),
            lambda r: r["frames"].pop(2), lambda r: r["adaptive"].append(1.5+D),
            lambda r: r.update(blender="4.4"), lambda r: r.update(adaptive=[]),
            lambda r: r.update(channels=[]), lambda r: r["chains"]["Body"].update(axis=True),
            lambda r: r["chains"]["Body"]["locations"][0][1].__setitem__(0,2),
            lambda r: r["near_key_times"].__setitem__(0,True),
            lambda r: r["near_key_times"].__setitem__(0,1.5-2*D),
            lambda r: r["frames"][2].update(frame=1.5-D/2),
        ):
            with self.subTest(mutation=mutation):
                data = self.receipt()
                mutation(data)
                self.check(data, 2)

    def test_replay_change_must_prevent_a_report_even_for_confirmed_failure(self):
        result = self.opposing(safe=False)
        for mutation in (lambda r: r["near_key_times"].pop(),
                         lambda r: r["chains"]["Load"]["locations"][0][1].__setitem__(1,.1),
                         lambda r: r["frames"][2]["contacts"]["L"][0].__setitem__(2,.03)):
            with self.subTest(mutation=mutation):
                self.check(result, 2, mutation)

    def test_unsupported_take_has_no_model_and_no_implied_probes(self):
        data = self.receipt()
        data.update(chains=None, model_reason="unsupported scalar", near_key_times=[], adaptive=[],
                    frames=[r for r in data["frames"] if r["frame"] not in self.near])
        result = self.check(data, 1)
        self.assertEqual((result["status"], result["sweep"]), ("UNKNOWN", None))

    def test_mixed_modes_and_noncanonical_pairs_rejected(self):
        for flags in (dict(rigid_chains=True, independent_keys=True), dict(independent_keys=1)):
            with self.assertRaises(ValueError):
                run_support.audit("unused", self.blend, self.profile, **flags)
        r = self.receipt()
        for near in ([1.5-D], [1.5-D,1.5+2*D], [1.75-D,1.75+D]):
            with self.assertRaises(ValueError):
                support_timeline.summarize(self.motion,r["frames"],self.cuts,self.cuts,24,near_key_times=near)


if __name__ == "__main__":
    unittest.main()
