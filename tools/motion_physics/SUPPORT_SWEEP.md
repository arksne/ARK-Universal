# Keep a sleeve correction from tipping the load or sliding a foot

A correction can clear the torso, pass every sampled balance check and
still shift too much weight between two probes. Use **`--require-support-sweep`**
with [one-key repair](REPAIR.md) when you need an interval check for
the **declared static support model**. This mode includes all
[keyed checks](KEYED_SWEEP.md). Choose one mode; do not combine flags.
The sampled, rigid-only and keyed modes are unchanged.

If you only need to inspect the take, [run the support audit](SUPPORT_AUDIT.md) instead. It needs no mesh, editable key or collision and saves no scene. This page describes the additional gate during repair.

## Try it on an original Blender control

Use Python 3.12 and Blender **4.3.2**, a trusted executable, a self-contained
trusted scene and new paths on a local filesystem supporting hard links.
The scripts disable auto-execution but are not a sandbox. Set
`ARK_BLENDER_EXE` or add `--blender PATH` if needed. From the repository root:

```powershell
python -B tools/motion_physics/blender_support_smoke.py --out ../ark-support-demo
python -B tools/motion_physics/repair_key.py --require-support-sweep --blend "../ark-support-demo/source safe.blend" --motion-profile ../ark-support-demo/loaded-motion.json --surface-profile tools/motion_physics/examples/repair_surface.json --spec ../ark-support-demo/spin-spec.json --out ../checked-support.blend --report ../checked-support.json
```

Inspect **`safe.blend`**. The demo deliberately saves unsafe comparison
copies named `keyed-*.blend`. These pass the older sampled support check,
not this one. The fixtures exaggerate the motion to isolate each failure;
the masses are not anatomical estimates.

| Control | What the extra check changes |
|---|---|
| `load` | A 20 kg load turns through a full circle. Keys and midpoints show 16 mm of clearance. At frame 10.9912109375 the projected center of mass (COM) is **16 mm outside** support. The search stops on the original. |
| `foot` | A sole turns twice between two keys. The origin stays fixed, but a marker moves **407.92 mm** from its anchor at the same hidden time. The search stops on the original. |
| `arc` | The original has a support bound above 19.58 mm. Reversing a loaded arm's swing clears the sleeve. The edited take appears to retain 11 mm of margin, but at **10.9970703125** the measured margin is **3.50 mm**, below the required 10 mm. The correction is rejected. |
| `safe` | Moving the spinning load 15 cm inward makes the reversal viable. Keyed support shows 46 mm; the model retains **at least 11.51 mm** across 14 pieces. The smoke runs 3,598 analytic comparisons, checks 16 additional native times and replays the saved copy. |
| `reserve` / `choice` | An 80 mm shift clears the requested margin by only 10 µm at the peak: no observed violation, but insufficient reserve. That trial is UNKNOWN. With a 76 mm option, only the smaller passing edit is saved. |

## A foot changes support during an ordinary reach

Use the same demo directory with the [partial sole profile](examples/partial_sole.json).
The left sole supports the reach only up to X = 95.3 mm before frame 11.
The full patch, extending to X = 100 mm, starts at frame 11. The markers
are deliberately fixed: this tests the declared timing, not foot detection.

```powershell
python -B tools/motion_physics/repair_key.py --require-support-sweep --blend "../ark-support-demo/source ordinary.blend" --motion-profile tools/motion_physics/examples/partial_sole.json --surface-profile tools/motion_physics/examples/repair_surface.json --spec ../ark-support-demo/choice-spec.json --out ../sole.blend --report ../sole.json
```

The 80 mm shift has a sampled margin of 10.925 mm. At frame **10.9921875**,
before the full patch can help, the actual margin is only **9.94 mm**.
The checker rejects that trial and saves the 76 mm shift (input index 1),
with a lower bound of **10.68 mm**. Check its two leaves: the first uses
only `Foot.L.edge`, the second only `Foot.L.flat`. Both patches are active
at the shared instant, not throughout either span.

## What is bounded

Use the existing [motion profile](BLENDER.md). Assign `kg` and a
head-to-tail `fraction` to each contributing bone, including carried
loads. Declare the planted intervals and ordered local sole markers.
Mass means **segment mass**, not skin weight. Each marker is anchored at
its actual measured world position at the inclusive start of its plant.
Changing another contact does not reset an existing anchor. A later,
separate plant of the same ID gets a new anchor.

For a span `[a,b]` between cuts, use only contacts with
`start <= a` and `end >= b`. A foot that touches down only at `b` cannot
support the preceding motion. At the exact cut, the native check uses
all inclusive contacts. The support region is the **fixed XY convex hull
of the active anchors**, not a moving footprint. Without a nondegenerate
hull there is no support certificate. This includes flight. Drift is the
full 3D distance from each marker to its own anchor.

On one synchronized span, each modeled point translates linearly and
rotates at constant speed about a single local axis. In normalized time,
the magnitude of any unit projection of its second derivative is at most
`r * d²` for perpendicular radius `r` and unwrapped angular change `d`
in radians. Its deviation from the endpoint chord is at most `r * d² / 8`.
The COM deviation is bounded by the sum of these terms weighted by
`kg / total_kg`. A segment at fraction `f` has radius `f * bone_length`
for a local X or Z turn and zero for a Y turn
([Blender's bone tail calculation](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/armature.cc#L2868-L2875)).
An off-axis sole marker can move even when the bone endpoints do not.

- Require both endpoint COM projections inside the hull. Subtract the
  COM deviation and **20 µm** from the smaller endpoint clearance to
  the inward supporting lines. Each signed line distance is affine
  along the chord, so this gives a lower bound throughout.
- For each marker, add its own deviation and **20 µm** to the larger
  endpoint distance from its fixed anchor. Norm is convex along the
  chord. The maximum of those upper bounds must fit the drift limit.
- Use exact rational projections on the supplied coordinates, enclosing
  square roots and outward-rounded reported bounds. Bisect uncertain
  pieces without crossing a cut. A failed inequality alone is **not**
  a measured violation. Only a native probe can produce a witness.

## Scope and limits

All [rigid skin](RIGID_SWEEP.md#scope-of-the-bound), [key timing](KEYED_SWEEP.md)
and prior proxy/lock checks still apply. In particular the quarter-frame
proxy checks are **not relaxed** to admit curved tracks. Every mass or
contact bone must also be an unparented, unconstrained, unit-scale root
with a proper signed-permutation rest basis, local location and one
segment. Bone length must be in (0, 10] m, and pivot and local marker
coordinates within ±10 m per axis. Every animated component on these
roots must have a LINEAR key at **every** cut on the 1/256-frame lattice.
Use constant extrapolation, per-axis translations within ±1 m, and one
XYZ Euler axis per root within ±2 × float32(π), or a static identity
quaternion. Earlier limits, including 64 primary measurements, still apply.

At most 1,025 unique support probes, depth 12 and a 1/4096-frame time
grid. The worker compares modeled mass-segment heads and tails and active
markers to native poses within 10 µm at checked times. The reserve is a model
allowance, **not** a proof of floating-point error for all Blender
evaluations. [Blender can snap near keys](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/fcurve.cc#L2018-L2035).
This does not prove continuous native playback, pressure distribution,
friction, acceleration, dynamic stability, ground contact, arbitrary mesh
clearance or behavior after export.

## Read the receipt

`ark.motion-repair.support.v1` preserves the four original input hashes.
`coverage.keyed_profile_sha256` identifies the augmented profile used
for the native interval workers. Inspect `baseline.support_sweep` and
each candidate's `support_sweep`. A null value means an earlier gate
already blocked the take. No trial begins unless the original passes
the support checks. A candidate still has to clear the separate rigid
region check. The smallest passing edit is reopened and verified before
a new scene is published.

- **PASS:** each leaf is `[start, end, active_ids, lower_margin_m,
  upper_drift_m]`. Together they cover the entire window. `intervals`
  counts the original key spans, not the adaptive leaves.
  `support_sweep.min_margin_m` and `max_drift_m` are model bounds;
  `keyed_support` contains separate native sample measurements.
- **FAIL:** inspect `witness.frame`, `issues`, `com_m`, `margin_m`,
  `max_drift_m` and the raw `observed` pose. The checker reconstructs
  this result using independent integer-frame contact anchors.
- **UNKNOWN:** examine `reason` and `unresolved_interval` if present.
  An unsupported root, unsynchronized motion, missing support, a model
  mismatch or exhausted budget cannot approve a correction.

Only a top-level PASS with `rechecked: true` writes an edited copy
(exit 0). Other verdicts write a report only (exit 1). Invalid inputs,
inconsistent evidence and process errors are errors (exit 2). The
standard Python test suite checks the math and receipt contracts without
Blender; the native smoke above is separate.
