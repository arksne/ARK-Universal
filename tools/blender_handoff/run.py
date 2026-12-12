"""Export a trusted skinned mesh and check its GLB in a fresh Blender process."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from measure import validate_frames


HERE = Path(__file__).resolve().parent


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="create the two-bone ribbon control")
    mode.add_argument("--blend", type=Path, help="trusted source .blend (never re-saved)")
    parser.add_argument("--mesh", help="mesh object name")
    parser.add_argument("--armature", help="armature object name")
    parser.add_argument("--frames", nargs="+", type=int, help="ordered source samples, including clip ends")
    parser.add_argument("--out", type=Path, required=True, help="new output directory (must not exist)")
    parser.add_argument("--blender", default=os.environ.get("ARK_BLENDER_EXE") or "blender",
                        help="Blender executable (default: ARK_BLENDER_EXE or blender on PATH)")
    args = parser.parse_args(argv)
    if args.demo:
        if any(x is not None for x in (args.mesh, args.armature, args.frames)):
            parser.error("--demo supplies its own object names and frames")
        args.mesh, args.armature, args.frames = "Ribbon", "Rig", [1, 7, 13]
    elif not (args.mesh and args.armature and args.frames):
        parser.error("--blend requires --mesh, --armature and --frames")
    try:
        validate_frames(args.frames)
    except ValueError as error:
        parser.error(str(error))
    return args


def digest(path):
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"expected non-empty regular file: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require_fields(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing handoff document: {path.name}")
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"expected an object in {path.name}")
    for key, wanted in expected.items():
        if type(value.get(key)) is not type(wanted) or value[key] != wanted:
            raise ValueError(f"{path.name}: unexpected or missing {key}")


def handoff(args):
    def blender(script, *options):
        cmd = [args.blender, "-b", "--factory-startup", "--disable-autoexec", "-t", "1",
               "--python-exit-code", "1", "-P", str(HERE / script), "--", *map(str, options)]
        try:
            subprocess.run(cmd, check=True, timeout=300, stdout=sys.stderr)
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"{script} failed (exit {exc.returncode}); see Blender log on stderr") from exc
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"{script} timed out after 300 seconds") from exc

    out = args.out.absolute()
    blend = out / "fixture.blend" if args.demo else args.blend.resolve(strict=True)
    if blend.suffix.lower() != ".blend" or (not args.demo and not blend.is_file()):
        raise ValueError("expected a trusted .blend file")
    out.mkdir(parents=True, exist_ok=False)
    if args.demo:
        blender("make_fixture.py", "--blend", blend)

    glb, source, report = out / "asset.glb", out / "source.json", out / "report.json"
    blend_hash = digest(blend)
    blender("export_skinned_glb.py", "--blend", blend, f"--mesh={args.mesh}",
            f"--armature={args.armature}", "--glb", glb, "--source", source, "--frames", *args.frames)
    bindings = {"blend_sha256": blend_hash, "glb_sha256": digest(glb)}
    source_hash = digest(source)
    require_fields(source, {"schema": "ark.skinned-glb.v1", "frames": args.frames, **bindings})
    if digest(blend) != blend_hash:
        raise ValueError("source blend changed during export")

    blender("verify_skinned_glb.py", "--glb", glb, "--source", source, "--report", report)
    if (digest(blend) != blend_hash or digest(glb) != bindings["glb_sha256"]
            or digest(source) != source_hash):
        raise ValueError("handoff files changed during verification")
    require_fields(report, {"schema": "ark.skinned-glb.verification.v1", "pass": True,
                            "frames": args.frames, "source_sha256": source_hash, **bindings})
    return {"pass": True, "glb": str(glb), "report": str(report),
            "frames": args.frames, "glb_sha256": bindings["glb_sha256"]}


def main(argv=None):
    args = parse_args(argv)
    try:
        result = handoff(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"pass": False, "error": str(error)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
