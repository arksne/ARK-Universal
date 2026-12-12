# Catch a sleeve crossing the torso between keys

A bone can twist without moving either endpoint. A capsule around the bone then follows exactly the same path even when the sleeve cuts into the chest. Run this optional Blender check **even if the [body proxies](BLENDER.md) pass**. It measures one pair of evaluated triangle regions at specified times. It never edits the scene or replaces the weight, support, lock or swept-capsule checks.

## Reproduce a missed crossing

Use Python 3.12 and Blender 4.3.2, from the repository root. Set `ARK_BLENDER_EXE` or pass `--blender` if Blender is not on PATH. Use a fresh output directory.

```powershell
python -B tools/motion_physics/blender_surface_smoke.py --out ../ark-skin
```

The smoke builds original, deliberately simple skins, reopens each saved scene in fresh Blender processes and compares the measured samples to an independent rectangle calculation for these upright boxes. The command succeeds only when the expected successes, failures, uncertainties and refusals agree. Look for `manifest.json` written last.

| Take | Bone proxies | 9 samples, every ¼ frame | 33 samples, every 1/16 frame |
|---|---|---|---|
| `wide` | PASS | 2 intersecting samples | 10 intersecting samples |
| `narrow` | PASS | 9 separated | 33 separated |
| `detour` | PASS | 9 separated | 33 separated |
| `separate` (two objects) | PASS | 2 intersecting samples | Not run |
| `nested` | FAIL | 2 UNKNOWN | 8 intersecting samples, 6 UNKNOWN |

The first four clips have **identical sampled bone and foot tracks** with 15 cm of proxy clearance. The wide sleeve intersects the torso at 10.5 and 11.5 but not at 10, 11 or 12. The authored detour changes the middle forearm twist from +180° to −180°, reversing its route without moving the locked start or end surfaces. The 80 kg test rig keeps a 10 cm static support margin and zero marker drift. No correction was generated automatically.

For `nested`, the sleeve is completely inside the torso at 10.5. **Zero triangle crossings at that instant does not mean clear.** The finer grid catches entry and exit. Neither grid constitutes continuous coverage.

## Check a saved take

This command intentionally exits **1** for the wide sleeve:

```powershell
python -B tools/motion_physics/run_surface.py --blend ../ark-skin/fixtures/wide.blend --profile ../ark-skin/fixtures/joined.json --report ../wide-surface.json
```

For your own trusted scene, change the paths and save a profile like this as a regular UTF-8 `.json` file (16 MiB maximum, no duplicate or extra fields):

```json
{
  "schema": "ark.surface.profile.v1",
  "regions": [
    {"object": "Suit", "material": "Torso"},
    {"object": "Suit", "material": "Sleeve"}
  ],
  "frames": [10, 10.25, 10.5, 10.75, 11, 11.25, 11.5, 11.75, 12]
}
```

- Declare exactly two regions. On one mesh, choose two distinct material names in unique mesh-data slots. The selected faces cannot share vertices: exclude the joint seam. For two different meshes, `[{"object":"Torso"},{"object":"Sleeve"}]` selects both entire surfaces; either may also be narrowed by material. Use exact, nonblank names up to 128 UTF-8 bytes.
- Choose 1–64 strictly increasing frame numbers within the saved range and ±1,000,000. Include fast twists, changing contacts and suspect subframes. The measured time must agree within `1e-6` frame, retain its integer boundaries and not collapse onto another sample.
- Use visible non-instancing meshes in Object Mode on the active view layer, Metric scale 1, integer FPS and no time remapping. Only enabled Armature modifiers with Pose Position, or no modifiers, are supported. Face membership and triangle identities must stay fixed. Duplicate faces, repeated face vertices and edges shared by more than two faces are rejected. This is not a watertightness test.
- Limits: 32,768 vertices and 16,384 triangles per selected object, 1–4,096 triangles per region, world coordinates within ±10,000 m. The kernel budgets up to 1,000,000 triangle-pair bounding-box tests and 4,096 exact candidate tests per sample. Blender has a 180-second timeout.
- Use self-contained copies, not linked libraries or external dependencies. Factory startup and disabled script auto-execution are **not a sandbox**. Reports include names and measured geometry; inspect before sharing.

## Read the evidence

`run_surface.py` requires a **new** report path in an existing directory. The `ark.surface.report.v1` report records the scene and Blender version, SHA-256 of both input files, region order and per-sample times, world bounds, topology and geometry hashes. Standard output gives the exact report SHA-256 and lists failed and unresolved frames. Hashes identify bytes, not who authored them.

- **0 / PASS**: every sampled pair strictly separates along at least one of 13 fixed directions (XYZ and diagonals). `surface.separating_axis` points from region one towards region two; it is not a distance or suggested edit.
- **1 / FAIL**: at least one pair of triangle interiors crosses transversely. Inspect `samples[].face_indices` (zero-based mesh polygons), `surface.triangle_indices` (region-local), `surface.witness_m` (world XYZ) and `witness_triangles_m`. The launcher replays that first crossing per failed sample on the recorded triangles. Predicates are exact for the supplied numbers, not for ideal geometry before Blender rounding. The witness is a rounded point, not a penetration depth.
- **1 / UNKNOWN**: no crossing proved but separation unresolved at one or more samples. This includes possible containment, tangency, coplanarity, degeneracy or exhausted budgets. A proven crossing takes precedence. Increase sampling around a suspect time and inspect unresolved geometry.
- **2**: invalid input, unsupported setup, worker, receipt or I/O error. No usable verdict. Ignore partial outputs after a write failure.

When comparing takes, match `blend_sha256` to the [pose sampler's](BLENDER.md) `source.json` for **each** take. Check the pose report against its own clip and profile and rerun with the original clip as baseline. Keep both results: **never upgrade a proxy FAIL or UNKNOWN because the sampled surface passes**, or vice versa. Neither check certifies unselected parts, every instant, clearance margins on the skin, full-volume containment, rendered appearance or game playback.
