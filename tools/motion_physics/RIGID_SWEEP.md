# Guard a key correction between samples

The [default repair](REPAIR.md) checks the selected skin regions at every
1/64 frame and at additional times you request. A fast twist can still hide
between those probes. Add **`--require-rigid-sweep`** if each selected
region moves as a rigid part on one bone. The original support, contact,
lock, capsule and sampled surface checks still have to pass. There is no
fallback to a sampled approval when the new check is inconclusive.

## Try it

Use Python 3.12 and Blender **4.3.2**. From the repository root, run the
original control and then use its source and search spec to repeat the
guarded repair. Use unused paths on a local filesystem that supports hard
links. Set `ARK_BLENDER_EXE` or add `--blender PATH` if needed.

```powershell
python -B tools/motion_physics/blender_rigid_smoke.py --out ../ark-sweep-demo
python -B tools/motion_physics/repair_key.py --require-rigid-sweep --blend ../ark-sweep-demo/source.blend --motion-profile tools/motion_physics/examples/repair_motion.json --surface-profile tools/motion_physics/examples/repair_surface.json --spec ../ark-sweep-demo/guarded-spec.json --out ../sweep-copy.blend --report ../sweep.json
```

Use only trusted, self-contained scenes and a trusted executable. Disabled
auto-execution is not a sandbox. The demo deliberately saves examples of
**unsafe sampled edits** for comparison. For its guarded result, open
`guarded.blend`, not `sampled.blend`.

| Frame-11 local X shift | What the control shows |
|---|---|
| 64.1 mm | Clear at 129 regular samples. The extra check finds a transverse sleeve/torso crossing at 10.423828125, replayed on the sampled copy. |
| 64.11 mm | No observed crossing, but too close to prove separation within the budget. UNKNOWN, not a collision claim. |
| **80 mm** | Selected. 13 adaptive probes delimit 12 intervals covering frames 10–12. The rigid model retains at least 2.10 mm separation after allowances. The minimum sampled support margin is 14.50 mm. |
| 120 mm | Rejected before the sweep: the support margin is only 5.50 mm, below the required 10 mm. |

The demo also reverses an unwrapped twist and checks that no scene is
produced when the only edit fails. A separate unsupported take contains a
fast excursion on fractional keys. The sampled edit passes, yet a separate
[surface check](SURFACE.md) at 10.0546875 witnesses a crossing with
20.625 mm of **X-bound overlap**, not a penetration-depth measurement.
The guard returns UNKNOWN for that motion and for a Preserve Volume skin.
It does not infer these collisions from unsupported input.

For that fast excursion, [`--require-keyed-sweep`](KEYED_SWEEP.md) instead
checks the actual key times and neighboring midpoints on the input and
every trial. It rejects the 20.625 mm example with the intersecting faces
and can approve a separate synchronized fractional-key correction.

## Read the evidence

Without the flag the original request, behavior and `ark.motion-repair.v1`
report are unchanged. With it, expect `ark.motion-repair.rigid.v1` and
`coverage.rigid_sweep_required: true`. Look up `selected_index` by the
candidate's `index`. Read each candidate's `rigid_sweep`:

- `null`: an earlier check failed; no sweep ran.
- **PASS:** `leaves` partition the full window into
  `[first, last, direction, lower_margin_m]`. The direction points from
  region one to region two. `min_margin_m` here is a conservative lower
  bound on model separation, **not** a measured closest distance, the COM
  margin or a skin buffer borrowed from the capsule profile.
- **FAIL:** inspect `witness.frame` and `witness.evidence` for a native
  crossing, the two polygon IDs, a world point and the intersecting
  triangles. A failure of the separation bound alone never implies a hit.
- **UNKNOWN:** inspect `reason` and, when available, `unresolved_interval`.
  The model or precision may be unsuitable, or a work limit was reached.
  Keep the source and inspect the real motion. Do not drop the flag to
  turn an unverified take into a verified one.

Only top-level PASS (exit 0) publishes an edited scene. Selection still
uses the smallest passing stored scalar change, followed by input order.
The winner must reproduce its full sweep receipt from the exact saved copy
in a new Blender process. With no winner, a sweep UNKNOWN gives top-level
UNKNOWN, otherwise the existing FAIL / NOT_APPLICABLE rules apply (exit 1,
report only). Invalid input, malformed evidence, inconsistent replay, I/O
errors or timeouts are errors (exit 2); do not consume partial files.

## Scope of the bound

In addition to the [repair restrictions](REPAIR.md), use:

- A 2–3 interval window within ±1024 frames. Each moving channel of either
  selected bone must have synchronized LINEAR keys on every integer in the
  window, no fractional keys and CONSTANT extrapolation. Local translation
  is bounded to ±1 m per axis. At most one XYZ Euler axis per bone may turn,
  within ±2 × float32(π) radians, without shortest-path wrapping. Static
  identity quaternions are also accepted.
- Two distinct unconstrained, unparented, unit-scale deform bones with
  axis-aligned rest bases and local location; one must be the edit target.
  Use translation-only, unparented armature and mesh objects. Object
  translations, bone pivots and local mesh coordinates must fit within
  ±10 m per axis. Each padded region radius is limited to 10 m.
- At most 512 explicit triangles per region. Every selected vertex must
  have one weight of 1 on its region's bone. Use one plain Armature
  modifier, vertex groups only. No masks, envelopes, dual quaternions,
  multi-modifiers, shape keys, bendy segments or blended skinning.

For a vertex with pivot radius at most `R`, the deviation from its endpoint
chord over a linear translation plus a constant-speed angular change `d`
is bounded by `R * d² / 8`. This follows from the linear interpolation
error bound on each unit projection: the projected second derivative on
the normalized interval has magnitude at most `R * d²`. For each interval
the checker seeks one common directed separating axis at both ends. The
endpoint gaps bound every interpolated vertex pair and therefore their
triangles. It subtracts both curvature bounds and a fixed **20 µm per
region** before accepting a strictly positive margin.

The model uses the stored keys, rest vertices, pivots and offsets. Probes
compare native evaluated vertices with model positions, requiring agreement
within 10 µm. The checker uses 13 fixed axes in both directions and exact
rational projection arithmetic on the supplied coordinates. It splits
unresolved spans up to 12 times per branch, with 1,025 probes and 2 million
cumulative region vertices at most. The smoke test checks each reported
direction and lower bound against 257 independent box poses per interval.

This bounds **the specified rigid motion model**, not every floating-point
evaluation by Blender. In particular Blender may snap close times to a key;
synchronizing channels avoids combining different progress parameters.
Native corroboration remains sampled. There is no general continuous test
for deformable meshes, continuous weight or contact proof, coverage of
other regions, or guarantee about rendering or playback in another engine.
