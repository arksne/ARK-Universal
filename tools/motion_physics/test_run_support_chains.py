"""End-to-end portable receipts for opt-in chain support. No Blender subprocess."""
import contextlib
import copy
from fractions import Fraction
import io
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import run_support, support_chains, test_support_audit
    from .test_run_support import digest
else:
    import run_support
    import support_chains
    import test_support_audit
    from test_run_support import digest


def f32(x):
    return struct.unpack("!f", struct.pack("!f", x))[0]


def link(parent=None, y=0):
    return dict(parent=parent, basis=[[1,0,0], [0,1,0], [0,0,1]], offset=[0,y,0],
                locations=[[0,0,0], [0,0,0]], axis=0, angles=[0,0], length=1.)


class ChainTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="support chains ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.blend = root / "Saved take.blend"
        self.profile = root / "опора.json"
        self.report = root / "new report.json"
        self.blend.write_bytes(b"portable test only")
        self.motion = test_support_audit.profile(2)
        self.motion["mass_segments"][0]["fraction"] = 0
        self.patch = [[x, y, 0] for x in (-.125, .125) for y in (-.25, .25)]
        self.motion["contacts"][0]["markers_local_m"] = self.patch
        self.joints = dict(Parent=link(y=-.125), Body=link("Parent", .125), Foot=link())
        self.joints["Parent"]["locations"][1][0] = .03125
        self.channels = [['pose.bones["Parent"].location', 0, [1.,2.]]]
        self.adaptive = [1,2]
        self.rows = [dict(frame=t, bones={"Body": dict(head=[x,0,0], tail=[x,1,0])},
                          contacts={"L": copy.deepcopy(self.patch)}) for t, x in [(1,0.), (1.5,.015625), (2,.03125)]]

    def receipt(self):
        self.profile.write_text(json.dumps(self.motion), encoding="utf-8")
        return copy.deepcopy(dict(
            schema="ark.support-native-chains.v1", blend_sha256=digest(self.blend),
            motion_profile_sha256=digest(self.profile), scene="Rig", armature=self.motion["armature"],
            blender="4.3.2", action="Reach", fps=24, first=1, last=2, gravity_m_s2=[0,0,-9.81],
            channels=self.channels, cuts=[1,2], model_reason=None, chains=self.joints,
            adaptive=self.adaptive, frames=self.rows))

    def invoke(self, row, *, expected=2, alter_replay=None, chains=True):
        args = ["--blend", str(self.blend), "--motion-profile", str(self.profile),
                "--report", str(self.report)] + (["--rigid-chains"] if chains else [])
        targets = []

        def fake(_exe, script, *argv):
            self.assertEqual(script, "blender_support_audit.py")
            self.assertEqual(argv[:5], ("--blend", self.blend, "--motion-profile", self.profile, "--report"))
            target = argv[5]
            self.assertFalse(target.exists())
            self.assertNotIn(target, targets + [self.report])
            targets.append(target)
            tail = list(argv[6:])
            if chains:
                tail.remove("--rigid-chains")
            value = copy.deepcopy(row)
            if len(targets) == 2:
                self.assertEqual(len(tail), 2)
                self.assertEqual(tail[0], "--times")
                self.assertEqual(json.loads(tail[1].read_bytes()), [r["frame"] for r in row["frames"]])
                value["adaptive"] = []
                if alter_replay:
                    alter_replay(value)
            else:
                self.assertFalse(tail)
            target.write_text(json.dumps(value), encoding="utf-8")

        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(run_support, "blender", side_effect=fake), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(run_support.main(args), expected, stderr.getvalue())
        self.assertTrue(targets and all(not p.exists() for p in targets))
        if expected == 2:
            self.assertFalse(self.report.exists())
            self.assertFalse(stdout.getvalue())
            self.assertTrue(stderr.getvalue())
            return
        self.assertEqual(len(targets), 2)
        result, summary = json.loads(self.report.read_bytes()), json.loads(stdout.getvalue())
        self.assertEqual(result["schema"], "ark.support-audit-chains.v1")
        self.assertNotIn("roots", result)
        self.assertEqual(result["chains"], row["chains"])
        self.assertEqual(result["observations"], row["frames"])
        self.assertEqual(result["status"], summary["status"])
        self.assertEqual(result["scope"], summary["scope"])
        self.assertIn("chain", result["scope"])
        self.assertEqual(digest(self.report), summary["report_sha256"])
        self.assertTrue(result["rechecked"])
        return result

    def test_profiled_child_of_unprofiled_moving_parent(self):
        r = self.invoke(self.receipt(), expected=0)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["adaptive"], [1,2])
        self.assertAlmostEqual(r["sweep"]["min_margin_m"], .125-.03125-2e-5)
        self.assertEqual(r["sweep"]["max_additional_error_m"], 0.)
        self.assertEqual(r["coverage"]["collision"], "NOT_TESTED")
        self.assertEqual(r["coverage"]["locks"], "NOT_TESTED")

    def test_hidden_orbit_of_mass_at_child_head(self):
        # Only the unprofiled ancestor turns. Endpoints and midpoint are clear.
        turn = f32(math.tau)
        self.joints["Parent"] = dict(link(), axis=2, angles=[-turn, turn])
        self.channels = [['pose.bones["Parent"].rotation_euler', 2, [1.,2.]]]
        self.adaptive = [1,1.125,1.25,1.5,1.75,2]
        self.rows = []
        for t in self.adaptive:
            a = (2*t-3)*turn

            def point(radius):
                return [f32(-math.sin(a)*radius), f32(math.cos(a)*radius), 0]

            self.rows.append(dict(frame=t, bones={"Body": dict(head=point(.125), tail=point(1.125))},
                                  contacts={"L": copy.deepcopy(self.patch)}))
        r = self.invoke(self.receipt(), expected=1)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["witness"]["issues"], ["outside_margin"])
        self.assertEqual(r["witness"]["frame"], 1.125)
        self.assertEqual(r["sweep"]["leaves"], [])

    def test_origin_marker_on_rotating_parent_still_has_a_radius(self):
        # Tip's own marker and local angles are all zero. Its head orbits Parent.
        turn = f32(math.tau)
        self.joints.update(Parent=dict(link(), axis=2, angles=[-turn, turn]),
                           Body=link(), Tip=link("Parent", .03125))
        self.channels = [['pose.bones["Parent"].rotation_euler', 2, [1.,2.]]]
        self.motion["contacts"].append(dict(id="tip", bone="Tip", start=1, end=2, markers_local_m=[[0,0,0]]))
        self.adaptive = [1,1.25,1.5,2]
        self.rows = []
        for t in self.adaptive:
            a = (2*t-3)*turn
            marker = [f32(-math.sin(a)/32), f32(math.cos(a)/32), 0]
            self.rows.append(dict(frame=t, bones={"Body": dict(head=[0,0,0], tail=[0,1,0])},
                                  contacts={"L": copy.deepcopy(self.patch), "tip": [marker]}))
        r = self.invoke(self.receipt(), expected=1)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["witness"]["issues"], ["contact_drift"])
        self.assertEqual(r["witness"]["frame"], 1.25)
        self.assertAlmostEqual(r["witness"]["max_drift_m"], .0625)

    def test_no_inference_from_mandatory_samples_without_model(self):
        row = dict(self.receipt(), model_reason="unsupported joint", chains=None, adaptive=[])
        r = self.invoke(row, expected=1)
        self.assertEqual((r["status"], r["timeline"]["status"]), ("UNKNOWN", "CLEAR_AT_SAMPLES"))
        self.assertIsNone(r["sweep"])

    def test_unsupported_motion_retains_native_witness(self):
        row = dict(self.receipt(), model_reason="unsupported joint", chains=None, adaptive=[])
        row["frames"][1]["contacts"]["L"][0][2] = .015625
        r = self.invoke(row, expected=1)
        self.assertEqual((r["status"], r["witness"]["frame"]), ("FAIL", 1.5))
        self.assertIsNone(r["sweep"])

    def test_unvisited_midpoint_can_veto_chain_proof(self):
        row = self.receipt()
        row["frames"][1]["bones"]["Body"]["tail"][2] = .001
        r = self.invoke(row, expected=1)
        self.assertEqual((r["status"], r["reason"]), ("UNKNOWN", "model_disagreement"))
        self.assertEqual(r["sweep"]["leaves"], [])

    def test_chain_mode_and_evidence_cannot_be_swapped(self):
        self.invoke(self.receipt(), chains=False)
        for change in (lambda r: r.update(schema="ark.support-native.v1"),
                       lambda r: r.update(roots=r.pop("chains")),
                       lambda r: r.update(roots=None), lambda r: r.update(adaptive=[]),
                       lambda r: r.update(channels=[]), lambda r: r["channels"][0][2].pop(),
                       lambda r: r["chains"].pop("Parent"),
                       lambda r: r["chains"]["Parent"].update(parent="Body"),
                       lambda r: r["chains"]["Parent"].update(axis=True),
                       lambda r: r["chains"]["Body"].update(angles=[0,.125]),
                       lambda r: r["chains"]["Body"].update(parent=None),
                       lambda r: r["chains"].update(extra=link())):
            with self.subTest(mutation=change):
                row = self.receipt()
                change(row)
                self.invoke(row)

    def test_replay_rejects_truncated_negative_or_unenclosed_bounds(self):
        # A short list could silently truncate the marker zip in the proof.
        zero = Fraction(0)
        for mass, errors in ((zero, [zero]*3), (zero, [zero]*3 + [Fraction(-1)]),
                             (-1, [zero]*4), (zero, [0.]*4)):
            with self.subTest(mass=mass, errors=errors), \
                    patch.object(support_chains, "errors", return_value=(mass, errors)):
                self.invoke(self.receipt())

    def test_independent_replay_must_match_rest_channels_and_poses(self):
        for change in (lambda r: r.update(model_reason="changed", chains=None),
                       lambda r: r["chains"]["Parent"].update(length=.125),
                       lambda r: r["chains"]["Body"]["offset"].__setitem__(0, 1e-8),
                       lambda r: r["chains"]["Parent"]["locations"][0].__setitem__(1, .125),
                       lambda r: r["frames"][1]["bones"]["Body"]["head"].__setitem__(0, .01)):
            with self.subTest(mutation=change):
                self.invoke(self.receipt(), alter_replay=change)


if __name__ == "__main__":
    unittest.main()
