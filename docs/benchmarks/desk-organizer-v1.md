# Can ARK improve a small Blender asset? Desk organizer v1

**Status: NOT_RUN.** This is a protocol for one task in [Stage 8](../../PROJECT_MEMORY.md), not a benchmark result, an evaluator implementation, or a release gate. It compares four ways to produce the same deliverable. The original design uses primitive geometry; no reference images, brands, downloads or third-party assets are needed.

## Participant packet

Give each fresh session **only** the text inside this fence, with LF line endings and one final LF. Freeze its SHA-256 before the first trial. Do not send the rest of this page or make the benchmark directory visible to participants.

```text
Create an asymmetric desktop organizer in Blender. Return only standalone Python source for build.py, without Markdown. The neutral runner starts with an empty scene, runs your source once, and exports the evaluated visible mesh geometry and materials. Do not write files, use external assets, add cameras/lights, or depend on ARK at execution time. Use Blender units as metres; the design dimensions below are millimetres. +Z is up, +Y is the rear.
Make a 160 × 90 × 10 mm base centered at (0,0) in XY, bottom at z=0. Cut a 50 × 10 mm rectangular through-slot centered at (-40,-24), long axis X. Add an open cylindrical pencil cup centered at (42,8), outer radius 18 mm, inner radius 14 mm, top at z=58 and cavity floor at z=10. Add a raised rectangular rear tab, 24 × 4 mm in XY centered at (-40,38), top at z=28, attached to the base. Keep dimensions within 1 mm. Use small softened edges, matte teal for the body and amber for the tab. No text or decorative props.
```

## Freeze before spending trial budget

The operator prepares a sealed run card: exact model snapshot and settings (including reasoning effort and sampling), common system instructions, prompt hash, Windows image, CPU/GPU/RAM, Blender build, ARK revision, tool allowlists and skill hashes. Pin the evaluator revision, mesh probes, two public-style review views and an **unseen rear three-quarter view** whose camera shows the tab. Fix all camera transforms, lighting, resolution and color management. Record hashes before trials; keep actual evaluator files, camera parameters and controls off participant machines. Publicly describing a holdout is not proof that it remained private.

| Arm | What the participant can use while authoring |
| --- | --- |
| A: model alone | Text in, source text out. No tools. |
| B: MCP | A plus basic scoped MCP file/edit/run tools and a scratch Blender installation. |
| C: MCP + skills | Exactly B plus a read-only copy of the approved ARK skill texts. No engine code, workers or ARK job tools. |
| D: full ARK | Exactly C plus the pinned ARK engine and its approved job tools. No evaluator or reference control. |

Use separate clean disposable workspaces, not just different chat instructions. Mount only each arm's inputs, never the full checkout for B or C. For D mount only the pinned production components, without this benchmark or other trials. No network, shared cache, histories, other agents or human hints. Record capabilities before each trial and actual calls afterwards. If an arm can reach forbidden inputs, invalidate that block and report why.

Run three blocks of four fresh sessions (12 attempts). Each block runs each arm once; use a seeded shuffle and record the seed and order **before** the first trial. Hold the model, hardware and limits fixed across arms: 20 minutes elapsed authoring time and 24,000 total model tokens per attempt, including tool transcripts and metered reasoning. Use a platform that can account for/enforce both limits; otherwise mark the study blocked. Start at prompt delivery, stop at source submission or the first limit. Keep timeouts and failures; no second attempts. Log model/tool errors, author revisions, any intervention, total tokens, elapsed time and peak local process-tree RAM (not cloud-model RAM). Track neutral evaluation time separately.

## Evaluate all arms the same way

1. Collect only the submitted source and its hash under a random artifact ID. A need not execute anything. Run every submission in the **same** disposable offline worker, with fixed Blender, resource caps, no credentials, no private evaluator inputs and no other submissions. Use a trusted wrapper to export only evaluated mesh geometry and materials to GLB. In a separate clean process reimport that artifact and score it in world coordinates; do not accept names, self-reports, scripts, cameras or screenshots as evidence. No repair of a submitted asset. Missing/invalid output or a timeout is a failure.
2. **Hard geometry checks.** Convert measurements to mm. Require nonempty finite geometry, scene XY bounds within 1 mm of (−80,−45) and (80,45), z bounds within 1 mm of 0 and 58. Cast downward rays from z=80; each expected height below means the first hit within ±1 mm. No hit at the slot center or at its four near corners (±23, ±3 mm from center); adjacent base at offsets (±27,0) and (0,±7) must hit z=10. At the cup center and eight evenly spaced directions sampled at radius 12, 16, and 20 mm, require z=10 at center/r12, z=58 at r16, z=10 at r20. At the tab center and offsets (±10,0) require z=28; offsets (±14,0) and (0,±4) require z=10. All probes are relative to their feature centers. These are sampled functional checks, not proof of watertightness or full reconstruction.
3. **Calibrate before trials.** An evaluator-authored conforming control must pass every hard check. A second copy with only the tab removed must fail the tab check but pass the slot/cup checks. Render both with the locked rear camera and verify the tab difference is visible. If either control fails its expected outcome, stop: fix/version the evaluator and recommit its hashes **before** collecting attempts. Never score a model from silhouette overlap alone.
4. **Blind quality review.** Two reviewers see the same three neutral renders per output, in shuffled order under anonymous IDs. Hide arm, source and timing. Independently score each criterion 0–2: edge finish (sharp/broken, uneven, consistently softened), materials (absent, partly matched, matte teal with distinct amber tab), visible defects (major holes/clipping, minor artifacts, none visible). Report both totals out of 6, unblinding only after scores are locked. Record missing renders as unscorable, not as omitted attempts.

## Empty result record

One row per attempted session; retain the run-card hash and logs with it. Report hard passes / attempted by arm, scored render counts, individual blind scores and distributions of cost/time beside failures. Treat this as evidence about **this task only**, not a general ARK advantage.

| Block/order | Arm after unblinding | Artifact ID/hash | Hard checks / failure | Blind totals | Elapsed / tokens / peak RAM | Calls / errors / revisions / interventions |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | |

## Operator tool: score measured bounds and ray hits

The [numeric checker](evaluator/desk_organizer.py) reads one JSON document on stdin.
Supply exactly these fields: `schema: "desk-organizer-v1/measurements-1"`,
`units: "mm"`, `bounds: [[minX,minY,minZ],[maxX,maxY,maxZ]]`, and
`hits`: one `{"id": "...", "z": number-or-null}` row per probe (any order).
The evaluator can import `probe_points()` for all 41 IDs and world XY coordinates in mm.
Cup direction 0 is +X; directions advance 45° toward +Y. For a miss supply JSON `null`,
not zero or an omitted row. Heights are world Z, not distance from the ray origin.

From the repository root in PowerShell:

```powershell
Get-Content -Raw measurements.json | python -B docs/benchmarks/evaluator/desk_organizer.py
python -B -m unittest discover -s docs/benchmarks/evaluator -p "test_*.py"
```

Exit 0 is `sampled_pass`; 1 is `sampled_fail` with failed bound/probe IDs; 2 is
`invalid_input`. Use measurements from the trusted extraction process, never from
participant code or self-reports. This checker does not read GLB, verify measurement
provenance, or certify geometry between probes. Its analytic tests are not the
private Blender controls, camera calibration, or blind trials required above.
Keep this whole directory off all participant machines. Comparison status: **NOT_RUN**.

## Operator smoke: measure four public GLB controls in Blender

From the repository root with Blender on PATH (or pass `--blender` and its absolute executable path):

```powershell
python -B docs/benchmarks/evaluator/blender_glb_controls.py
```

This local smoke generates four original, uncompressed fixtures in a disposable directory, then reimports **each** GLB in a separate factory-clean, autoexec-disabled Blender process. It measures world-space mesh bounds and casts the same 41 rays through the imported triangles. The complete control must pass. Three separate copies must fail **only** at these probes:

| Change from complete | First-hit changes |
| --- | --- |
| Remove rear tab (`no-tab`) | Three tab tops: 28 → 10 mm |
| Seal slot bottom (`slot-web`) | Center and four inside corners: miss → 1 mm |
| Cap cup flush with rim (`cup-cap`) | Center and eight r12 probes: 10 → 58 mm |

Each comparison checks these heights, all remaining hits and all six unchanged bounds within 0.001 mm. The JSON reports `changes_by_variant_mm` and keeps `changed_heights_mm` for the original tab test. It also prints per-run asset, measurement, script and scorer SHA-256 hashes and the Blender version. Blender is not installed by the portable CI workflow.

These public, sharp-edged controls test geometry extraction only. They do not load submissions, test appearance, stand in for the private camera/controls or run any of the four comparison arms. Keep the evaluator out of participant workspaces. Stage 8 comparison: **NOT_RUN**.

## Operator tool: export the participant input

From the repository root, run `python -B docs/benchmarks/evaluator/export_participant_packet.py participant.txt` with a new output path. The exporter validates the v1 prompt digest before creating the file and writes its 973 UTF-8 bytes directly with LF endings. It refuses an existing destination; no shell redirection is needed. Record SHA-256 `8b3839d6a3f09384795ae61486ca118801a534aac98c508f7330e586033dd7bb` on the operator run card, not in the packet.

Give each arm only `participant.txt`, never this page or the evaluator directory. Exporting the brief does not enforce workspace isolation, generate a schedule, or run a trial.

## Operator tool: freeze the trial order

Before collecting any attempts, choose a random 128-bit seed once and save it as
32 lowercase hexadecimal characters (optional single LF/CRLF) in an operator-only
directory **outside** the checkout and all participant/reviewer workspaces. With
that directory's access controls already in place, run from the repository root:

```powershell
python -B docs/benchmarks/evaluator/prepare_trial_order.py C:\PrivateRun\seed.txt C:\PrivateRun\order.json
```

The tool validates the frozen brief, then creates a new UTF-8 JSON schedule with
its schema, seed, prompt SHA-256 and twelve block/position/arm rows, marked
`NOT_RUN`. It never overwrites a file or prints the order. For each 1-based
block, sort A/B/C/D by ascending SHA-256 bytes of the ASCII string
`desk-organizer-v1/schedule-1:<seed>:<block>:<arm>`, using the arm letter as
tie-breaker. Each arm occurs once per block; a block order can repeat.

Keep seed and order with the sealed run card; do not commit them, pass them to
participants or blind reviewers, or derive anonymous artifact IDs from the seed.
Preparing an order neither enforces isolation nor launches or scores a trial.

## Operator tool: check the staged files

Before distribution, compare the actual staged files against the pinned brief
and the original seed file retained separately by the operator:

```powershell
python -B docs/benchmarks/evaluator/verify_trial_inputs.py C:\PrivateRun\seed.txt participant.txt C:\PrivateRun\order.json
```

Use trusted local regular files. Never recover the expected seed from the
schedule. The checker regenerates the schedule in memory and compares both
files byte for byte, including line endings. It reads at most one byte beyond
each expected length and rejects a protocol over 64 KiB. It writes no files.
Exit 0 prints `MATCH NOT_RUN`; on mismatch, invalid arguments or unreadable
inputs, exit 1 prints `INVALID NOT_RUN`. Stop on failure.

A match applies only to the bytes read, not their provenance, secrecy or later
contents. It does not prove isolation, budget enforcement or camera calibration,
run a trial or establish an ARK advantage. Keep this check operator-only.

## Operator rehearsal: per-attempt budget

Run `python -B -m unittest discover -s docs/benchmarks/evaluator -p "test_trial_budget.py"`
from the repository root. [TrialBudget](evaluator/trial_budget.py) only processes
synthetic counts and monotonic timestamps. Its clock starts at prompt delivery;
tool time does not reset it. At or after 1,200,000 ms, no new turn or submission
is eligible. A late receipt still costs tokens.

Reserve the full counted input (including any prior transcript) plus the maximum
output **before** each turn. Settle each turn once against matching usage, charging
actual input plus actual output. Cached input and metered reasoning are already
included in those totals. In the 100-token fixture, a first turn costing 25 + 15
leaves 60. The next request can reserve 45 + 15, but not 46 + 15. A timely final
submission can use the last token; an unfinished attempt cannot start another turn
at the limit.

This is a local test of accounting decisions, not a live timer, tokenizer, provider
adapter or source validator. It never dispatches requests or changes the trial
schedule. The comparison remains **NOT_RUN**: exact model metering, cancellation,
isolation and private camera calibration still require independent evidence.
