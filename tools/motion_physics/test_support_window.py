"""Window controls: real source segments and original plants; no Blender."""
import contextlib
import copy
from fractions import Fraction
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import run_support, support_audit, support_independent as independent, support_timeline
    from .test_run_support import digest
    from .test_support_audit import profile, native
    from .test_support_independent import link, channel
else:
    import run_support
    import support_audit
    import support_independent as independent
    import support_timeline
    from test_run_support import digest
    from test_support_audit import profile, native
    from test_support_independent import link, channel


STEP = 1/16384


def take():
    spec = profile(120)
    spec["mass_segments"][0]["fraction"] = 0
    spec["contacts"][0].update(start=20, end=80)
    return spec


def select(spec, bounds=(40, 44)):
    if __package__:
        from .support_window import select as view
    else:
        from support_window import select as view
    return view(spec, bounds, independent_keys=True)


def pose(t, x=0, lift=0):
    row = native(t, x)
    for p in row["contacts"]["L"]:
        p[2] = lift
    return row


def build(spec=None):
    motion, window = select(spec or take())
    window = window.bind([pose(t) for t in window.starts])
    rows = {"Body": link(), "Foot": link()}
    rows["Body"]["locations"][0] = [[30, 0], [60, .0625]]
    channels = [channel("Body", 0, [30, 60])]
    return rows, motion, [40, 41, 42, 43, 44], channels, window


class WindowControls(unittest.TestCase):
    def test_outside_keys_preserve_true_segment_and_phase(self):
        raw, m, cuts, channels, w = build()
        self.assertEqual(m["contacts"][0]["start"], 20)
        model = independent.validate(raw, m, cuts, channels, window=w)
        self.assertEqual(model.links["Body"].locations[0][0], Fraction(1, 48))
        self.assertEqual(model.tracks["Body"][0].times, (30, 60))
        self.assertEqual(model.near_key_times, ())
        self.assertEqual(independent.options(model, window=w)["max_probes"], 1024)
        result, times = independent.sweep(
            m, model, lambda t: pose(t, (t-30)/480), window=w)
        self.assertEqual((result["status"], times), ("PASS", cuts))
        for span in result["phase_bounds"]:
            self.assertGreaterEqual(span["com_m"], 1/(480*4096))
        with self.assertRaises(ValueError):
            independent.validate(raw, m, cuts, channels)

    def test_curve_absent_from_cut_set_cannot_be_declared_static_or_rekeyed(self):
        for values in (0, [[40, 0], [44, 0]], [[30, 0]], [[30, 0], [61, .0625]]):
            raw, m, cuts, channels, w = build()
            raw["Body"]["locations"][0] = values
            with self.assertRaises(ValueError):
                independent.validate(raw, m, cuts, channels, window=w)
        for times in ([41, 60], [20, 41], [0, 5], [30, 30, 60], [30, 60.001953125],
                      [30, 40-STEP, 60], [-1025, 60]):
            raw, m, cuts, channels, w = build()
            channels[0][2] = times
            raw["Body"]["locations"][0] = [[t,0] for t in times]
            with self.assertRaises(ValueError):
                independent.validate(raw, m, cuts, channels, window=w)

    def test_endpoint_knot_only_inward_and_noncontributor_not_a_snap(self):
        raw, m, cuts, channels, w = build()
        ts = [39, 40, 42, 44, 45]
        raw["Body"]["locations"][1] = [[t,0] for t in ts]
        channels.extend([channel("Body", 1, ts), channel("Else", 1, [37, 41.5, 90])])
        cuts, fixed, reason = support_audit.schedule(m, channels, window=w)
        self.assertEqual((cuts,reason), ([40,41,41.5,42,43,44],None))
        model = independent.validate(raw, m, cuts, channels, window=w)
        near = list(model.near_key_times)
        self.assertEqual(near, [40+STEP, 42-STEP, 42+STEP, 44-STEP])
        # Four inward probes and one earlier plant share the adaptive allowance.
        self.assertEqual(independent.options(model, window=w)["max_probes"], 1020)
        frames = [pose(t,(t-30)/480) for t in sorted(fixed+near)]
        timeline = support_timeline.summarize(m,frames,cuts,cuts,24,near_key_times=near,window=w)
        self.assertEqual([r["source"] for r in timeline["frames"] if r["frame"] in near],
                         ["near_key_after", "near_key_before"]*2)
        self.assertEqual(timeline["plants"][0]["start"], 20)
        self.assertEqual(timeline["plants"][0]["end"], 80)
        self.assertEqual(timeline["frames"][0]["time_s"], 0)
        with self.assertRaises(ValueError):
            support_timeline.summarize(m,frames,cuts,cuts,24,near_key_times=near[:2],window=w)

    def test_disjoint_replant_keeps_its_own_origin_only(self):
        spec = take()
        original = spec["contacts"][0]
        spec["contacts"] = [dict(original,start=a,end=b) for a,b in ((1,15),(24,41),(43,72),(80,98))]
        m, w = select(spec)
        self.assertEqual([c["start"] for c in m["contacts"]], [24,43])
        self.assertEqual(w.starts, (24,))
        self.assertEqual(len(spec["contacts"]), 4)
        w = w.bind([pose(24)])
        cuts, fixed, _ = support_audit.schedule(m,[],window=w)
        rows = [pose(t,lift=.008 if t>=43 else 0) for t in fixed]
        for row in rows:
            if 41 < row["frame"] < 43:
                row["contacts"] = {}
        timeline = support_timeline.summarize(m,rows,cuts,[],24,window=w)
        self.assertEqual([p["start"] for p in timeline["plants"]], [24,43])
        self.assertEqual(timeline["max_drift_m"], 0)
        self.assertIsNone(timeline["witness"])
        self.assertEqual(timeline["status"], "UNKNOWN")
        self.assertEqual(len(timeline["gaps"]),2)

    def test_anchor_age_counts_against_fixed_and_adaptive_budget(self):
        crowded = [40+i/256 for i in range(542)] + [43,44]
        # 544 cuts would require 1,087 mandatory rows, plus both anchor dates.
        self.assertEqual(len(crowded),544)
        # The 64-cut proof limit blocks certification in every case. With zero
        # or one earlier row, all cuts AND midpoints still fit for diagnostics.
        spec = take()
        _, one = select(spec)
        for scope in (None, one):
            cuts, fixed, reason = support_audit.native_grid(crowded, list(range(40,45)), window=scope)
            self.assertEqual((len(cuts),len(fixed),reason), (544,1087,"cut_budget"))
        # Two earlier rows exceed 1,088 total, so omit the whole midpoint set.
        spec["contacts"].append(dict(spec["contacts"][0], id="R", start=22))
        m, w = select(spec)
        self.assertEqual(w.starts,(20,22))
        cuts, fixed, reason = support_audit.schedule(m,[channel("Other", 0, crowded)],window=w)
        self.assertEqual((len(cuts),len(fixed),reason),(544,544,"cut_budget"))

    def test_strict_bounds_and_exact_seed_dates(self):
        for bounds in ((0,4),(1,121),(5,5),(5,4),(True,3),(4.,5),(1,),(),(4,5,6)):
            with self.assertRaises(ValueError):
                select(take(), bounds)
        _, w = select(take())
        for rows in ([],[pose(20),pose(20)],[pose(19)],[pose(20.)],[pose(40)]):
            with self.assertRaises(ValueError):
                w.bind(rows)
        with self.assertRaises(ValueError):
            run_support.audit("unused",None,None,window=[40,44])


class WindowReceiptTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="ark window ")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.scene, self.profile, self.out = root/"mock.blend", root/"take.json", root/"report.json"
        self.scene.write_bytes(b"not a scene; portable process double")
        self.profile.write_text(json.dumps(take()), encoding="utf-8")

    def receipt(self, lift=0, modeled=True):
        raw = {"Body":link(),"Foot":link()}
        raw["Body"]["locations"][0] = [[30, 0], [60, .0625]]
        raw["Foot"]["locations"][2] = [[20,0], [38,lift], [70,lift]]
        cuts = [40,41,42,43,44]
        return dict(schema="ark.support-native-window.v1",
            blend_sha256=digest(self.scene), motion_profile_sha256=digest(self.profile),
            first=40, last=44, profile_range=[1,120], armature=take()["armature"],
            scene="Balance", blender="4.3.2", action="Walk",fps=24,gravity_m_s2=[0,0,-9.81],
            channels=[channel("Body",0,[30,60]),channel("Foot",2,[20,38,70])], cuts=cuts,
            model_reason=None if modeled else "unsupported interpolation",
            chains=raw if modeled else None, near_key_times=[], anchor_rows=[pose(20)],
            adaptive=([40] if lift else cuts) if modeled else [],
            frames=[pose(40+i/2, (10+i/2)/480, lift) for i in range(9)])

    def check(self, receipt, expected, change=None):
        calls = []
        def fake(exe, script, *args):
            self.assertEqual(args[6:10], ("--independent-keys","--window",40,44))
            row = copy.deepcopy(receipt)
            if calls:
                self.assertEqual(args[10], "--times")
                self.assertEqual(json.loads(args[11].read_bytes()),[r["frame"] for r in row["frames"]])
                row["adaptive"] = []
                if change:
                    change(row)
            calls.append(args[5])
            args[5].write_bytes(support_audit.encode(row))

        flags = ["--window","40","44","--independent-keys","--blend", str(self.scene),
                 "--motion-profile",str(self.profile),"--report",str(self.out)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(run_support,"blender",side_effect=fake), contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            code = run_support.main(flags)
        self.assertEqual(code,expected, stderr.getvalue())
        self.assertTrue(calls and not any(p.exists() for p in calls))
        if code == 2:
            self.assertFalse(self.out.exists())
            return None
        self.assertEqual(len(calls),2)
        result = json.loads(self.out.read_bytes())
        self.assertEqual(result["schema"],"ark.support-audit-window.v1")
        self.assertEqual(digest(self.out),json.loads(stdout.getvalue())["report_sha256"])
        self.assertEqual(result["anchor_rows"], receipt["anchor_rows"])
        self.assertEqual(result["coverage"]["observation_count"],10)
        self.assertEqual(result["coverage"]["sweep_options"]["max_probes"],1024)
        return result

    def test_hold_and_original_anchor_bound_independently(self):
        row = self.check(self.receipt(),0)
        self.assertEqual(row["status"],"PASS")
        self.assertEqual(row["contacts"][0]["start"],20)
        self.assertEqual(row["timeline"]["plants"][0]["start"],20)
        self.assertEqual(row["sweep"]["leaves"][0][:2], [40,41])
        self.assertEqual(row["sweep"]["leaves"][-1][:2], [43,44])

    def test_first_observed_pose_must_not_erase_lift(self):
        row = self.check(self.receipt(lift=1/128),1)
        self.assertEqual(row["status"],"FAIL")
        self.assertEqual(row["witness"]["frame"],40)
        self.assertEqual(row["witness"]["issues"],["contact_drift"])
        self.assertEqual(row["witness"]["max_drift_m"],1/128)
        self.assertEqual(row["sweep"]["status"],"FAIL")

    def test_no_model_retains_anchor_witness(self):
        row = self.check(self.receipt(lift=1/128,modeled=False),1)
        self.assertEqual((row["status"],row["sweep"]),("FAIL",None))

    def test_no_model_no_witness_no_certificate(self):
        row = self.check(self.receipt(modeled=False),1)
        self.assertEqual((row["status"],row["sweep"]),("UNKNOWN",None))

    def test_wrong_scope_anchor_or_source_evidence_is_not_published(self):
        for change in (
            lambda r: r.update(schema="ark.support-native-independent.v1"),
            lambda r: r.update(first=39),
            lambda r: r.update(profile_range=[2,120]),
            lambda r: r.pop("anchor_rows"),
            lambda r: r.update(anchor_rows=[]),
            lambda r: r["anchor_rows"][0].update(frame=40),
            lambda r: r["anchor_rows"][0]["contacts"]["L"].pop(),
            lambda r: r["channels"].pop(),
            lambda r: r["chains"]["Foot"]["locations"].__setitem__(2,0),
            lambda r: r["channels"][0][2].__setitem__(0,32),
            lambda r: r["frames"].insert(0,pose(20)),
        ):
            with self.subTest(mutation=change):
                row = self.receipt()
                change(row)
                self.check(row,2)

    def test_changed_anchor_in_fresh_replay_blocks_output(self):
        self.check(self.receipt(lift=1/128),2,
                   lambda r: r["anchor_rows"][0]["contacts"]["L"][0].__setitem__(2,.03))


if __name__ == "__main__":
    unittest.main()
