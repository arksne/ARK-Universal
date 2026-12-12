# Catch a fast twist or weight shift between regular probes

Use **`--require-keyed-sweep`** with the [one-key repair](REPAIR.md)
when a sleeve appears to jump through the torso or a foot slides for only
part of a frame. This mode reads the actual key times **before** deciding
whether the original has a crossing to fix. It can reject a bad edit at
a measured pose even if the rig cannot support a mathematical bound.

It is an alternative to [`--require-rigid-sweep`](RIGID_SWEEP.md), not a
flag to combine with it. The default sampled mode and the integer-key
guard are unchanged. The editable key itself is still at an integer.
For a bound on weight transfer and foot drift between these probes,
choose [`--require-support-sweep`](SUPPORT_SWEEP.md) instead. It includes
the keyed checks and requires additional constraints on the profiled roots.

## Reproduce it

Use Python 3.12 and Blender **4.3.2**. Run from the repository root with
new paths on a local filesystem supporting hard links. Set `ARK_BLENDER_EXE`
or add `--blender PATH` if necessary. Use only trusted, self-contained
scenes and a trusted executable; disabled auto-execution is not a sandbox.

```powershell
python -B tools/motion_physics/blender_keyed_smoke.py --out ../ark-keyed-demo
python -B tools/motion_physics/repair_key.py --require-keyed-sweep --blend "../ark-keyed-demo/source hidden.blend" --motion-profile tools/motion_physics/examples/repair_motion.json --surface-profile tools/motion_physics/examples/repair_surface.json --spec ../ark-keyed-demo/reversed-spec.json --out ../checked-copy.blend --report ../checked-copy.json
```

The smoke test creates original scenes including deliberately unsafe
comparisons. Inspect `reversed.blend`, **not** `regular.blend`. Its source
twists from zero to +π and back between `11 − 3/256` and `11 + 3/256`.
All 129 regular 1/64 probes are clear. The ordinary source gate sees
nothing to repair. At **10.994140625** and **11.005859375** the added
midpoints reveal actual intersecting triangles. Replacing just the peak
with −π reverses the path, preserving the nine other keys and the locked
poses. The saved copy passes 48 additional holdouts; six bounded pieces
give a conservative **71.62 mm** lower bound on model separation. Its
minimum sampled support margin is **32.5 mm**.

| Other control | Why no keyed copy is saved |
|---|---|
| `caught` | A different 80 mm edit passes the regular grid. At the stored key **10.0546875**, faces 6 and 12 cross, with 20.625 mm X overlap of their region bounds. Both neighboring 1/64 probes are clear. The same hit is found when that edited file becomes an input. |
| `slip` / `load` | The input foot drifts 30 mm, or a profiled 20 kg load pushes the projected center of mass 34 mm outside support. The integer support checks miss both. |
| `near-load` | The original has 10.6 mm of support margin. The proposed edit clears the sleeve but leaves only 9.8125 mm at the brief load peak, below the required 10 mm. |
| `unsynchronized` / `preserve-volume` / `over budget` | No defensible bound or complete schedule: UNKNOWN, not an inferred collision. |

## What the checks cover

1. Merge **all** requested probe times (including every 1/16), every
   in-window key across the sole active Action, and each midpoint between
   consecutive cuts touching a fractional key. Cuts include every integer
   boundary. This also follows keys on feet and carried loads. Nothing is
   removed to fit: over 64 distinct primary times or a time that cannot be
   scheduled exactly in binary32 gives UNKNOWN before trial edits.
2. Measure [both skin regions](SURFACE.md) and [static support](README.md)
   at these times on the input and on each copy. Use the same declared
   masses and markers, anchored at the inclusive start of each contact,
   even across a change in the other planted foot. Support is **sampled**.
   A baseline support violation blocks the search. Keep the original
   proxy, lock and contact checks and the candidate's full 1/64 skin grid.
3. For a candidate that passes those checks, require the
   [rigid model and budgets](RIGID_SWEEP.md#scope-of-the-bound), with the
   following change to the timing rule. Keys on the two region bones
   must lie on the 1/256-frame lattice. Every animated component of either
   must have keys at **every** cut; unrelated channels can add cuts too.
   Reparameterize each piece on [0, 1] so the angular error bound uses its
   actual unwrapped angle change, not a whole frame's. A proven interval
   cannot cross any cut. Bisection stops before going below the 1/4096
   time grid. Unresolved pieces never count as clear.
4. Reopen the smallest passing change and repeat the checks on those exact
   bytes before publishing a new scene. A measured crossing can disqualify
   a candidate, but clear samples alone can never approve one.

[Blender 4.3.2 can snap near a key](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/fcurve.cc#L2018-L2035)
even with LINEAR interpolation. This is why the bound is on the specified
**ideal piecewise rigid path**, not on every native evaluation at the same
time. It is not general continuous skin, containment, balance, dynamic
load, visual quality or engine playback verification.

## Reading the receipt

- `ark.motion-repair.keyed.v1` retains the four input hashes. Compare
  `coverage.keyed_schedule.channels` and `cuts` to see the actual times.
  `coverage.keyed_profile` and `keyed_profile_sha256` identify the augmented
  profile used by the skin and bound workers, separate from the requested
  `surface_profile_sha256`. For replay, write that profile as UTF-8 JSON
  with sorted keys, two-space indent and a final LF (see `repair_key.encode`).
- Read `baseline` and each entry in `candidates`. `keyed_crossings` points
  to primary `surface.samples` by frame and face indices. `bracket_1_64`
  gives the surrounding grid times, **not** their verdicts. Projected box
  overlaps are not penetration depths. Inspect `keyed_support.frames` for
  COM, margin and marker drift. A null `rigid_sweep` means a prior check
  blocked that trial. Otherwise examine its `cuts` and `leaves` or reason.
- Only top-level PASS with `rechecked: true` publishes an edited copy
  (exit 0). FAIL, NOT_APPLICABLE or UNKNOWN leave just a report (exit 1);
  for an unrepresentable schedule `baseline` is null. Invalid inputs,
  native errors or inconsistent evidence cause exit 2. Never use a partial
  artifact or assume a take with no sampled crossing is collision-free.
