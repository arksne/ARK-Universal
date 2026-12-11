"""Smoke-test two PUBLIC, trusted control GLBs; never run participant code."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
VARIANTS = ("complete", "no-tab")
TAB = {"tab.center", "tab.top.left", "tab.top.right"}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def controls(root):
    import bpy

    def box(name, x0, x1, y0, y1, z0, z1):
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        obj.name = name
        # Deliberately retain nonidentity node transforms across export.
        obj.location = ((x1+x0)/2000, (y1+y0)/2000, (z1+z0)/2000)
        obj.scale = ((x1-x0)/1000, (y1-y0)/1000, (z1-z0)/1000)
        return obj

    # Four touching rails leave the 50 x 10 through-slot genuinely empty.
    box("front", -80, 80, -45, -29, 0, 10)
    box("rear", -80, 80, -19, 45, 0, 10)
    box("left", -80, -65, -29, -19, 0, 10)
    box("right", -15, 80, -29, -19, 0, 10)
    tab = box("tab", -52, -28, 36, 40, 10, 28)

    # Open annular cup wall; the base supplies its floor.
    count = 64
    verts, faces = [], []
    for r, z in ((18, 10), (18, 58), (14, 58), (14, 10)):
        for i in range(count):
            a = math.tau * i / count
            verts.append((r*math.cos(a)/1000, r*math.sin(a)/1000, z/1000))
    for ring in range(4):
        lo, hi = ring*count, ((ring+1) % 4)*count
        for i in range(count):
            j = (i+1) % count
            faces.append((lo+i, lo+j, hi+j, hi+i))
    mesh = bpy.data.meshes.new("annulus")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    cup = bpy.data.objects.new("cup", mesh)
    bpy.context.collection.objects.link(cup)
    cup.location = (0.042, 0.008, 0)

    for variant in VARIANTS:
        if variant == "no-tab":
            bpy.data.objects.remove(tab, do_unlink=True)
        status = bpy.ops.export_scene.gltf(filepath=str(root / (variant + ".glb")),
                                           export_format="GLB", export_animations=False)
        if status != {"FINISHED"}:
            raise RuntimeError("GLB export did not finish")


def measure(root, variant):
    import bpy
    from mathutils.bvhtree import BVHTree
    from desk_organizer import probe_points

    status = bpy.ops.import_scene.gltf(filepath=str(root / (variant + ".glb")))
    if status != {"FINISHED"}:
        raise RuntimeError("GLB import did not finish")
    graph = bpy.context.evaluated_depsgraph_get()
    vertices, triangles = [], []
    for instance in graph.object_instances:
        obj = instance.object
        if obj.type != "MESH":
            continue
        mesh = obj.to_mesh()
        try:
            mesh.calc_loop_triangles()
            offset = len(vertices)
            world = instance.matrix_world.copy()
            vertices.extend(tuple(world @ v.co) for v in mesh.vertices)
            triangles.extend(tuple(offset+i for i in t.vertices) for t in mesh.loop_triangles)
        finally:
            obj.to_mesh_clear()
    if not triangles or not all(math.isfinite(n) for v in vertices for n in v):
        raise ValueError("expected nonempty finite imported triangle geometry")
    tree = BVHTree.FromPolygons(vertices, triangles, all_triangles=True)
    bounds = [[fn(v[axis] for v in vertices)*1000 for axis in range(3)] for fn in (min, max)]
    hits = []
    for name, x, y in probe_points():
        point, _, _, _ = tree.ray_cast((x/1000, y/1000, 0.080), (0, 0, -1))
        hits.append({"id": name, "z": None if point is None else point.z*1000})
    measured = {"schema": "desk-organizer-v1/measurements-1", "units": "mm",
                "bounds": bounds, "hits": hits}
    with (root / (variant + ".json")).open("x", encoding="utf-8", newline="\n") as f:
        print(json.dumps(measured, sort_keys=True, allow_nan=False), file=f)


def receipt(root, version):
    from desk_organizer import score

    data = [json.loads((root / (v + ".json")).read_text(encoding="utf-8")) for v in VARIANTS]
    good, bad = (score(d) for d in data)
    if good != {"status": "sampled_pass", "mismatches": []} or (
        bad["status"] != "sampled_fail" or set(bad["mismatches"]) != TAB
    ):
        raise ValueError(f"unexpected control verdicts: {good}, {bad}")

    def close(a, b):
        return a is b if a is None or b is None else math.isclose(a, b, abs_tol=0.001, rel_tol=0)
    for a, b in zip(data[0]["bounds"], data[1]["bounds"]):
        if not all(close(x, y) for x, y in zip(a, b)):
            raise ValueError("bounds changed when the tab was removed")
    before, after = ({h["id"]: h["z"] for h in d["hits"]} for d in data)
    changed = {key for key in before if not close(before[key], after[key])}
    if changed != TAB or not all(close(before[k], 28) and close(after[k], 10) for k in TAB):
        raise ValueError(f"unexpected control differences: {changed}")
    return {"test": "public_glb_geometry_controls", "blender": version, "trial_status": "NOT_RUN",
            "script_sha256": sha256(HERE), "scorer_sha256": sha256(HERE.with_name("desk_organizer.py")),
            "files_sha256": {name: sha256(root / name) for v in VARIANTS
                             for name in (v+".glb", v+".json")},
            "probe_count": len(before), "controls": dict(zip(VARIANTS, (good, bad))),
            "changed_heights_mm": {k: [before[k], after[k]] for k in sorted(changed)}}


def run(blender):
    with tempfile.TemporaryDirectory(prefix="ark-glb-controls-") as temp:
        root = Path(temp).resolve()
        for variant in ("generate", *VARIANTS):
            subprocess.run([blender, "--background", "--factory-startup", "--disable-autoexec",
                            "--threads", "1", "--python-exit-code", "1", "--python", str(HERE),
                            "--", variant], cwd=root, check=True, timeout=120)
        version = subprocess.check_output([blender, "--version"], text=True, timeout=30).splitlines()[0]
        print(json.dumps(receipt(root, version), indent=2))


if __name__ == "__main__":
    if "--" in sys.argv:
        import bpy
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(HERE.parent))
        bpy.ops.wm.read_factory_settings(use_empty=True)
        [variant] = sys.argv[sys.argv.index("--")+1:]
        if variant == "generate":
            controls(Path.cwd())
        elif variant in VARIANTS:
            measure(Path.cwd(), variant)
        else:
            raise ValueError("expected one public control name")
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--blender", default="blender", help="Blender executable (PATH or absolute path)")
        run(parser.parse_args().blender)
