"""Exercise the proxy and evaluated-surface checkers on original saved skins."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from blender_smoke import close, digest, require


HERE = Path(__file__).resolve().parent


def box_oracle(case, row):
    """Analytic 2D rectangle separation for these upright closed test solids only."""
    u = 1 - abs(row["frame"] - 11)
    nested = case == "nested"
    angle = 0 if nested else math.pi * u * (-1 if case == "detour" else 1)
    c, s = math.cos(angle), math.sin(angle)
    offset = .3 - (.6 * u if nested else 0)
    hem = -.035 if nested or case == "narrow" else -.24
    body = [(x, y) for x in (-.085, .085) for y in (-.085, .085)]
    sleeve = [(offset + c*x + s*y, -s*x + c*y)
              for x in (-.038, .038) for y in (hem, .035)]
    for (lo, hi), corners, bottom, top in zip(row["bounds_m"], (body, sleeve), (.93, 1.02), (1.42, 1.24)):
        for i, coords in enumerate(zip(*corners)):
            close(lo[i], min(coords))
            close(hi[i], max(coords))
        close(lo[2], bottom)
        close(hi[2], top)

    # Independent of the triangle classifier: project rectangles onto the
    # normals of both boxes. No exactly tangent placements in these controls.
    for a, b in ((1, 0), (0, 1), (c, -s), (s, c)):
        p, q = ([a*x + b*y for x, y in corners] for corners in (body, sleeve))
        if max(p) < min(q) or max(q) < min(p):
            return "PASS"
    if all(max(abs(x), abs(y)) < .085 for x, y in sleeve):
        return "UNKNOWN"  # complete enclosure, no crossing of the two surfaces
    return "FAIL"


def check_geometry(case, rows):
    for row in rows:
        result = row["surface"]
        require(row["evaluated_frame"] == row["frame"] and result["triangle_counts"] == [12, 12],
                "unexpected sampled time or evaluated triangle count")
        require(result["status"] == box_oracle(case, row), "rectangle oracle disagrees")
        if result["status"] == "FAIL":
            i, j = result["triangle_indices"]
            require(row["face_indices"] == [i, j if case == "separate" else j + 12],
                    "wrong region-to-source face mapping")
            x, y, z = result["witness_m"]
            close(max(abs(x), abs(y)), .085)
            require(1.02 - 1e-6 <= z <= 1.24 + 1e-6, "witness outside the sleeve")
        if result["status"] == "UNKNOWN":
            require(result["reason"] == "unresolved_overlap" and result["aabb_candidates"] == 0,
                    "containment must not be reported as clear")
    require(len({r["geometry_sha256"][0] for r in rows}) == 1 and
            len({r["geometry_sha256"][1] for r in rows}) > 1, "expected one moving region")


def exercise(exe, out):
    def blender(script, *args):
        subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                        "--python-exit-code", "1", "-P", str(HERE / script), "--", *map(str, args)],
                       check=True, timeout=180, stdout=sys.stderr)

    def surface(scene, spec, report, expected):
        hashes = digest(scene), digest(spec)
        command = [sys.executable, "-B", str(HERE / "run_surface.py"), "--blender", exe,
                   "--blend", scene, "--profile", spec, "--report", report]
        process = subprocess.run(command, capture_output=True, timeout=200)
        code = 2 if expected is None else int(expected != "PASS")
        require(process.returncode == code, process.stderr.decode(errors="replace")[-1500:])
        require(hashes == (digest(scene), digest(spec)), "surface input changed")
        if expected is None:
            require(not report.exists() and not process.stdout, "unsupported mesh published a verdict")
            return
        data = json.loads(report.read_bytes())
        summary = json.loads(process.stdout)
        require(hashes == (data["blend_sha256"], data["profile_sha256"]) and
                summary["report_sha256"] == digest(report), "surface receipt mismatch")
        require(data["status"] == summary["status"] == expected, "unexpected surface verdict")
        return data["samples"]

    out.mkdir(parents=True, exist_ok=False)
    fixtures = out / "fixtures"
    blender("blender_surface_fixture.py", "--out", fixtures)
    spec = fixtures / "profile.json"
    joined, dense = fixtures / "joined.json", fixtures / "dense.json"
    with dense.open("x", encoding="utf-8") as stream:
        json.dump({**json.loads(joined.read_bytes()), "frames": [10 + i / 16 for i in range(33)]}, stream)
    results = {}
    baseline = out / "wide" / "clip.json"
    for case, expected in (("wide", "FAIL"), ("narrow", "PASS"), ("detour", "PASS"),
                           ("separate", "FAIL"), ("nested", "UNKNOWN")):
        folder = out / case
        scene = fixtures / (case + ".blend")
        original = digest(scene)
        blender("blender_motion.py", "--blend", scene, "--spec", spec, "--out", folder)
        clip, receipt, report = (folder / file for file in ("clip.json", "source.json", "report.json"))
        source = json.loads(receipt.read_bytes())
        require(source["blend_sha256"] == original == digest(scene) and
                source["spec_sha256"] == digest(spec) and source["clip_sha256"] == digest(clip),
                "proxy input or receipt changed")
        args = [sys.executable, "-B", str(HERE / "run.py"), "--input", clip, "--report", report]
        if case != "wide":
            args.extend(["--baseline", baseline])
        check = subprocess.run(args, timeout=60, stdout=sys.stderr)
        nested = case == "nested"
        proxy = json.loads(report.read_bytes())
        require(check.returncode == int(nested) and proxy["status"] == ("FAIL" if nested else "PASS") and
                proxy["support"]["status"] == "PASS" and proxy["input_sha256"] == digest(clip),
                "unexpected proxy results")
        close(source["max_chord_error_m"], 0)
        close(proxy["collision"]["min_sampled_clearance_m"], -.15 if nested else .15)
        close(proxy["support"]["total_kg"], 80)
        close(proxy["support"]["min_margin_m"], .1)
        close(proxy["support"]["max_drift_m"], 0)
        if case == "wide":
            reference = source["midpoints"]
        else:
            diff = proxy["comparison"]
            require(diff["baseline_sha256"] == digest(baseline) and diff["status"] == "PASS"
                    and diff["changed_contact_samples"] == 0, "changed locks or contact markers")
            if not nested:
                require(clip.read_bytes() == baseline.read_bytes() and source["midpoints"] == reference,
                        "twist changed sampled proxy motion")

        profile = fixtures / "separate.json" if case == "separate" else joined
        rows = surface(scene, profile, folder / "surface.json", expected)
        require([r["frame"] for r in rows] == [10 + i / 4 for i in range(9)], "wrong quarter grid")
        check_geometry(case, rows)
        if case == "wide":
            locked = [rows[i]["geometry_sha256"] for i in (0, -1)]
        if case == "detour":
            require([rows[i]["geometry_sha256"] for i in (0, -1)] == locked, "locked surfaces moved")
        if case != "separate":
            full = surface(scene, dense, folder / "dense.json", "FAIL" if nested else expected)
            require(len(full) == 33 and full[::4] == rows, "denser sampling changed earlier measurements")
            check_geometry(case, full)
        results[case] = {
            "blend_sha256": original, "proxy": proxy["status"], "quarter_grid": expected,
            "files": {p.name: digest(p) for p in sorted(folder.glob("*.json"))},
        }

    for case in ("adjacent", "generated"):
        surface(fixtures / (case + ".blend"), joined, out / (case + ".json"), None)
    return {"schema": "ark.surface.smoke.v1", "cases": results, "rejected": ["adjacent", "generated"],
            "profiles": {p.name: digest(p) for p in sorted(fixtures.glob("*.json"))}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory")
    args = parser.parse_args()
    manifest = exercise(args.blender, args.out.absolute())
    with (args.out / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
    print(json.dumps({case: row["quarter_grid"] for case, row in manifest["cases"].items()}))
