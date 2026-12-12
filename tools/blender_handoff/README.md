# Check a skinned GLB in Blender

Use this local, standalone tool to find lost skin weights or a clip that turns into rigid motion on export. It measures a **trusted** saved scene, exports just the selected mesh and armature, then imports the GLB into a new, empty Blender process. No MCP server, live scene, online service or extra Python packages are required.

## Try it

Use Python 3.12 and Blender with its glTF importer/exporter enabled. Tested with Blender 4.3.2 in background mode. Run from the repository root. If Blender is not on PATH, set `ARK_BLENDER_EXE` or pass `--blender "C:\path to Blender\blender.exe"`.

```powershell
python tools/blender_handoff/run.py --demo --out ../ark-ribbon-check
```

The demo creates an original two-bone ribbon and checks frames 1, 7 and 13 of its bend. To check every frame of this same clip using the **custom input** path:

```powershell
python tools/blender_handoff/run.py --blend ../ark-ribbon-check/fixture.blend --mesh Ribbon --armature Rig --frames 1 2 3 4 5 6 7 8 9 10 11 12 13 --out ../ark-ribbon-all
```

For your own file, replace the path, object names and frame list. Use a **new output directory** for every invocation. The source is not re-saved. Only open files you trust: factory startup and disabled script auto-execution are not a sandbox.

## What the result means

- Exit **0** with JSON `"pass": true` on stdout means the sampled checks passed. Blender logs go to stderr. Any nonzero exit is a failure. A partial directory may remain for diagnosis; don't treat an exported file alone as a pass. The timeout is five minutes per Blender invocation.
- `asset.glb` is the export. `source.json` records measurements and SHA-256 of the input scene and GLB. `report.json` binds the scene, GLB and source JSON hashes, recording the comparison or its failure if verification reached that point. `fixture.blend` is only created by `--demo`. These files contain geometry and names; review before sharing.
- The checker matches triangulated surfaces by rest position and UV, allowing vertex reordering and identical splits. It checks material names and face assignments, winding, bone hierarchy, normalized joint weights, sampled world positions and bounds. Tolerances: `1e-4` Blender units for positions and bounds, `1e-5` for UV and weights. At least one sampled distance from an extremal vertex must change by more than `1e-4` Blender units. This rules out simple translation, but does not identify the cause of motion: scale or shape keys can also change distances. Timing is relative: source 1/7/13 can return as 0/6/12.

## Supported slice

Save in Object Mode. Use one selectable surface mesh parented to one selectable armature in the active view layer. Use linear skinning with normalized vertex groups, at least two joints, one UV map, assigned materials, no loose vertices and no modifiers that reorder or change vertices. Ambiguous rest-position/UV matches are rejected. Use integer fps with `fps_base = 1`. Avoid shape keys and animated scale when evaluating skin motion.

The tool bakes one scene clip from the first to the last requested frame. Give 3–64 strictly increasing sample frames in the range 0–1,048,574 spanning at most 4,096 frames inclusive. Include poses that visibly change the shape. Comparisons cover the **requested frames**, not arbitrary intermediate times. They do not certify rendered appearance, material graphs, texture fidelity, Roblox Studio import, or general animation compatibility.

Portable tests use synthetic measurements and process doubles, not Blender:

```powershell
python -B -m unittest discover -s tools/blender_handoff -p "test_*.py" -v
```
