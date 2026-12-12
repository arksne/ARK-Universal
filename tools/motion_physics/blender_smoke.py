"""Exercise the optional native Blender sampler and the local motion checker."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def close(value, expected):
    require(abs(value - expected) < 1e-6, f"expected {expected}, got {value}")


def exercise(exe, out):
    def blender(script, *args):
        subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
                        "--python-exit-code", "1", "-P", str(HERE / script), "--", *map(str, args)],
                       check=True, timeout=180, stdout=sys.stderr)

    out = out.absolute()
    out.mkdir(parents=True, exist_ok=False)
    fixtures = out / "fixtures"
    blender("blender_fixture.py", "--out", fixtures)
    spec = fixtures / "profile.json"
    spec_hash = digest(spec)
    base = out / "crossing" / "clip.json"
    results = {}
    for name in ("steady", "crossing", "short", "corrected", "loaded", "slip", "stepped", "ease"):
        scene = fixtures / (name + ".blend")
        source_hash = digest(scene)
        folder = out / name
        blender("blender_motion.py", "--blend", scene, "--spec", spec, "--out", folder)
        receipt, clip, report = (folder / file for file in ("source.json", "clip.json", "report.json"))
        source = json.loads(receipt.read_bytes())
        require(source["blend_sha256"] == digest(scene) == source_hash and
                source["spec_sha256"] == digest(spec) == spec_hash and
                source["clip_sha256"] == digest(clip), "source binding changed")
        candidate = name in {"short", "corrected"}
        args = [sys.executable, "-B", str(HERE / "run.py"), "--input", clip, "--report", report]
        if candidate:
            args.extend(["--baseline", base])
        check = subprocess.run(args, timeout=60, stdout=sys.stderr)
        collision = name in {"crossing", "short"}
        support = name in {"loaded", "slip"}
        nonlinear = name in {"stepped", "ease"}
        require(check.returncode == int(collision or support or nonlinear), f"{name}: unexpected CLI exit code")
        data = json.loads(report.read_bytes())
        require(data["input_sha256"] == digest(clip), "report is not bound to clip")
        required = "UNKNOWN" if nonlinear else ("FAIL" if collision or support else "PASS")
        require(data["status"] == required, f"{name}: expected {required}")
        c, s = data["collision"], data["support"]
        require(c["status"] == ("PASS" if support else required) and
                s["status"] == ("FAIL" if support else "PASS"), f"{name}: wrong failure cause")
        close(s["total_kg"], 80)
        close(s["frames"][1]["com_m"][0], .2 if name == "loaded" else 0)
        close(s["min_margin_m"], -.1 if name == "loaded" else .1)
        close(s["max_drift_m"], .03 if name == "slip" else 0)

        measured = json.loads(clip.read_bytes())
        frames = measured["frames"]
        require(measured["fps"] == 24 and [f["frame"] for f in frames] == [10, 11, 12],
                "source timing changed")
        require([m["frame"] for m in source["midpoints"]] == [10.5, 11.5],
                "missing native subframe measurements")
        require([p["frame"] for p in source["probes"]] == [10.25, 10.5, 10.75, 11.25, 11.5, 11.75],
                "missing quarter-frame samples")
        if nonlinear:
            require(source["max_chord_error_m"] > .05, "nonlinear motion not detected")
            if name == "ease":
                for p in source["probes"][1::3]:
                    close(p["error_m"], 0)  # symmetric Bézier agrees at .5 but not .25/.75
        else:
            close(source["max_chord_error_m"], 0)
        for f in frames:
            # The vertical capsules overlap in height, but no integer pose collides.
            arm, body = (f["bones"][k] for k in ("Forearm.L", "Torso"))
            close(body["head"][0], 0)
            close(body["tail"][2], 1.5)
            close(arm["head"][2], 1.26)
            close(arm["tail"][2], .98)
            require(math.dist(arm["head"][:2], body["head"][:2]) > .15, "unclear integer pose")
        if name == "crossing":
            close(c["max_sampled_penetration_m"], .15)
            for midpoint in source["midpoints"]:
                close(midpoint["time_s"], (midpoint["frame"] - 10) / 24)
                close(math.hypot(*midpoint["bones"]["Forearm.L"]["head"][:2]), 0)
            require(any(hit["frame"] == 10.5 and set(hit["pair"]) == {"Forearm.L", "Torso"}
                        for hit in c["findings"]), "missing first inter-frame hit")
        if candidate:
            diff = data["comparison"]
            require(diff["baseline_sha256"] == digest(base) and diff["baseline_status"] == "FAIL"
                    and diff["changed_contact_samples"] == 0 and not diff["violations"],
                    "invalid comparison or moved contacts")
            original = json.loads(base.read_bytes())
            native = json.loads((base.parent / "source.json").read_bytes())
            for row, old in zip(source["midpoints"], native["midpoints"]):
                require(row["contacts"] == old["contacts"], "subframe contact changed")
            # A single keyed Y channel translates both endpoints; no other measured change.
            for endpoint in ("head", "tail"):
                old = original["frames"][1]["bones"]["Forearm.L"][endpoint]
                current = frames[1]["bones"]["Forearm.L"][endpoint]
                close(current[1] - old[1], .2 if name == "short" else .5)
                old[1] = current[1]
            require(original == measured, "unexpected second edit")
        results[name] = {"status": required, "blend_sha256": source_hash, "clip_sha256": digest(clip),
                         "source_sha256": digest(receipt), "report_sha256": digest(report)}
    return {"schema": "ark.motion-physics-smoke.v1", "spec_sha256": spec_hash, "cases": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender")
    parser.add_argument("--out", type=Path, required=True, help="new directory")
    args = parser.parse_args()
    manifest = exercise(args.blender, args.out)
    with (args.out / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
    print(json.dumps({case: row["status"] for case, row in manifest["cases"].items()}))
