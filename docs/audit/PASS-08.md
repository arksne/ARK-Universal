# ARK 0.1 — audit pass 08 (wide audit)

Baseline d9b177f; prior uncommitted changes retained. Read AGENTS.md, PROJECT_MEMORY.md, STAGE_ACCEPTANCE.md. No live MCP, private credentials, user scenes, remote Git action, version or license change.

## Findings
- A47: debug crash input bypassed file policy; fixed Security.resolve, task-store lookup, bounded reads; inspector explicit opt-in and loopback only. Actual attachment not tested.
- A48: git_restore overwrote protected files and swallowed backup errors. Explicit literal file targets, required backup, protected write checks. Bulk all=true refused pending safe contract. Git option-like refs and nonzero result errors rejected; repo root checked. Remote fetch/pull/clone require allowRemote=true, push also allowPush=true; tests only early denial. Hooks, filters, history disclosure and other Git paths still need review.
- A49: invalid shell silently selected PowerShell. Reject invalid shell; distinguish wait expiry and timeout; failed/canceled/orphaned command results are errors. Persistent terminal backend still open.
- A50: artifact ID fell back to arbitrary path; unsafe extensions, unbound payload paths and JSON payload/receipt filename collision. Separate .payload.ext, bounded 32 MiB, check returned bytes against recorded digest, explicit allowed path for direct validation. Historical format needs migration; trusted state, aggregate quota and concurrent writers still open.
- A51: image-bearing envelope was nested incorrectly by normalizeHandlerResult. Correct envelope preservation; returned bridge image path checked. No live bridge call.
- A52: fractional template-fit indices truncated; sweep accepted duplicate centers. Strict integer indices, finite scalars, bounded edges, reject duplicate adjacent centers.
- A53: joint limits accepted nonfinite fps, retarget lacked output budget and lost end sample on short clips, spring accepted empty channels. Finite range checks, output budget, preserve endpoints.
- A54: texture budget accepted zero min_side and duplicate IDs; Roblox triangles truncated fractional indices. Strict dimensions, IDs, vertices and face indices.
- A55: actual Blender asset_integrity passed empty mesh. Reject zero vertices/faces and duplicate/empty object inventory. Actual positive and negative saved scene tests.

## Receipts
- indirect-audit.mjs 1/7 before (one CRLF fixture mismatch), 7/7 after, expanded 16/16. Actual local Git and artifacts; mock image envelope. No remote operations launched.
- test_broad_audit.py 2/8 before, 8/8 after. All 165 registered routes reject unknown parameter; 159 routes reject missing required arguments. Structural subtests, NOT 165 functional E2Es.
- CURRENT_INVENTORY.json: 398 files / 336 unique, 242 Python/JS syntax PASS, 156 not syntax-checked. 125 operations with lexical test-reference candidates, 40 without; mentions are not coverage. 37/37 runtime worker scripts present; four separate bridge helpers review.py, qa.py, export_blend.py, reimport.py still missing. 97 npm lock packages have declared license metadata, 9 pinned Python core packages inventoried. No transitive license or rights audit.
- Three new partial probes A02 (analytic basis-conjugated rotation), O03 (mip budget), V02 (known projection error). Release gate 0 verified / 8 partial / 26 blocked; false.
- Actual isolated Blender 5.4 Alpha CPU render 96x96 std=28.7932; GLB reimport dimensions [1,1.5,2] m, UV layer 1, FixtureMaterial, animation displacement .25 m. Source 8 vertices/6 faces PASS, empty 0/0 FAIL after fix (before accepted). Render SHA256 f31e2c41c377c42a489a2b570f7b274c4484e9b1cb3ecbb3ff143e3ce5095c26, GLB SHA256 fecc16aa2c10b7a685abb7762c8d6dc26bfc93ea766a9c299648287ff6e9965a. Temporary artifacts removed; reproducible tests/blender_roundtrip_integration.py + fixtures/blender_roundtrip.py. No visual review, skinning or Studio E2E. Roblox numerical tests passed in Python suite.
- Fresh Python suites 22+46+60+89+47+16+114 = 394/394 executions, overlapping historical tests, optional local fixtures. MCP indirect 16/16, security 25/25, HTTP 13/13, files 17/17, contracts 24/24, skills 40/40, task 11/11, ACL 2 checks. Actual isolated MCP-job PASS 156 base tools (temp config/state and dependency junctions, not clean install). Portable ark.ps1 test 8+12+17+8 PASS. No fresh native resource/containment suite; prior pass 07 evidence. git diff --check PASS before documentation; CRLF warnings.

## Next
Stages 1–4 remain IN_PROGRESS. Stage 5/6 now partial progress, stage 7 metadata inventory only. 8–9 not executed. Next wide pass: 40 routes without lexical test refs, verify actual coverage of remaining 125; semantic per-file review; missing bridge helpers A06/A07, real skinning/Studio and visual QA; persistent terminals, indirect backends, state migration, concurrency; real-asset full verifiers, clean install and licensing. No lowering acceptance criteria, push, or version increase.
