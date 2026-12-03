# ARK 0.1 — audit pass 02 (2026-12-03)

Local-only; baseline d9b177f, existing uncommitted pass 01 preserved. Read AGENTS.md and PROJECT_MEMORY.md. Scope: current ark_production21, ark_v20 dispatcher, inherited production.py, requirement contracts, selected ark_deep21 and ark_surface functions. Not a complete semantic audit of every file.

## Findings / status
| ID | Evidence | Status |
|---|---|---|
| A04 | A caller-authored JSON report with matching operation, ID and hash promoted a requirement to verified. | False-positive promotion fixed; full independent acceptance still incomplete. |
| A05 | 13 of 34 manifest operations blank; 6 mapped names are aliases/composites, 15 are real operations/workers. | Explicit full-acceptance contracts and actual candidate routes added for all 34; no full verifier yet. |
| A13 | Direct release_gate(empty custom manifest) returned true. | Fixed: canonical manifest, exact 34 IDs, all required. |
| A14 | Replace cached report and update checkpoint hash: cache hit 1. | OPEN P0 for untrusted writable caches. Hashes prove consistency, not authenticity. Define trust model; use protected receipts or independent recomputation. |
| A15 | run(execute_graph, allow_graph=False) returned true via legacy dispatch. | Fixed for all three known graph operations. |
| A16 | sweep_mesh report and artifact alias: FileExistsError after artifact created. | Fixed for JSON report suffix and explicit top-level output fields; nested worker paths and transactional writes still need audit. |
| A17 | candidate_select accepted NaN metric. | Fixed finite real numbers, strict pass, distinct IDs and finite aggregate. |

## New acceptance mechanism
ark_release_checks.py defines code-owned contracts; candidate routes verified against real registries. No submitted report can promote a requirement. Five fixed probes independently check bounded fixtures: G01 template anchors, G02 reopened PLY and analytic volume, A01 angle/velocity rejection, A03 support margin, A04 spring response. All return partial only. Actual release matrix: verified=0, partial=5, blocked=29; pass=false. No cryptographic attestation or full visual/production acceptance claimed. Canonical local source and manifest remain trusted; a same-user attacker who can edit runtime code is outside this check's trust model. Existing external reports are diagnostic only. Full verifiers must be implemented before release gate may pass.

## Reproduction and regression
Before patch: 5 new tests, 4 failures + 1 error. After patch: 10/10 test_release_audit. Current runtime suite 87/87. Seven separate Python suites: 22+46+60+89+47+16+87 = 367/367 executions (includes overlaps and local optional fixtures). Actual MCP-job smoke PASS, 160 registered tools, 110 skills. No Blender/Roblox full E2E in this pass. Portable test command extended to include test_release_audit; remote CI not run. NumPy/skimage deprecation warning observed, not a failure; dependency compatibility remains audit scope.

## Next
Continue in order: A14 trusted cache and execution lifecycle, A08 process identity/recovery, A09 legacy contract and path validation, A10 security. Then A06/A07 real Blender adapters and independently verified fixture. Do not mark the global audit complete. No version, release, push, live MCP or user scene changes.