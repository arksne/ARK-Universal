# Check independently timed keys without rebaking the animation

Use `run_support.py --independent-keys` if, for example, a shoulder turns at
10.5 while a heel lifts at 10.75. This optional, read-only mode follows
rigid parent chains, keeps each scalar's original key times and looks for
brief shifts just before and after a key. Choose this flag **instead of**
`--rigid-chains`. It does not change the default audit or the repair gates.

## Try it

Use Python 3.12, Blender 4.3.2 and trusted local inputs. From the repository
root, choose new output paths. Set `ARK_BLENDER_EXE` if needed.

```powershell
python -B tools/motion_physics/blender_support_independent_smoke.py --out ../ark-independent
$d = "../ark-independent/locked takes"
python -B tools/motion_physics/run_support.py --independent-keys --blend "$d/sparse.blend" --motion-profile "$d/pair.json" --report ../sparse-check.json
# Expected exit 1. Compare the actual native observations either side of 11.
$r = Get-Content -Raw ../sparse-check.json | ConvertFrom-Json
$r.witness
$r.timeline.frames | Where-Object { [Math]::Abs($_.frame - 11) -lt 0.001 } | Format-Table frame,source,margin_m
$r.chains.Torso.locations[0]
$r.chains.Load.locations[0]
$r.sweep.phase_bounds
```

Two 20 kg segments move in opposite directions at 32 m/frame for a
short interval. One channel has a redundant key at 11; the other does not.
The continuous linear velocities cancel. In Blender, only the keyed scalar
[snaps to the nearby key](https://github.com/blender/blender/blob/v4.3.2/source/blender/blenkernel/intern/fcurve.cc#L2018-L2037).
Changing the other curve by inserting a key could erase the very event
being tested. These intentionally exaggerated controls are not anatomical
measurements.

- **sparse:** 167 ordinary samples, including a local 1/4096-frame grid,
  show at least 10.49 mm of margin. At **10.99993896484375** the new audit
  measures **9.5234 mm**, below the required 10 mm. The same pose must
  reproduce in a second Blender process. A separate denser meter finds
  8.9131 mm at 10.999900817871094. The report's witness is not a claim
  about the earliest instant or the minimum over continuous playback.
- **sync:** the original synchronized checker accepts a separate control
  where both channels have the key. Neither checker edits a take.
- **tight:** the native checks are clear, but the model cannot guarantee
  sufficient margin after a 7.8125 mm phase allowance. The verdict is
  **UNKNOWN**, not FAIL. A conservative bound need not be attainable.
- **chain / slip:** independent axes on a path of eight bones and a
  separate heel-driven plant. The first motion can be bounded; the second
  has a measured 8 mm vertical drift despite zero horizontal movement.
  The smoke includes a separate direct meter for the poses, markers and
  equal-weight centers of mass.

## Use a saved take

Keep the [same profile, scene, replay and output rules](SUPPORT_AUDIT.md)
and [rigid chain limits](SUPPORT_CHAINS.md#use-your-own-rig), except that
scalar keys need not coincide. The contact intervals and masses are
explicit input, not inferred. All in-window keys, including unrelated
action knots, and every integer frame still contribute to the 2–64 cuts
on the 1/256-frame lattice within ±1024. No time remapping, NLA, drivers
or other animated owners. For a model:

- Each influencing FCurve must have its **actual first and last key**
  at the window endpoints (unless using [a selected interval](#inspect-part-of-a-longer-take)),
  LINEAR interpolation, constant extrapolation,
  no modifiers or mutes. Even a contributing curve with all its keys
  outside the window is not treated as static. The worker also compares
  each original segment at its ends and quarters. Numerically unresolved
  changes, non-linear or quantized values cannot establish a certificate.
- The same single local Euler axis and bounded translations apply.
  Unanimated location axes use the actual static values. A static
  rotation must be identity. Child translations remain zero. Between
  1 and 8 rigid links per path, up to 128 unique links including ancestors.
- When eligible, every distinct interior source knot on those paths
  gets both **−1/16384 and +1/16384 frame** probes. Times and fractional
  subframes must be exactly binary32-representable. Integer fillers and
  unrelated keys alone do not trigger these probes. The number of such
  extra observations (at most 124) is deducted from 1,025 adaptive slots,
  leaving room for at most 63 extra mandatory midpoints. The total remains
  at most 1,088. There is no change to the adaptive 1/4096 lattice.
- An ineligible model still permits ordinary native diagnostics where
  available, not a PASS. On a collection or consistency error, no new
  report is published.

Read the top-level `status` in `ark.support-audit-independent.v1`. A native
violation takes precedence over any unresolved interval. The two
`ark.support-native-independent.v1` receipts must reproduce the raw source
records and observations. `chains[name].locations` holds three scalars;
each is a static value or the actual array of `[frame,value]` pairs.
`angles` holds zero or the original unwrapped pairs. Compare `near_key_times`
with `timeline.frames[].source` (`near_key_before` or `near_key_after`).
At those probes only the scalars with that particular key are predicted
to snap. Other scalars keep their own phase. Neither this prediction nor
the modeled bounds supply a FAIL without a repeated native witness.

## Inspect part of a longer take

Add `--window FIRST LAST` **only** to `--independent-keys`. Leave the
motion profile and saved action intact. For example, an animator checking
the landing on frames 40–44 needs to know if a planted foot has **already**
moved by frame 40. Changing its declared plant date to 40 would erase that
evidence. Neither this query nor a full audit edits the scene.

The following control generates trusted, original scenes. Use fresh paths.
The second command intentionally exits **1**: it checks a sole planted
at 20, with an 8 mm lift already present at 40 against a 5 mm limit.

```powershell
python -B tools/motion_physics/blender_support_window_smoke.py --out ../ark-window
$d = "../ark-window/locked takes"
python -B tools/motion_physics/run_support.py --independent-keys --window 40 44 --blend "$d/slip.blend" --motion-profile "$d/take.json" --report ../heel-check.json
$r = Get-Content -Raw ../heel-check.json | ConvertFrom-Json
$r.coverage.anchor_times
$r.timeline.plants
$r.witness
$r.chains.Torso.locations[0]
```

- The two integers must be increasing and inside the profile, inclusive.
  The profile must still validate in full. The query may equal its range:
  an action can contain keys before or after the declared profile.
- Only a plant intersecting the query participates. Both Blender processes
  remeasure each earlier plant at its **original** start. That pose only
  establishes anchors; it cannot fail the query for an unrelated earlier
  violation. A separate replant after a gap has a new origin, even for
  the same ID. Changing which plants are declared changes the hypothesis;
  it is not an animation fix.
- For this flag, original scalar keys must **cover** the window rather
  than equal both edges. Two keys at 30 and 60 govern the motion at 40–44
  even if there is no intermediate key. No inserted keys, flat extrapolation
  or fitted endpoints. All influencing curve keys still need to be on the
  1/256-frame lattice inside ±1024. A contributing curve that covers only
  part of the query cannot earn a bound.
- The same timing allowance applies to the actual scalar slopes. At an
  edge that is itself a contributing key, only the inward 1/16384-frame
  probe is used. Interior keys still get both probes. Only in-window
  action keys and integer frames count toward 64 modeled cuts. The 1,088
  observation limit includes earlier anchor dates and up to 126 near-key
  probes. All other model, size and replay limits remain in force.

Read the top-level verdict in `ark.support-audit-window.v1`. Only
`first` through `last` are assessed, not the full `profile_range`.
`channels` lists the original action times; `cuts`, `observations`
and `timeline.frames` refer to the query, with `time_s` relative to
its first frame. Earlier raw poses are separate in `anchor_rows`.
`contacts` retains original dates for the selected plants. Each
`ark.support-native-window.v1` receipt binds the profile and scene hashes.
A gap, incomplete coverage or unsupported model cannot pass; a repeated
observed violation still wins. A malformed request or inconsistent replay
exits **2** without publishing a new report. This is not contact inference,
dynamic balance, collision checking or a verdict on the rest of the action.

## Why the extra allowance stays fixed

A cut at one third of another scalar's segment is represented by an
exact rational phase, not by an inserted binary32 key or a sampled pose.
On every union span the ideal scalar slope is the slope of its original
segment. For the specified unscaled window use a timing allowance
`h = 1/4096` frame per scalar. Even allowing 2⁻¹⁴ frame for rounding
the absolute time and 2⁻²³ frame for a rounded subframe, the 0.0001-frame
key tolerance fits inside this budget: `0.0001 + 2⁻¹⁴ + 2⁻²³ < 1/4096`.
Rounding on this lattice is monotone and the union endpoints are exactly
representable. A neighboring key beyond a span endpoint is at least 1/256
frame away. For each scalar bound its
phase displacement by `δ = h |Δvalue| / Δframe`. This also covers a
stationary axis (zero). Do **not** cancel signed slopes before bounding.

With the [chain notation](SUPPORT_CHAINS.md#what-can-be-bounded-between-observations),
let `T_j` sum the angular displacements δ through link j. Telescoping
the rotation products and using the unit derivative norm of a rotation
gives a prefix difference bound `K_j T_j`, even for different axes.
The resulting point displacement bound is

```text
K_1 ‖δ_xyz‖ + Σ[j=2…n] K_(j−1) T_(j−1) ‖d_j‖ + K_n T_n ‖v‖.
```

Use the **parent** prefix for each child offset. Weight the segment
bounds by positive mass shares; independently take the largest active
3D marker bound. Each `sweep.phase_bounds` row reports those allowances
rounded upward in metres. The support calculation subtracts the COM
allowance from the lower margin and adds the marker allowance to upper
drift. Both are **in addition** to the 20 µm numerical reserve. Native
agreement within 10 µm is still required for a PASS. Only the smooth
chord error quarters on subdivision, never the phase allowance.
`phase_reserve` means even an endpoint with zero chord error could not
be certified under these allowances.

This is a sufficient **static support model**, not a guarantee for all
floating-point Blender evaluations. It does not detect contacts, bound
dynamics, test mesh collision, authorize edits or assess visual quality.
