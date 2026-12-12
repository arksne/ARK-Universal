"""Analytic controls only: no mesh, rendered view or model trial."""
import io
import json
import math
import tempfile
import unittest
from pathlib import Path

from blender_glb_controls import receipt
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


class ControlReceiptTests(unittest.TestCase):
    """Synthetic first hits and placeholder bytes, not an actual Blender run."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        xy = {name: (x, y) for name, x, y in checker.probe_points()}
        for variant in ("complete", "no-tab", "slot-web", "cup-cap"):
            data = control(tab=variant != "no-tab")
            for hit in data["hits"]:
                x, y = xy[hit["id"]]
                if variant == "slot-web" and hit["z"] is None:
                    hit["z"] = 1
                if variant == "cup-cap" and math.hypot(x - 42, y - 8) < 14:
                    hit["z"] = 58
            (self.root / (variant + ".glb")).write_bytes(variant.encode())
            (self.root / (variant + ".json")).write_text(json.dumps(data), encoding="utf-8")

    def test_all_control_deltas_and_original_tab_field(self):
        result = receipt(self.root, "synthetic")
        self.assertEqual(result["trial_status"], "NOT_RUN")
        self.assertEqual(set(result["files_sha256"]), {p.name for p in self.root.iterdir()})
        changes = result["changes_by_variant_mm"]
        self.assertEqual(changes["no-tab"], result["changed_heights_mm"])
        self.assertEqual(changes["no-tab"], {key: [28, 10] for key in
                                            ("tab.center", "tab.top.left", "tab.top.right")})
        self.assertEqual(changes["slot-web"], {key: [None, 1] for key in
            ("slot.center", "slot.corner.left.front", "slot.corner.left.rear",
             "slot.corner.right.front", "slot.corner.right.rear")})
        self.assertEqual(changes["cup-cap"], {key: [10, 58] for key in
                                             ["cup.center"] + [f"cup.r12.{i}" for i in range(8)]})

    def test_reject_drift_even_when_scorer_mismatches_are_unchanged(self):
        for variant, name, value in (("slot-web", "slot.center", 0.9),
                                     ("cup-cap", "cup.r12.4", 57.9),
                                     ("no-tab", "tab.center", 10.1),
                                     ("cup-cap", "slot.base.left", 10.1),
                                     ("slot-web", None, 58.1)):
            path = self.root / (variant + ".json")
            original = path.read_bytes()
            data = json.loads(original)
            verdict = checker.score(data)
            if name is None:
                data["bounds"][1][2] = value
            else:
                next(h for h in data["hits"] if h["id"] == name)["z"] = value
            self.assertEqual(checker.score(data), verdict)
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(variant=variant, name=name), self.assertRaises(ValueError):
                receipt(self.root, "synthetic")
            path.write_bytes(original)

    def test_reject_wrong_negative_control(self):
        (self.root / "cup-cap.json").write_bytes((self.root / "slot-web.json").read_bytes())
        with self.assertRaises(ValueError):
            receipt(self.root, "synthetic")
