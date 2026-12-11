"""Analytic controls only: no mesh, rendered view or model trial."""
import io
import json
import math
import unittest

import desk_organizer as checker


def first_hit(x, y, tab):
    # Intersect a vertical ray with simple solids; do not copy the score targets.
    if abs(x) > 80 or abs(y) > 45:
        return None
    if abs(x + 40) < 25 and abs(y + 24) < 5:
        return None
    if 14 <= math.hypot(x - 42, y - 8) <= 18:
        return 58
    if tab and abs(x + 40) <= 12 and abs(y - 38) <= 2:
        return 28
    return 10


def control(tab=True):
    return {"schema": "desk-organizer-v1/measurements-1", "units": "mm",
            "bounds": [[-80, -45, 0], [80, 45, 58]],
            "hits": [{"id": name, "z": first_hit(x, y, tab)}
                     for name, x, y in checker.probe_points()]}


class AnalyticControlTests(unittest.TestCase):
    def test_conforming_control_and_grid(self):
        points = checker.probe_points()
        self.assertEqual(len(points), 41)
        self.assertEqual(len({p[1:] for p in points}), 41)
        self.assertEqual(checker.score(control()), {"status": "sampled_pass", "mismatches": []})

    def test_tab_removed_fails_only_three_tab_probes(self):
        report = checker.score(control(tab=False))
        self.assertEqual(report["status"], "sampled_fail")
        self.assertEqual(set(report["mismatches"]),
                         {"tab.center", "tab.top.left", "tab.top.right"})

    def test_inclusive_tolerance_and_just_outside(self):
        m = control()
        m["bounds"][0][1] = -46
        m["bounds"][1][2] = 59
        hit = next(h for h in m["hits"] if h["id"] == "cup.center")
        for z in (9, 11):
            hit["z"] = z
            self.assertEqual(checker.score(m)["status"], "sampled_pass")
        hit["z"] = 11.001
        m["bounds"][0][1] = -46.001
        self.assertEqual(set(checker.score(m)["mismatches"]), {"bounds.min.y", "cup.center"})

    def test_numeric_hit_not_a_miss_and_vice_versa(self):
        m = control()
        for hit in m["hits"]:
            if hit["id"] == "slot.center":
                hit["z"] = 0
            if hit["id"] == "cup.center":
                hit["z"] = None
        self.assertEqual(set(checker.score(m)["mismatches"]), {"slot.center", "cup.center"})

    def test_complete_unique_known_probes_required(self):
        for update in (lambda h: h.pop(), lambda h: h.append(h[0]),
                       lambda h: h[0].update(id="extra"), lambda h: h[0].pop("z")):
            m = control()
            update(m["hits"])
            with self.assertRaises(ValueError):
                checker.score(m)

    def test_invalid_types_ranges_and_units(self):
        m = control()
        for z in (True, "10", math.inf, math.nan):
            m["hits"][0]["z"] = z
            with self.assertRaises(ValueError):
                checker.score(m)
        for field, value in (("units", "m"), ("schema", "v0"),
                             ("bounds", [[81, 0, 0], [80, 45, 58]]),
                             ("bounds", [[0, False, 0], [1, 2, 3]]),
                             ("bounds", [[0, 0, 0], [1, 2]])):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                checker.score(dict(control(), **{field: value}))

    def test_json_interface_returns_distinct_statuses(self):
        sample = json.dumps(control())
        duplicate = sample.replace('"units": "mm"', '"units": "m", "units": "mm"')
        for data, status, code in ((sample, "sampled_pass", 0),
                                   (json.dumps(control(False)), "sampled_fail", 1),
                                   (duplicate, "invalid_input", 2),
                                   ('{', "invalid_input", 2)):
            output = io.StringIO()
            self.assertEqual(checker.check_stream(io.StringIO(data), output), code)
            self.assertEqual(json.loads(output.getvalue())["status"], status)
