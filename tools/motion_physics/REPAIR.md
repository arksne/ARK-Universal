# Repair one key without losing support

A sleeve can cross a torso even when both bone capsules are clear. Moving the
hand too far can fix the sleeve but put the projected centre of mass too close
to the edge of the planted feet. `repair_key.py` tests **your explicit
alternatives** on separate copies, keeps the smallest passing change and
reopens it for verification. It never edits the original or invents a path.

**The default checks selected times, not the space between them.** For two
rigidly weighted regions, add [`--require-rigid-sweep`](RIGID_SWEEP.md) to
require a separate bound over the whole synchronized motion model. The
optional mode uses a distinct report schema and can also return UNKNOWN.

If fractional keys can hide the **original** crossing or a brief weight shift,
use [`--require-keyed-sweep`](KEYED_SWEEP.md) instead. It discovers those
keys before deciding whether to test any edits.

When the load or a planted marker can move **between** those probes,
choose [`--require-support-sweep`](SUPPORT_SWEEP.md). This includes the
keyed mode and protects the requested static support and drift limits
over each supported rigid motion span.

## Reproduce the loaded-sleeve control

Use Python 3.12 and **Blender 4.3.2** from the repository root. Set
`ARK_BLENDER_EXE` or add `--blender PATH` if needed. No server, extra packages
or network are required. Use fresh paths on a local filesystem that supports
hard links (for example NTFS). Only open trusted, self-contained scenes and
use a trusted Blender executable. Disabled script auto-execution is not a sandbox.

```powershell
python -B tools/motion_physics/blender_repair_smoke.py --out ../ark-key-demo
```

Compare `input sleeve.blend` and `selected.blend` in that directory. The
original Forearm.L twist still goes from 0 to π and back. The only edited
key is the local X translation at frame 11; the other five keys are unchanged.
The fixture uses an exaggerated **62 kg torso and 18 kg loaded forearm**,
not human anatomical estimates. The support edge is at X = 100 mm. At the
peak, `COM.x = (300 mm + shift) × 18 / 80`. The required margin is 10 mm.

| Frame 11 shift | Crossings / 35 samples | Minimum support margin | Outcome |
|---|---:|---:|---|
| Original, 0 mm | 12 | 32.50 mm | Sleeve crosses torso |
| 55 mm | 6 | 20.125 mm | Fails despite all nine quarter-frame samples looking clear |
| 64 mm | 2 | 18.10 mm | Fails only at 10.421875 and 11.578125 |
| **80 mm** | **0** | **14.50 mm** | **Smallest passing alternative** |
| 90 mm | 0 | 12.25 mm | Also passes, larger edit |
| 120 mm | 0 | 5.50 mm | Fails the support margin |

The smoke test compares evaluated world bounds and intersection verdicts to
independent rotating rectangles. It repeats the [motion](BLENDER.md) and
[surface](SURFACE.md) commands on the selected file, checks the report hashes,
and checks **64 other times** not used to choose the edit. The X gap must
exceed 6 mm at all 193 measured times (35 requested, 94 automatic, 64
held out) on this control. The original sleeve, selected copy, negative
controls and receipts are bound by `manifest.json` written last.

A separate Euler example reverses the twist when explicitly offered. If a
coaxial child is locked, the same edit must be rejected: its endpoints
can stay fixed while its orientation changes. Other controls reject a locked
target, zeroing the twist by default, and linear extrapolation that could
alter poses outside the checked window. With only the 64 and 120 mm
alternatives, no output scene is produced.

## Run one search

```powershell
python -B tools/motion_physics/repair_key.py --blend "../ark-key-demo/input sleeve.blend" --motion-profile tools/motion_physics/examples/repair_motion.json --surface-profile tools/motion_physics/examples/repair_surface.json --spec tools/motion_physics/examples/repair_spec.json --out ../ark-corrected.blend --report ../ark-correction.json
```

For another take, save three regular UTF-8 JSON files, each at most 16 MiB:

1. [Motion profile](examples/repair_motion.json). Define segment masses,
   support patches, capsule pairs, clearance, and frame/bone locks as in
   [Blender sampling](BLENDER.md). Use a window of **two or three frame
   intervals** around a single key. The target bone must be unlocked and
   belong to an eligible capsule pair. Include the load that moves. No mass
   is inferred from mesh size or skinning weights.
2. [Surface profile](examples/repair_surface.json). Select two nonadjacent
   regions, not a shared seam. Include **every sixteenth frame** from first
   through last, exactly, plus any suspect times, sorted, up to 64 in total.
   Do not drop failing samples to get a pass. In this example the 33 regular
   times alone would miss the 64 mm collision. The smoke test also runs that
   bare grid: the automatic checks below reject 64 mm and select 80 mm.
3. [Edit spec](examples/repair_spec.json). The entire request is one named
   scalar and a bounded list of **absolute values**, not deltas:

```json
{
  "rig": "Balance Rig",
  "bone": "Forearm.L",
  "channel": "location",
  "axis": "X",
  "frame": 11,
  "values": [0.12, 0.09, 0.055, 0.064, 0.08],
  "lock_frames": [10, 12]
}
```

- `channel` is `location` (local metres, not a world displacement) or
  `rotation_euler` (XYZ Euler radians); `axis` is `X`, `Y` or `Z`. The
  existing integer key must be strictly between neighbouring keys within
  the audited window. Include both endpoints and all motion frame locks in
  `lock_frames`. The edit may not cross a lock.
- Supply 1–8 distinct alternatives. Original and new scalar magnitudes are
  limited to 1 metre or float32(π) radians; location changes must also be
  at most 1 metre. Values are rounded to Blender's float32 storage before
  rejecting duplicates and no-ops. A replacement within `1e-6` of zero
  requires optional `"allow_zero": true`. This avoids silently flattening
  a gesture to zero, **not** every possible loss of intent.
- Candidates are ranked by absolute change in the stored scalar, then
  zero-based input order. No angular wrapping: +π to −π changes the
  interpolated path and costs a full turn. No global optimum is implied.

## Acceptance and limits

The source must have a passing [support and capsule check](README.md), a
witnessed transverse surface crossing and no unresolved surface samples.
The worker reopens each staged copy, verifies only the selected ordinate
changed in the action key table, and compares all evaluated world-space mesh
vertices and all bone pose matrices and endpoints at the locked frames.
The repair worker also compares world pose matrices for every locked bone
and positions for every active contact marker on the combined requested
and automatic time grid. The runner verifies locked bone endpoints and
planted markers at integer and midpoint samples, identical triangle identities,
matching time grids and identical selected-region geometry at frame locks.
Both independent checks must pass on the same file and profile bytes.

Each provisional pass triggers an additional surface check at **every missing
1/64 frame** across the window, without replacing any requested probes. There
is one batch per interval (at most three, up to 48 extra times each), using
the same two regions. FAIL or UNKNOWN disqualifies the edit even if
`primary_passed` is true. Use `passed` and the final top-level status.
The selected key audit, motion and all surface measurements must repeat in
fresh processes. A changed native lock or inconsistent receipt aborts the
run: it is not safe to publish a different copy after an integrity error.

- **Exit 0 / PASS:** a new `.blend` plus a new `ark.motion-repair.v1`
  report. Look up the trial by `index == selected_index`, not by its position
  in the sorted `candidates` array. Compare `output_sha256` with the file.
- **Exit 1 / FAIL:** no supplied alternative passed every check.
  **Exit 1 / NOT_APPLICABLE:** the baseline did not meet the entry criteria
  (for example, already clear). Both write a report only. Inspect the
  individual `proxy` and `surface` verdicts; UNKNOWN never counts as clear.
- **Exit 2:** invalid, unsupported, timed out or I/O error. Do not consume
  partial files. Each Blender call is limited to 180 seconds. The two output
  paths must be unused in existing directories. Complete files are linked
  exclusively, report last; this is not a crash-atomic two-file transaction.

The report records the normalized spec, profile hashes, source and worker
receipts, coverage (including the derived supplementary profiles and their
hashes), per-trial COM, margins, comparison, surface witnesses and
hashes of the complete standalone checker reports. Standard output includes
the exact report SHA-256. Hashes identify bytes, not authorship. Reports may
contain names and geometry. Review them before sharing.

**Supported input:** a single self-contained Metric scene with integer FPS,
one visible independent armature, one unshared non-cyclic legacy action,
strictly increasing LINEAR location or XYZ Euler keys, CONSTANT extrapolation
on the target curve, and no drivers, NLA, time remapping or curve modifiers.
Use an unconstrained unlocked channel;
connected bones cannot be translated here. Only simple same-rig STRETCH_TO
constraints on other bones are supported. Maximum 512 bones, 1,536 curves,
32,768 keys, 128 visible meshes and 65,536 total vertices. Selected regions
also obey the [surface limits](SURFACE.md). Use static meshes or enabled
armature deformation only. Layered actions are not supported.

This is a local correction for an explicitly sampled pair, not full-body IK,
dynamic simulation, a continuous collision guarantee or a quality rating.
Review every unprofiled part, the gesture, joint limits and the result in the
target application before accepting the take.
