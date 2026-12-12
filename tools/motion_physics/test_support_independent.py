"""Independent key-phase controls. No Blender, saved reports or surface paths."""
from fractions import Fraction
from itertools import product
import math
import unittest
from unittest.mock import patch

if __package__:
    from . import support_audit, support_chains, support_independent as independent, support_sweep
    from .test_support_audit import profile
else:
    import support_audit
    import support_chains
    import support_independent as independent
    import support_sweep
    from test_support_audit import profile


def link(parent=None, y=0):
    return dict(parent=parent, basis=[[1,0,0], [0,1,0], [0,0,1]], offset=[0,y,0],
                locations=[0,0,0], axis=0, angles=0, length=1.)


def channel(name, axis, times, prop="location"):
    return [f'pose.bones["{name}"].{prop}', axis, times]


def sparse():
    motion = profile()
    motion["mass_segments"][0]["fraction"] = 0
    rows = dict(Body=link(), Foot=link())
    rows["Body"]["locations"][0] = [[1, 0], [2.5, .0625], [3, 0]]
    rows["Body"]["locations"][1] = [[1, 0], [1.5, .03125], [3, 0]]
    channels = [channel("Body", 0, [1, 2.5, 3]), channel("Body", 1, [1, 1.5, 3])]
    cuts = [1, 1.5, 2, 2.5, 3]
    return rows, motion, cuts, channels


class IndependentTests(unittest.TestCase):
    def test_exact_thirds_static_axes_and_snapping_only_own_keys(self):
        args = sparse()
        raw, motion, cuts, _ = args
        model = independent.validate(*args)
        first = model.links["Body"]
        self.assertEqual(first.locations[1], (Fraction(1,48), Fraction(1,32), 0))
        self.assertEqual(first.locations[2], (Fraction(1,24), Fraction(1,48), 0))
        self.assertNotEqual(float(first.locations[1][0]), first.locations[1][0])
        delta = 1/16384
        self.assertEqual(list(model.near_key_times), [1.5-delta, 1.5+delta, 2.5-delta, 2.5+delta])
        for t in model.near_key_times:
            row = independent.predict(model, ["Body"], motion["contacts"], t)
            x, y, z = row["bones"]["Body"]["head"]
            if t < 2:
                self.assertEqual((x,y,z), (float(Fraction(t-1)/24), 1/32, 0))
            else:
                self.assertEqual((x,y,z), (1/16, float(Fraction(3-t)/48), 0))
        # Changing the raw input cannot move a compiled scalar or add a probe.
        raw["Body"]["locations"][0][1][1] = 0
        cuts[1] = 1.25
        self.assertEqual(first.locations[1][0], Fraction(1,48))
        self.assertEqual(model.cuts[1], 1.5)

    def test_old_chains_do_not_accept_independent_rows(self):
        with self.assertRaises(ValueError):
            support_chains.validate(*sparse())

    def test_reject_implicit_rekeys_nonbinary32_and_unsupported_axes(self):
        for change in (
            lambda r: r["Body"].update(axis=True), lambda r: r["Foot"].update(axis=1),
            lambda r: r["Body"].update(angles=1), lambda r: r["Body"].update(locations=[0,0]),
            lambda r: r["Foot"].update(locations=[True,0,0]),
            lambda r: r["Foot"].update(locations=[0,1.01,0]),
            lambda r: r["Foot"].update(locations=[0,.1,0]),
            lambda r: r["Body"]["locations"].__setitem__(0, 0),
            lambda r: r["Body"]["locations"][0].__setitem__(1, [2,0]),
            lambda r: r["Body"]["locations"][0].__setitem__(1, [2.5,True]),
            lambda r: r["Body"]["locations"][0].__setitem__(1, [2.5,.1]),
            lambda r: r["Body"]["locations"][0].__setitem__(1, [2.5,-2]),
            lambda r: r["Body"]["locations"][0].__setitem__(1, [2.5,0,0]),
            lambda r: r["Body"]["locations"][0].__setitem__(1, [2.5,float("nan")]),
            lambda r: r["Body"]["locations"][0].__setitem__(0, [True,0]),
            lambda r: r["Body"]["locations"][0].__setitem__(0, [0,0]),
            lambda r: r["Body"]["locations"][0].append([4,0]),
            lambda r: r["Foot"].update(parent="Body", locations=[0,0,.125]),
            lambda r: r["Foot"].update(parent="Foot"), lambda r: r.update(extra=link()),
        ):
            with self.subTest(mutator=change), self.assertRaises(ValueError):
                args = sparse()
                change(args[0])
                independent.validate(*args)
        for times in ([1.5,2.5,3], [1,2.5], [1,2.5,2.5,3], [1], [1,1+1/512,3]):
            with self.subTest(times=times), self.assertRaises(ValueError):
                raw, motion, _, channels = sparse()
                channels[0][2] = times
                raw["Body"]["locations"][0] = [[t,0] for t in times]
                cuts = support_audit.schedule(motion, channels)[0]
                independent.validate(raw, motion, cuts, channels)

    def test_negative_window_precision_and_joint_budget(self):
        for first in (-1024, -2, -1, 1023):
            m = profile(2)
            m.update(first=first, last=first+1)
            m["contacts"][0].update(start=first, end=first+1)
            cuts = [first+i/256 for i in range(63)] + [first+1]
            rows = dict(Body=link(), Foot=link())
            rows["Body"]["locations"][0] = [[t,0] for t in cuts]
            model = independent.validate(rows, m, cuts, [channel("Body", 0, cuts)])
            options = independent.options(model)
            self.assertEqual(options["max_probes"], 901)
            self.assertEqual(len(model.near_key_times), 124)
            self.assertEqual(options["max_probes"]+len(model.near_key_times)+63, support_audit.MAX_TIMES)
            for t, knot in zip(model.near_key_times, [k for k in cuts[1:-1] for _ in (0,1)]):
                self.assertTrue(support_audit.exact_time(t))
                self.assertEqual(abs(t-knot), 1/16384)
                self.assertNotEqual(t*4096 % 1, 0)
        self.assertEqual(support_audit.SWEEP_OPTIONS["max_probes"], 1025)

    def test_no_slope_cancellation_or_leakage_across_inactive_spans(self):
        raw, motion, cuts, channels = sparse()
        motion["mass_segments"].append(dict(bone="Load", kg=60, fraction=0))
        raw["Load"] = link()
        raw["Load"]["locations"][0] = [[1,0], [2.5,-.0625], [3,0]]
        raw["Body"]["locations"][1] = 0
        channels[1] = channel("Load", 0, [1, 2.5, 3])
        channels.append(channel("Other", 0, [1.5]))  # a cut but not a contributor
        model = independent.validate(raw, motion, cuts, channels)
        self.assertEqual(len(model.near_key_times), 2)
        for i, (com, marker) in enumerate(independent.phase_bounds(model, motion)):
            exact = Fraction(1, (24 if i < 3 else 8)*4096)
            self.assertGreaterEqual(com, exact)
            self.assertLess(com-exact, Fraction(1, 2**74))
            self.assertEqual(marker, 0)

    def test_prefix_propagation_unwrapped_euler_and_vertical_plant(self):
        m = profile(2)
        m["mass_segments"][0]["fraction"] = .5
        m["contacts"][0]["markers_local_m"] = [[0,.25,0]]
        rows = dict(Body=link("A6", .25), Foot=link("A6", .5))
        channels = []
        for i in range(7):
            name = "A"+str(i)
            rows[name] = dict(link("A"+str(i-1) if i else None, .25 if i else 0),
                              angles=[[1,-3], [2,3]], axis=i%3)
            channels.append(channel(name, i%3, [1,2], "rotation_euler"))
        rows["A0"]["locations"][2] = [[1,0],[2,.5]]
        channels.append(channel("A0", 2, [1,2]))
        model = independent.validate(rows, m, [1,2], sorted(channels))
        # Rigid offsets use parent travel. Final marker uses its whole prefix.
        head = Fraction(1,2) + sum(Fraction(i*6,4) for i in range(1,7))
        expected = (head + 7*6*Fraction(3,4))/4096
        self.assertEqual(independent.phase_bounds(model, m), ((expected, expected),))
        rows["A0"]["parent"] = "Ninth"
        rows["Ninth"] = link()
        with self.assertRaises(ValueError):
            independent.validate(rows, m, [1,2], sorted(channels))

    def test_independent_time_offsets_on_noncommuting_axes(self):
        """A direct XYZ oracle, no model predictor or shared rotation helper."""
        m = profile(2)
        m["mass_segments"][0]["fraction"] = 1
        m["contacts"][0].update(bone="Body", markers_local_m=[[.25,.5,-.25]])
        rows = dict(Root=dict(link(), axis=2, angles=[[1,-1], [1.75,2], [2,0]]),
                    Elbow=dict(link("Root",.5), axis=0, angles=[[1,0], [1.25,1], [2,-1]]),
                    Body=dict(link("Elbow",.25), axis=1, angles=[[1,2], [2,-2]]))
        rows["Root"]["locations"][0] = [[1,.5],[2,-.5]]
        rows["Root"]["basis"][0][0] = gain = 1+2**-20
        channels = sorted([channel("Root",0,[1,2]), channel("Root",2,[1,1.75,2],"rotation_euler"),
                           channel("Elbow",0,[1,1.25,2],"rotation_euler"),
                           channel("Body",1,[1,2],"rotation_euler")])
        cuts = [1,1.25,1.75,2]
        model = independent.validate(rows, m, cuts, channels)
        self.assertEqual(model.links["Elbow"].angles[2], Fraction(-1,3))

        def point(v, tx, tz, te, tw):
            yaw = min(-1+4*(tz-1), 8*(2-tz))
            bend = min(4*(te-1), 1-8*(te-1.25)/3)
            roll = 2-4*(tw-1)
            x,y,z = v
            x,z = x*math.cos(roll)+z*math.sin(roll), z*math.cos(roll)-x*math.sin(roll)
            y += .25
            y,z = y*math.cos(bend)-z*math.sin(bend), y*math.sin(bend)+z*math.cos(bend)
            y += .5
            x,y = x*math.cos(yaw)-y*math.sin(yaw), y*math.cos(yaw)+x*math.sin(yaw)
            return gain*(x+1.5-tx), y, z

        for (a,b), bounds in zip(zip(cuts,cuts[1:]), independent.phase_bounds(model, m)):
            t = (a+b)/2
            for v, allowance in zip([(0,1,0),(.25,.5,-.25)], bounds):
                nominal = point(v, t,t,t,t)
                for phases in product([t-1/4096,t+1/4096], repeat=4):
                    self.assertLessEqual(math.dist(nominal, point(v,*phases)), allowance)

    def test_vertical_only_phase_is_not_a_measured_slip(self):
        m = profile(2)
        m["mass_segments"][0]["fraction"] = 0
        rise = 5221/2**20  # below 5 mm, even with the 20 µm numerical reserve
        self.assertLess(rise+2e-5, .005)
        self.assertGreater(rise+2e-5+rise/4096, .005)
        rows = dict(Body=link(), Foot=link())
        rows["Foot"]["locations"][2] = [[1,0],[2,rise]]
        model = independent.validate(rows, m, [1,2], [channel("Foot",2,[1,2])])

        def native(t):
            points = [[x,y,(t-1)*rise] for x,y,_ in m["contacts"][0]["markers_local_m"]]
            return dict(frame=t, bones=dict(Body=dict(head=[0,0,0],tail=[0,1,0])), contacts={"L":points})

        proof, _ = independent.sweep(m, model, native)
        self.assertEqual((proof["status"], proof["reason"]), ("UNKNOWN","phase_reserve"))
        self.assertIsNone(proof["witness"])
        self.assertEqual(proof["phase_bounds"][0]["max_marker_m"], rise/4096)
        for bad in ((), ((0.,0.),), ((Fraction(-1),Fraction(0)),), ((True,Fraction(0)),)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                with patch.object(independent, "phase_bounds", return_value=bad):
                    independent.sweep(m, model, native)

    def test_saturated_plant_must_not_hide_a_real_adaptive_mass_violation(self):
        m = profile(2)
        m["mass_segments"][0]["fraction"] = 0
        rise, turn = 5221/2**20, 6.25
        rows = dict(Body=link("Arm",.125), Arm=dict(link(), axis=2, angles=[[1,-turn],[2,turn]]),
                    Foot=link())
        rows["Foot"]["locations"][2] = [[1,0],[2,rise]]
        channels = [channel("Arm",2,[1,2],"rotation_euler"),channel("Foot",2,[1,2])]
        model = independent.validate(rows, m, [1,2], channels)

        def native(t):
            points = [[x,y,(t-1)*rise] for x,y,_ in m["contacts"][0]["markers_local_m"]]
            angle = (2*t-3)*turn
            def at(r):
                return [-r*math.sin(angle),r*math.cos(angle),0]
            return dict(frame=t, bones=dict(Body=dict(head=at(.125),tail=at(1.125))), contacts={"L":points})

        proof, _ = independent.sweep(m, model, native)
        self.assertEqual(proof["status"], "FAIL")
        self.assertEqual(proof["witness"]["frame"], 1.125)
        self.assertEqual(proof["witness"]["issues"], ["outside_margin"])

    def test_reusing_motion_with_heavier_load_recomputes_phase_floor(self):
        m = profile(2)
        m["mass_segments"] = [dict(bone="Body", kg=1, fraction=0), dict(bone="Other", kg=7, fraction=0)]
        m["support_options"]["min_margin_m"] = .0452825
        rows = dict(Body=link(), Other=link(), Foot=link())
        rows["Body"]["locations"][0] = [[1,0],[2,1/16]]
        model = independent.validate(rows, m, [1,2], [channel("Body",0,[1,2])])

        def native(t):
            x = (t-1)/16
            bones = dict(Body=dict(head=[x,0,0],tail=[x,1,0]),Other=dict(head=[0,0,0],tail=[0,1,0]))
            return dict(frame=t, bones=bones, contacts={"L":m["contacts"][0]["markers_local_m"]})

        light, _ = independent.sweep(m, model, native)
        self.assertEqual(light["status"], "PASS")
        m["mass_segments"][0]["kg"], m["mass_segments"][1]["kg"] = 7, 1
        heavy, _ = independent.sweep(m, model, native)
        self.assertEqual(heavy["status"], "UNKNOWN")
        self.assertEqual(heavy["phase_bounds"][0]["com_m"], 7*light["phase_bounds"][0]["com_m"])

    def test_bound_is_outward_and_not_quartered(self):
        rows, m, cuts, channels = sparse()
        model = independent.validate(rows, m, cuts, channels)
        com = independent.phase_bounds(model, m)[0][0]
        self.assertGreaterEqual(com**2, (Fraction(1,24)**2+Fraction(1,16)**2)/4096**2)
        self.assertLess(abs(float(com) - math.hypot(1/24,1/16)/4096), 1e-19)
        # A turning mass needs bisection. Every resulting leaf still pays
        # the original phase reserve, not a fraction of it.
        m = profile(2)
        m["mass_segments"][0]["fraction"] = 1
        rows = dict(Body=dict(link(), axis=2, length=.0625, angles=[[1,-3], [2,3]]), Foot=link())
        rows["Foot"]["locations"][2] = [[1,0],[2,1/256]]
        channels = [channel("Body",2,[1,2],"rotation_euler"), channel("Foot",2,[1,2])]
        model = independent.validate(rows, m, [1,2], channels)

        def native(t):
            a = -3+6*(t-1)
            points = [[x,y,(t-1)/256] for x,y,_ in m["contacts"][0]["markers_local_m"]]
            return dict(frame=t, bones=dict(Body=dict(head=[0,0,0], tail=[-math.sin(a)/16,math.cos(a)/16,0])),
                        contacts={"L": points})
        proof, probes = independent.sweep(m, model, native)
        self.assertEqual(proof["status"], "PASS")
        self.assertGreater(len(probes), 2)
        full = Fraction(6,16*4096)
        self.assertEqual(proof["phase_bounds"][0]["com_m"], full)
        marker_floor = Fraction(1,256*4096)
        self.assertEqual(proof["phase_bounds"][0]["max_marker_m"], marker_floor)
        for a,b,_,lower,upper in proof["leaves"]:
            self.assertGreaterEqual(upper, Fraction(b-1)/256 + marker_floor + Fraction(2e-5))
            limit = min(.1-abs(math.sin(6*t-9))/16 for t in (a,b))
            chord = 36*(b-a)**2/(16*8)
            self.assertLessEqual(lower, limit - chord - float(full) - 2e-5 + 1e-15)


if __name__ == "__main__":
    unittest.main()
