# Check weight and planted feet without editing an action

Run `run_support.py` on a trusted, saved Blender take, even a **bare
armature with locked channels**. Give it segment masses and the times
when each sole patch is planted. It writes one JSON report, not a
`.blend`. No mesh, crossing, candidate edit or MCP server is needed.

If the hand or sole has a moving parent, use the optional
[chain model](SUPPORT_CHAINS.md) with `--rigid-chains`. For independently
timed LINEAR channels, choose [`--independent-keys`](SUPPORT_INDEPENDENT.md)
instead, including for a moving root. The instructions
below cover the default, root-only model.

## Try two loads on the same motion

Use Python 3.12 and Blender **4.3.2** from the repository root. Use a new
local output directory on a filesystem with hard links. Set
`ARK_BLENDER_EXE` or pass `--blender PATH` if needed. These are
deliberately exaggerated, original controls, not anatomical data.

```powershell
python -B tools/motion_physics/blender_support_audit_smoke.py --out ../ark-balance
$take = "../ark-balance/locked takes/reach.blend"
python -B tools/motion_physics/run_support.py --blend $take --motion-profile tools/motion_physics/examples/support_only.json --report ../heavy-check.json
# Expected exit 1: read the failed sample and the active sole patch.
$r = Get-Content -Raw ../heavy-check.json | ConvertFrom-Json
$r.timeline.frames | Where-Object { $_.frame -eq $r.witness.frame } | Format-List
python -B tools/motion_physics/run_support.py --blend $take --motion-profile "../ark-balance/locked takes/light.json" --report ../light-check.json
```

The first sole patch reaches X = 95.3 mm. At frame 11 the full sole
reaches 100 mm. It cannot support the preceding motion retroactively.

| Control | Result |
|---|---|
| Reach, 60 kg body + 20 kg load | **FAIL.** All 129 regular 1/64-frame probes clear the required 10 mm by at least 0.25 mm. At **10.9921875** the native margin is **9.575 mm**. At 11 it is back to 13.60 mm. |
| Same saved reach, 12 kg load | **PASS.** The static model retains at least 37.68 mm. Changing the declared mass tests a different hypothesis, not an animation fix. |
| Shorter reach, original 20 kg | **PASS.** A separately authored motion retains at least 11.28 mm. The smoke checks these two passing bounds against 504 extra native observations in total. |
| Turning load | **FAIL.** 129 regular observations give a minimum of 12.045 mm, but the actual sample at **10.9970703125** has only **9.00 mm**. |
| 64 frames with a transfer and a replant | **PASS.** 127 native poses; all 63 spans covered. In a slipping variant the earliest observed violation is 69.5, before the key at 70. A gap between 24 and 25 is **UNKNOWN**, even with support at both instants. |
| Bézier channels | **UNKNOWN** if the measured poses are clear; **FAIL** if a probe confirms drift. One control moves 8 mm at frame 10.25 against a 5 mm limit. |

## Use your own take

Adapt the [complete example](examples/support_only.json). The
[current Blender motion profile](BLENDER.md) works directly:
`ark.motion-physics-blender.v1`. Keep all its fields. For this command
`capsules`, `allowed_pairs`, `locked_bones` and `locked_frames` can all be
empty lists. The profile's `linear_world_endpoints` declaration belongs to
the separate capsule checker. It is **not** evidence of straight paths
here. No collision or lock comparison is performed.

- Select the armature and inclusive integer `first` and `last`. Use
  Object Mode, Pose Position, a visible rig, one self-contained Metric
  scene, unit scale 1, downward Z gravity, 1–1000 integer FPS, and no time
  remapping. Only use trusted local scenes and executables. Disabling
  automatic scripts and opening a fresh background process do not provide
  a sandbox. Linked data, drivers, NLA and other animated owners are
  rejected. Do not rely on external simulation caches.
- In `mass_segments`, give each contributing bone its own positive `kg`
  and a head-to-tail fraction (default 0.5). Include carried loads; omitted
  tracks have no mass. These values are **not skin weights**.
- In `contacts`, use ordered bone-local XYZ markers in metres. Each ID and
  inclusive start define one plant. Its anchors are the actual start
  positions in world space, not a moving footprint. Keep a continuous plant
  intact across changes to other contacts. A later distinct plant can reuse
  the ID after a gap. Markers are checked in 3D, including vertical drift.
- Set `min_margin_m` and `max_drift_m` in `support_options` (defaults 0 and
  0.005 m). The signed margin is positive inside the fixed XY convex hull
  of active anchors, negative outside. Contacts and their timing are
  supplied, not inferred. A gap or a zero-area hull cannot establish support.

## Read the report before changing anything

Only the top-level `status` in `ark.support-audit.v1` is the verdict.

- **PASS / exit 0:** every modeled interval is covered and every mandatory
  native observation agrees. `sweep.leaves` lists [start, end, active IDs,
  lower margin, upper drift]. `sweep.min_margin_m` and `max_drift_m` are
  conservative model bounds, not estimated native extrema.
- **FAIL / exit 1:** `witness` gives the earliest **measured** violation,
  not the first instant of failure. Read its frame, active contacts, COM,
  margin, drift, issues and raw observation. A real violation takes priority
  over missing coverage elsewhere. The adaptive search checks cuts before
  midpoints, so its own `sweep.witness` can be later.
- **UNKNOWN / exit 1:** no measured violation but insufficient evidence.
  Inspect `reason`, `timeline.gaps`, `model_reason` and, where present,
  `sweep.unresolved_interval`. A null sweep means the model was ineligible.
  `CLEAR_AT_SAMPLES` is **not** approval. Neither FAIL nor UNKNOWN carries
  a partial passing certificate.
- **Exit 2:** invalid data, inconsistent evidence or process/I/O error.
  Reports are created exclusively, never overwritten. Do not consume an
  existing report after a failed invocation.

`timeline.frames` lists each observation in chronological order with
`frame`, `time_s` relative to `first`, and its source. Look at
`contact_drifts` for the worst zero-based marker per plant and the vector
from the marker back to its anchor. `timeline.plants` lists the anchors;
`gaps` lists unsupported open intervals separately. On two suitable
coplanar patches, `vertical_share_bounds` gives feasible static fractions,
not measured forces. `delta_com_xy_m` is a target for the **aggregate**
COM, not a displacement to apply to a bone. In the heavy example 0.425 mm
inward would only reach the threshold at the witness, not fix the span.
Shorten the reach or adjust a counterweight in a copy and rerun. Check
[actual surfaces](SURFACE.md) and [locks](README.md) independently.

## Coverage and replay

The first Blender process reads the saved action. `cuts` is the union of
all in-window action keys and integer frames. The normal grid adds every
adjacent midpoint. The adaptive search can add points between them.
The second fresh process gets the original inputs and **only a list of
times**. It remeasures all of them, including the anchors and any witness.
The caller compares the raw poses, channels, model and scene identity,
reconstructs the timeline, and repeats the interval computation. Neither
worker supplies the verdict. `rechecked` records this replay, not success.

The report includes original input SHA-256 values, native and replay
receipt hashes, selected model roots, measured `observations` and the
effective masses, contacts and options. Standard output includes the report
SHA-256. Hashes bind exact bytes; they do not authenticate an author.
Keep the two inputs to rerun. Reports contain project data.

- For a bound: 2–64 cuts in ±1024 frames, on the 1/256-frame grid, including
  every integer. Every animated component of a contributing root needs a
  LINEAR key at every cut. One legacy, non-cyclic action, no modifiers,
  unparented unit-scale roots, signed-permutation rest bases, local translation
  and a single XYZ Euler axis per root. See the
  [model, derivation and limits](SUPPORT_SWEEP.md#what-is-bounded).
  This standalone path needs no skin or editable key. The separate repair
  path keeps its original short window and its own proxy and surface gates.
- The model uses a 20 µm reserve, 10 µm native agreement check, depth 12,
  up to 1,025 adaptive observations including cut points and a 1/4096-frame
  minimum grid. This is **not a bound on Blender floating-point evaluation
  at every instant**, dynamic stability, friction, contact pressure or an
  exported animation.
- Diagnostics cover 2–600 integer frames and at most 1,088 observations.
  Over 64 cuts, or off the model lattice, only diagnostics are available.
  Keep all native cuts and midpoints when representable and within budget.
  Above 544 cuts or with an inexact midpoint, measure cuts only. Above
  1,088 cuts or with an unrepresentable cut, measure integers only.
  Inspect `coverage.fixed_times`, `coverage.sweep_options` and `adaptive`. No fallback can pass.
- Limits include 1,536 action channels, 32,768 stored keys, 128 profiled
  bones, 600 plants, 128 simultaneously active markers, 16 MiB per JSON
  and 180 seconds per Blender launch. Use a shorter take if needed; cutting
  through a continuing plant resets its start, so a fragment alone cannot
  establish drift across the original plant.

Windows portable tests cover contracts and analytic controls, not Blender:

```powershell
python -B -m unittest discover -s tools/motion_physics -p "test_*.py" -v
```
