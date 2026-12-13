# Motion physics: support and self-collision

Check a sampled take before handing it off. A pose can look balanced until a carried load moves. A hand can be clear on every integer frame and still pass through the body. This standalone Python 3.12 checker measures both problems. It reads world-space tracks and writes a new JSON report. No Blender, MCP server, extra packages or network required for the portable checks.

## Run the two controls

Run each command from the repository root. Use fresh report filenames. The first command **intentionally exits 1**.

```powershell
python -B tools/motion_physics/run.py --input tools/motion_physics/examples/crossing.json --report before.json
python -B tools/motion_physics/run.py --input tools/motion_physics/examples/corrected.json --baseline tools/motion_physics/examples/crossing.json --report after.json
```

- **Before:** the two capsules are separate at all four integer frames. At frame 2.5 their axes are 2 cm apart. The two radii total 16 cm, so the sampled overlap is 14 cm.
- **After:** a separately authored detour at frame 3 keeps more than 2 cm of clearance. The minimum support margin is 7 cm. The body, first and last samples and planted markers did not move. The checker did not author this edit.

For a saved armature and real evaluated poses, see [optional Blender sampling and controls](BLENDER.md). Only use trusted local scenes. The proxy tests do not certify the skinned surface or an artistic result. [Check selected deformed mesh regions at subframes](SURFACE.md) separately, especially for twists a bone axis cannot capture. Keep both verdicts; a sampled surface PASS never clears a failed or unresolved proxy check.

**Only checking the weight or footwork?** [Run the standalone support audit](SUPPORT_AUDIT.md) directly on a saved armature, with or without a mesh. It remeasures the earliest observed problem, lists gaps in the declared plants and can bound synchronized rigid-root motion over up to 64 cuts. For a load or sole moved by parent joints, use [`--rigid-chains`](SUPPORT_CHAINS.md). If the joints have different key times, use [`--independent-keys`](SUPPORT_INDEPENDENT.md) instead. Add [a frame window](SUPPORT_INDEPENDENT.md#inspect-part-of-a-longer-take) to check one passage without resetting an earlier plant. No repair spec or editable keys required.

For a trusted Blender take with clear proxies but a measured skin crossing, [test bounded key alternatives](REPAIR.md) on copies. The separate repair command only saves an edit after repeating both checks on the selected file.
For two rigidly weighted regions, add [`--require-rigid-sweep`](RIGID_SWEEP.md) to require a between-probe separation bound as well. Other skinning models cannot pass that optional gate.

For brief motion on fractional keys, use [`--require-keyed-sweep`](KEYED_SWEEP.md) instead. It measures the source and candidates at actual keys and adjacent midpoints, checks support there, and requires a piecewise rigid bound.

For [balance and marker drift between probes](SUPPORT_SWEEP.md), choose `--require-support-sweep`. This includes the keyed checks and requires bounds on the static support model for the original and any accepted edit. It does not infer contacts or dynamic forces.

## How an agent should use the report

1. Profile the moving segments and loads; measure their actual world positions. Mark which feet are planted, when each interval starts and ends, and what must not move. Choose capsule radii that cover the relevant body parts. Treat anything not profiled as untested.
2. Run the checker. Read `support.frames` for the centre of mass (COM), signed margin and slipping markers. Read `collision.findings` for the bone pair and fractional witness frame or unresolved interval. Use `(frame - first_frame) / fps` for time in seconds.
3. In a **copy** of the animation, move the load closer, counterbalance with an unlocked segment, restore a planted marker or change the offending limb's path. Preserve joint limits, bone lengths and the original locks. Do not translate the whole rig to fix a COM error: the feet would move too.
4. Resample the edited copy. Rerun with `--baseline` pointing to the original input. Require the **top-level** `status` to be `PASS` and inspect coverage before accepting. A positive comparison alone only means the invariants held. For curved motion, loose capsules or deforming surfaces, check the real mesh and subframes separately.

`hints` are advisory targets, **not keyframe edits**. A `target_com_xy` delta is a horizontal shift in the aggregate COM, not a pelvis offset. A `separate_at_witness` delta is a local world-space separation direction for one capsule at a single instant, not a solved path. Each step is capped at 5 cm. The full COM target and marker errors are measurements, not capped moves. Ambiguous normals, locked samples and unsupported evidence may leave no usable hint. Never apply all deltas blindly.

## Input: `ark.motion-physics.v1`

Start with the [complete JSON example](examples/crossing.json). Use a UTF-8, regular `.json` file of at most 16 MiB. Duplicate keys, non-finite numbers, implicit unit conversions and unexpected fields are rejected.

- `units: "m"`, world XYZ with Z up. Coordinates within ±10,000 m. `fps` is a number from 0.001 to 1000.
- `frames`: 2–600 consecutive integer `frame` values in ±1,000,000. Each has the same `bones` map of 1–512 named `{head, tail}` XYZ pairs, plus a `contacts` map of active IDs to ordered XYZ marker arrays. Names are case-sensitive and nonblank, up to 128 characters.
- `mass_segments`: one entry per independently weighted track. Positive `kg` (up to 1e9), `bone`, optional head-to-tail `fraction` in [0,1] (default 0.5). These are segment masses, **not skin weights**. The COM is the sum of mass × segment point divided by total mass. A 20 kg load 0.8 m away from a centred 60 kg body shifts the COM by 0.2 m. Other tracks are listed in `support.ignored_bones`; no mass is guessed.
- `contacts`: `{id, start, end}` inclusive intervals. Merge adjacent intervals for the same ID. Provide only active contacts per frame, up to 128 markers total; keep the marker count and order fixed throughout each plant. The first sample anchors each marker. Use the full sole, not just a pivot.
- Optional `support_options`: `min_margin_m` (default 0) and `max_drift_m` (default 0.005). The projected COM must clear the anchored XY convex hull by at least the requested margin. Outside distances are negative. Drift is 3D distance from the anchor, not the previous sample. A lack of three non-collinear anchor points is unassessed, **not evidence of balance**. For two valid coplanar sole patches, `vertical_share_bounds` are feasible static fractions of vertical load, not measured forces. This model assumes declared support and gravity, not acceleration, momentum, friction, contact detection or jump dynamics.
- `capsules`: 1–64 entries, each with `bone`, positive `radius_m` (up to 1000) and a direct profiled `parent` or `null`. Direct parent-child pairs are skipped; siblings and grandparents are not. Optional `allowed_pairs` lists intentional contacts as unordered pairs of bone names. Audit `collision.ignored_bones` and `collision.excluded_pairs`; an exclusion applies to the whole take.
- `collision_options.interpolation`: explicitly declare `linear_world_endpoints` only for a piecewise-linear sweep of both endpoints. Other modes cannot be certified here. Optional `clearance_m` defaults to 0 (range 0–1000). Every eligible pair must stay **strictly beyond** this gap. A capsule is the segment thickened by its radius, not a mesh. Linear animation channels do not imply linear world endpoints.
- Optional `locked_bones` and `locked_frames` are unique lists of sampled names and indices. Without a baseline these limit suggestions; they cannot prove anything stayed fixed.

## Report and failure modes

- **Exit 0 / PASS:** sampled support and all eligible proxy sweeps passed; if supplied, the baseline invariants held.
- **Exit 1 / FAIL:** a measured violation. A failure takes priority over unknowns. **Exit 1 / UNKNOWN:** evidence was insufficient, for example missing support, no eligible pair, unsupported motion, near tangency or exhausted search budget. Both produce a report. Do not approve either.
- **Exit 2:** invalid arguments, invalid data, incompatible baseline or I/O error. A report is created exclusively, never overwritten. Ignore output from a failed write.

The `ark.motion-physics-report.v1` JSON records input SHA-256, profile, measured results and advisory hints. Standard output is a compact JSON summary with the exact report SHA-256. Keep the input files for replay; byte hashes identify the files read, not the origin or accuracy of their measurements.

`--baseline` independently audits the original clip and requires the same profile (including options, list order and locks), frame range and tracked names. It compares locked bone endpoints at every sample, every bone and marker at locked frames, and each contact's start markers exactly. Other changes to marker sets are counted and remain subject to drift checks. A different profile is an error; moving a lock is a measured failure. The comparison shows the first 32 violations and the total count. It cannot detect unmeasured rotation about a bone axis or changes between locked samples.

The sweep uses sampled distances for witnesses and a conservative separation bound between samples. A relative endpoint-motion bound controls adaptive subdivision. Reported extrema are **sampled**, not exact minima over time. The 1e-9 m numerical guard, 100,000 pair × frame limit, 300,000 total distance samples, 127 interval samples and depth 12 prevent unbounded searches. The report retains up to 32 findings with a truncation flag.

```powershell
python -B -m unittest discover -s tools/motion_physics -p "test_*.py" -v
```
