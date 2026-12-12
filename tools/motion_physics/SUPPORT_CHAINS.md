# Check a carried load or planted foot through its parent joints

Use `run_support.py --rigid-chains` for a saved Blender rig when the **parent**
moves a profiled bone. A hand can turn back toward the body while the shoulder
is still carrying it outward. Even a mass at the hand's pivot can move between
two apparently safe poses. The checker follows the ancestors without assigning
them extra mass, editing keys or requiring a mesh.

This is an opt-in model for the [read-only support audit](SUPPORT_AUDIT.md).
The default root-only audit and the [key-repair gate](SUPPORT_SWEEP.md)
keep their own scope. A chain result cannot authorize a repair.
For independently timed LINEAR channels select
[`--independent-keys`](SUPPORT_INDEPENDENT.md) **instead** of `--rigid-chains`;
do not insert extra keys just to synchronize the tracks.

## Compare two loads on one locked take

Use Python 3.12, Blender 4.3.2, trusted local inputs and new output paths.
Run from the repository root; set `ARK_BLENDER_EXE` if needed. The smoke
creates original diagnostic rigs and a separate native measurement. These
are exaggerated controls, not estimates of human anatomy.

```powershell
python -B tools/motion_physics/blender_support_chains_smoke.py --out ../ark-chains
$d = "../ark-chains/locked takes"
python -B tools/motion_physics/run_support.py --rigid-chains --blend "$d/elbow.blend" --motion-profile "$d/heavy.json" --report ../elbow-heavy.json
# Expected exit 1. Inspect the actual observation and its parent motion.
$r = Get-Content -Raw ../elbow-heavy.json | ConvertFrom-Json
$r.witness | Format-List
$r.chains.Load.parent
$r.chains.Shoulder.angles
python -B tools/motion_physics/run_support.py --rigid-chains --blend "$d/elbow.blend" --motion-profile "$d/light.json" --report ../elbow-light.json
```

- **20 kg load, 60 kg torso:** the default audit returns UNKNOWN. Its nine
  measurements at the cuts and midpoints and a separate uniform grid of
  129 measurements all show at least 11.97 mm of support margin. Following
  the two turning links finds a **FAIL at frame 10.9970703125**: the
  measured margin is 9.00 mm, short of the required 10 mm. The load tip
  is 364 mm out, placing one quarter of that distance (91 mm) on the
  aggregate center of mass (COM). The sole ends at 100 mm.
- **12 kg on the identical motion:** the model retains **at least 20.41 mm**
  over every span. This tests a different load, not a correction. For the
  original 20 kg, bringing just the tip 4 mm inward would recover about
  1 mm of COM clearance at that instant, not prove the rest of the reach.
- **Rolled three-link rig:** three different rotation axes, a translated
  shoulder, an offset child and a separately parented foot retain at least
  52.14 mm of modeled margin. In a variant the heel lifts the sole by
  **8 mm** at frame 11, exceeding 5 mm despite zero horizontal drift.
- **Unsupported ancestor or unsynchronized channel:** if measured poses
  are clear, the result is UNKNOWN. No bound is inferred from a clean grid.

## Use your own rig

Keep the [same motion profile and contact rules](SUPPORT_AUDIT.md#use-your-own-take).
Name only segments that contribute mass and bones carrying sole markers.
For a load at a bone tip use `fraction: 1`. Use only one mass per bone;
combine masses on the same segment at their mass-weighted fraction. All ancestors are discovered from the saved armature,
including ones that carry no declared mass. No forward-kinematics data or
parent names are supplied by the operator.

- Use the same single-action, gravity, unit, timing, source and budget
  restrictions as the [standalone audit](SUPPORT_AUDIT.md#coverage-and-replay).
  Between 2 and 64 cuts, including integer frames and all in-window action
  keys, must lie on the 1/256-frame grid within ±1024 frames.
- Each path has 1–8 bones including the root. The union has at most 128.
  Use full scale inheritance, inherited rotation, local location, unit scale,
  one segment, no custom B-Bone handles, constraints or IK on any of them.
  The armature object may have a fixed translation but no parent, scale or rotation.
  Connected and offset children are supported.
- Every animated component on these paths must have a LINEAR key at every
  cut, constant extrapolation and no modifiers. Each joint can turn on
  one local XYZ Euler axis, with unwrapped values within ±2 × float32(π).
  An identity quaternion is allowed when static. Root local translation
  is limited to ±1 m per axis. Child locations must stay zero; fully
  synchronized all-zero location channels are acceptable.
- Lengths are in (0, 10] m. Root world pivots, parent-relative child offsets
  and local marker coordinates are limited to ±10 m per component.
  Sum the absolute XYZ components of the child offsets on any path:
  at most 50 m. Rest matrices must have positive determinant and the
  near-orthogonality bound below. They are **not snapped** to principal axes.

Read the top-level `status` in `ark.support-audit-chains.v1`.
[Exit codes, witnesses, timeline, coverage and replay](SUPPORT_AUDIT.md#read-the-report-before-changing-anything)
are unchanged. Instead of `roots`, `chains` records each joint's parent,
rest basis, offset, keyed local positions, scalar angles, rotation axis
and length. It is null when the model is ineligible. Both Blender workers
must reproduce that data and the same raw poses; the second receives only
the requested times in addition to the original inputs and mode. The
caller recomputes the bounds. Mismatched evidence is an error, not a pass.

## What can be bounded between observations?

On one span use normalized time `u` from 0 to 1. Let `B_j` be the stored
rest basis and `R_j(u)` the rotation of joint `j`, indexed from the root.
For a child, use Blender's [parent-relative bone basis and head offset](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/armature.cc#L2025-L2086),
not its armature-space matrix. The offset `d_j` is the local rest head
plus the parent's length along local Y, with the Y sum stored in binary32.
For the root use its armature-space basis. The [two RNA fields differ](https://github.com/blender/blender/blob/v4.3.2/source/blender/makesrna/intern/rna_armature.cc#L1747-L1790).
The [local translation rules](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/armature.cc#L2837-L2895)
also explain why child translation is excluded.

Define `Q_j = B_1 R_1 … B_j R_j`. A marker or segment point `v` on link
`n` has world position

```text
p(u) = root_head(u) + Σ[j=2…n] Q_(j−1)(u) d_j + Q_n(u) v
```

The root head is affine. For each basis use the maximum absolute row sum
`ε_j = ‖B_jᵀ B_j − I‖∞ ≤ 10⁻⁵`, computed with rational arithmetic.
Then `‖B_j‖₂ ≤ √(1 + ε_j) ≤ 1 + ε_j`. Let `K_j` be the product of
`1 + ε` through joint j, and `A_j` the sum of absolute unwrapped angular
changes through j. The first two derivative norms of a rotation are
bounded by its absolute angular change and that change squared. Applying
the product rule, including the mixed terms, gives `‖Q_j″‖₂ ≤ K_j A_j²`.
This works for different axes; opposite local turns do not simply cancel.

A sufficient bound on the point's deviation from its chord is therefore

```text
(Σ[j=2…n] K_(j−1) A_(j−1)² ‖d_j‖ + K_n A_n² ‖v‖) / 8.
```

Use the full 3D marker length or `fraction × length` for a segment.
Weight the segment bounds by mass share. Each bisection quarters these
bounds. Use the same [fixed anchors, support hull and drift inequalities](SUPPORT_SWEEP.md#what-is-bounded)
as the root model. The 20 µm reserve covers numerical allowance in the
ideal model. Native poses must agree within 10 µm at every checked time,
including mandatory midpoints not needed by the adaptive proof.

This is **not** a guarantee for every floating-point Blender evaluation:
[FCurves can snap near a key](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/fcurve.cc#L2018-L2035).
No contact detection, dynamics, mesh clearance, edit, export or artistic
approval is performed.
