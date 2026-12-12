"""Portable analytical controls for the optional parent-chain model; no Blender."""
from fractions import Fraction
import math
import struct
import unittest

if __package__:
    from . import keyed_sweep, support_chains, support_sweep
else:
    import keyed_sweep
    import support_chains
    import support_sweep


def f32(value):
    return struct.unpack("!f", struct.pack("!f", value))[0]


def link(count=2, **kwargs):
    row = dict(parent=None, offset=[0, 0, 0], axis=0, length=1, angles=[0]*count,
               basis=[[1, 0, 0], [0, 1, 0], [0, 0, 1]], locations=[[0, 0, 0] for _ in range(count)])
    return dict(row, **kwargs)


def spec(bone="tip", start=1, end=2):
    return dict(first=start, last=end, mass_segments=[dict(bone=bone, kg=1)],
                contacts=[], support_options={})


def geometry(motion, cuts):
    return support_sweep._Profile(cuts, motion["mass_segments"], motion["contacts"],
                                  motion["support_options"], standalone=True)


class ChainTests(unittest.TestCase):
    def test_hidden_elbow_excursion_with_unprofiled_moving_parent(self):
        cuts = [10, 11-3/256, 11, 11+3/256, 12]
        delta = [k*math.pi/8 for k in (3, 3, -1, 3, 3)]
        raw = dict(tip=link(5, parent="arm", offset=[0, .125, 0], length=.125,
                            axis=2, angles=[f32(-d/2) for d in delta]),
                   arm=link(5, offset=[.114, 0, 1.5], length=.125,
                            axis=2, angles=[f32(-math.pi/2+d) for d in delta]),
                   body=link(5, offset=[0, -.5, 1]), foot=link(5))
        data = spec(start=10, end=12)
        data["mass_segments"] = [dict(bone="tip", kg=20, fraction=1), dict(bone="body", kg=60)]
        data["contacts"] = [dict(bone="foot", id="sole", start=10, end=12,
                                 markers_local_m=[[x, y, 0] for x in (-.1, .1) for y in (-.1, .1)])]
        model = support_chains.validate(raw, data, cuts)
        profile = geometry(data, cuts)

        def margin(t):
            progress = keyed_sweep.progress(cuts, t)
            pose = support_chains.predict(model, profile.mass, data["contacts"], t, progress)
            tip = pose["bones"]["tip"]["tail"]
            d = math.pi*(3/8 - .5*max(0, 1-abs(t-11)*256/3))
            expected = [.114+.125*(math.cos(d)+math.cos(d/2)), .125*(math.sin(d)+math.sin(d/2)), 1.5]
            self.assertLess(math.dist(tip, expected), 5e-8)
            return .1-.25*max(map(abs, tip[:2]))

        regular = [10+i/64 for i in range(129)]
        mandatory = cuts+[(a+b)/2 for a, b in zip(cuts, cuts[1:])]
        self.assertGreater(min(map(margin, regular+mandatory)), .01197)
        hidden = margin(11-3/1024)
        self.assertAlmostEqual(hidden, .009, places=7)
        error, markers = support_chains.errors(model, profile, 1, profile.active(cuts[1], cuts[2]))
        self.assertGreater(float(error), min(margin(t) for t in cuts[1:3])-hidden)
        self.assertEqual(markers, [0]*4)

    def test_individual_prefix_norms_unwrapped_travel_and_axial_marker(self):
        # Opposite travel cannot cancel in a generic bound. A marker along
        # its own rotation axis still orbits the moving parent.
        stretch = 1 + 2**-18
        basis = [[1, 0, 0], [0, stretch, 0], [0, 0, 1]]
        raw = dict(arm=link(axis=0, angles=[-6, 6], basis=basis),
                   tip=link(parent="arm", offset=[0, 2, 0], length=.5, axis=1,
                            angles=[1, 0], basis=basis))
        data = spec()
        data["mass_segments"].append(dict(bone="arm", kg=3, fraction=0))
        data["contacts"] = [dict(bone="tip", id="marker", start=1, end=2,
                                 markers_local_m=[[0, 3, 0], [0, 0, 0], [0, 3, 4]])]
        model = support_chains.validate(raw, data, [1, 2])
        profile = geometry(data, [1, 2])
        com, markers = support_chains.errors(model, profile, 0, profile.active(1, 2))
        k = Fraction(stretch)**2
        root, tip = k*12**2/8, k*k*13**2/8
        self.assertEqual(com, (2*root+tip/4)/4)
        self.assertEqual(markers, [2*root+3*tip, 2*root, 2*root+5*tip])
        self.assertTrue(all(type(x) is Fraction for x in [com, *markers]))

    def test_noncommuting_turns_rest_roll_and_offset_grandchild(self):
        # Three separate local axes, plus B_root != I acting on translation.
        a, b = f32(.8), f32(.6)
        raw = dict(tip=link(parent="bend", offset=[.25, -.5, .125], length=.5, axis=2,
                            basis=[[1, 0, 0], [0, 0, -1], [0, 1, 0]], angles=[1, -.5]),
                   bend=link(parent="root", offset=[0, 1, 0], axis=1, angles=[-.5, 1],
                             basis=[[0, 0, 1], [1, 0, 0], [0, 1, 0]]),
                   root=link(offset=[.1, 0, .25], angles=[.25, -1.5],
                             locations=[[0, -.25, 0], [.125, .25, -.5]],
                             basis=[[a, -b, 0], [b, a, 0], [0, 0, 1]]))
        data = spec()
        data["mass_segments"].append(dict(bone="bend", kg=3, fraction=.25))
        data["contacts"] = [dict(bone="tip", id="z", start=1, end=2, markers_local_m=[[.5, .25, -.75]]),
                            dict(bone="bend", id="a", start=1, end=2, markers_local_m=[[0, 0, 0]])]
        model = support_chains.validate(raw, data, [1, 2])
        profile = geometry(data, [1, 2])
        error, radii = support_chains.errors(model, profile, 0, profile.active(1, 2))

        def reference(u):
            rx, ry, rz = .25-1.75*u, -.5+1.5*u, 1-1.5*u
            cx, sx = math.cos(rx), math.sin(rx)
            cy, sy = math.cos(ry), math.sin(ry)
            cz, sz = math.cos(rz), math.sin(rz)

            def bend(x, y, z):
                x, y, z = -sy*x+cy*z, 1+cy*x+sy*z, y
                x, y, z = .125*u+x, .5*u-.25+cx*y-sx*z, -.5*u+sx*y+cx*z
                return (.1+a*x-b*y, b*x+a*y, .25+z)

            def tip(x, y, z):
                return bend(.25+cz*x-sz*y, -.5-z, .125+sz*x+cz*y)

            body, load = bend(0, .25, 0), tip(0, .25, 0)
            com = tuple((3*x+y)/4 for x, y in zip(body, load))
            return com, bend(0, 0, 0), tip(.5, .25, -.75)

        points = []
        for k in range(129):
            u = k/128
            pose = support_chains.predict(model, profile.mass, data["contacts"], 1+u, u)
            com, markers, _ = profile.read(pose, 1+u, profile.active(1, 2))
            real = [com, markers["a", 1][0], markers["z", 1][0]]
            points.append(reference(u))
            for actual, wanted in zip(real, points[-1]):
                self.assertLess(math.dist(actual, wanted), 1e-13)
        for n in (1, 2, 4, 8, 16, 32):
            step = 128//n
            for start in range(0, 128, step):
                for k in range(1, step):
                    for idx, bound in enumerate((error, *radii)):
                        x, y = points[start][idx], points[start+step][idx]
                        chord = [l+(r-l)*(k/step) for l, r in zip(x, y)]
                        self.assertLessEqual(math.dist(chord, points[start+k][idx]), float(bound/(n*n)))

    def test_gram_norm_uses_full_rows_and_positive_orientation(self):
        def shear(x):
            return [[1, x, 0], [0, 1, 0], [0, 0, 1]]

        # The shear alone fits, but its Gram residual is x + x^2.
        x = f32(1e-5-1e-10)
        raw = dict(tip=link(basis=shear(x), angles=[0, 1]))
        model = support_chains.validate(raw, spec(), [1, 2])
        q = Fraction(x)
        expected = (1+q+q*q)/16
        self.assertEqual(support_chains.errors(model, geometry(spec(), [1, 2]), 0, ()), (expected, []))
        for basis in (shear(f32(1e-5)), shear(1e-8), shear(False), shear(math.nan),
                      [[1, 0, 0], [0, 1, 0], [0, 0, -1]], [[1, 0, 0]]*3, [], None):
            with self.subTest(basis=basis), self.assertRaises(ValueError):
                support_chains.validate(dict(tip=link(basis=basis)), spec(), [1, 2])

    def test_exact_subnormal_ratios_and_outward_marker_radii(self):
        small = math.ulp(0.)
        raw = dict(tip=link(angles=[0, 2**-149]), fixed=link())
        data = spec()
        data["mass_segments"][0]["kg"] = small
        data["mass_segments"].append(dict(bone="fixed", kg=10**9))
        data["contacts"] = [dict(bone="tip", id="p", start=1, end=2,
                                 markers_local_m=[[small, small, 0], [1, 1, 1]])]
        model = support_chains.validate(raw, data, [1, 2])
        profile = geometry(data, [1, 2])
        com, markers = support_chains.errors(model, profile, 0, profile.active(1, 2))
        factor = Fraction(1, 2**301)
        q = Fraction(small)
        self.assertEqual(com, q/(q+10**9)*factor/2)
        self.assertGreater(com, 0)
        self.assertGreater((markers[0]/factor)**2, 2*q*q)
        self.assertGreater((markers[1]/factor)**2, 3)

    def test_every_ancestor_requires_synchronized_real_channels(self):
        name = 'Q"\\\t'
        path = r'pose.bones["Q\"\\\t"].'
        raw = {name: link(3, axis=1, angles=[1, 0, -.5], locations=[[0, 0, x] for x in (0, 1, 0)]),
               "tip": link(3, parent=name)}
        cuts = [1, 2, 3]
        location = [path+"location", 2, cuts]
        rotation = [path+"rotation_euler", 1, cuts]
        static = ['pose.bones["tip"].location', 1, cuts]
        channels = [location, rotation, static]
        data = spec(end=3)
        support_chains.validate(raw, data, cuts, channels)
        for bad in ([], channels[1:], [location], [[*location[:2], [1, 3]], rotation],
                    [location, [*rotation[:2], [1, 3]]], [location, [rotation[0], 0, cuts]],
                    [location, [rotation[0], 0, cuts], rotation], [location, rotation, rotation],
                    [location, rotation, [*static[:2], [1, 3]]], [*channels, ["scale", 1, cuts]],
                    [[location[0], True, cuts], rotation], [[location[0], 0, cuts], rotation]):
            with self.subTest(channels=bad), self.assertRaises(ValueError):
                support_chains.validate(raw, data, cuts, bad)

    def test_exact_closure_shared_prefix_depth_and_count_limits(self):
        for count in (8, 9):
            raw = {str(i): link(parent=str(i-1) if i else None) for i in range(count)}
            data = spec("0")
            data["mass_segments"].append(dict(bone=str(count-1), kg=1))
            if count == 8:
                support_chains.validate(raw, data, [1, 2])
            else:
                with self.assertRaises(ValueError):
                    support_chains.validate(raw, data, [1, 2])
        data = spec()
        data["mass_segments"] = [dict(bone=str(i), kg=1) for i in range(127)]
        raw = {str(i): link(parent="root") for i in range(127)}
        raw["root"] = link()
        support_chains.validate(raw, data, [1, 2])
        data["mass_segments"].append(dict(bone="127", kg=1))
        with self.assertRaises(ValueError):
            support_chains.validate(raw | {"127": link(parent="root")}, data, [1, 2])
        for bad in ({}, dict(tip=link(parent="missing")), dict(tip=link(parent="tip")),
                    dict(tip=link(parent="q"), q=link(parent="tip")), dict(tip=link(parent=False)),
                    dict(tip=link(), q=link()), dict(tip=link(extra=1)), dict(tip=None)):
            with self.subTest(raw=bad), self.assertRaises(ValueError):
                support_chains.validate(bad, spec(), [1, 2])

    def test_offset_budget_is_exact_and_excludes_root_pivot(self):
        raw = dict(root=link(offset=[10, 10, .123]), middle=link(parent="root", offset=[-10, 10, 10]),
                   tip=link(parent="middle", offset=[10, 0, 10]))
        model = support_chains.validate(raw, spec(), [1, 2])
        raw["tip"]["offset"][1] = 2**-149
        with self.assertRaises(ValueError):
            support_chains.validate(raw, spec(), [1, 2])
        raw["middle"]["basis"][0][0] = -1
        pose = support_chains.predict(model, ["tip"], [], 1, 0)
        self.assertEqual(pose["bones"]["tip"]["head"], [10, 20, 20.123])

    def test_probes_and_open_span_cannot_borrow_the_next_plant(self):
        cuts = [-1, -1+3/256, 0, 1]
        data = spec(start=-1, end=1)
        data["contacts"] = [dict(bone="tip", id="A", start=-1, end=0, markers_local_m=[[0, 1, 0]]),
                            dict(bone="tip", id="B", start=0, end=1, markers_local_m=[[0, 2, 0]])]
        model = support_chains.validate(dict(tip=link(4, angles=[1, 0, 1, 0])), data, cuts)
        profile = geometry(data, cuts)
        for t, ids in ((-1, {"A"}), (-1+1/256, {"A"}), (0, {"A", "B"}), (1, {"B"})):
            pose = support_chains.predict(model, profile.mass, data["contacts"], t, keyed_sweep.progress(cuts, t))
            self.assertEqual(set(pose["contacts"]), ids)
        self.assertEqual(support_chains.errors(model, profile, 1, profile.active(cuts[1], 0))[1], [Fraction(1, 8)])
        self.assertEqual(support_chains.errors(model, profile, 2, profile.active(0, 1))[1], [Fraction(1, 4)])
        with self.assertRaises(ValueError):
            support_chains.errors(model, profile, 1, profile.active(0))
        for t, progress in ((False, 2), (-1, True), (-1, .25), (-1+1/8192, 1/96)):
            with self.subTest(t=t, progress=progress), self.assertRaises(ValueError):
                support_chains.predict(model, profile.mass, data["contacts"], t, progress)

    def test_malformed_tracks_fail_without_snapping_to_the_nearest_f32(self):
        turn = f32(math.tau)
        zero, sub = [0, 0, 0], [0, 0, 2**-149]
        base = dict(root=link(angles=[-turn, turn], locations=[[-1, 1, 0], zero]),
                    tip=link(parent="root", offset=[0, 1, 0], length=10))
        support_chains.validate(base, spec(), [1, 2])
        for change in (dict(axis=True), dict(axis=1.), dict(axis=-1), dict(axis=3), dict(length=0),
                       dict(length=True), dict(length=math.inf), dict(length=.1), dict(angles=[0, False]),
                       dict(angles=[0, 7]), dict(angles=[.1, .2]), dict(angles=[0]), dict(angles=None),
                       dict(offset=[0, 10.5, 0]), dict(offset=[0, .1, 0]), dict(offset=[0, 0]),
                       dict(locations=[zero, sub]), dict(locations=[sub, sub]), dict(locations=[zero])):
            bad = dict(base, tip=dict(base["tip"], **change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                support_chains.validate(bad, spec(), [1, 2])
        for change in (dict(locations=[zero, [0, .1, 0]]), dict(locations=[zero, [1.5, 0, 0]]),
                       dict(offset=[0, 0, True]), dict(offset=[0, math.nan, 0])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                support_chains.validate(dict(base, root=dict(base["root"], **change)), spec(), [1, 2])


if __name__ == "__main__":
    unittest.main()
