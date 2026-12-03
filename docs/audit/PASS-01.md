# ARK 0.1 — audit pass 01 (2026-12-03)

Baseline commit d9b177f; local-only changes. No version or remote changes.

## Structural inventory
See module-inventory.json: 370 files from tracked engine, MCP and plugin; 308 unique contents, 181 Python files parsed without syntax error. Imports, top-level symbols, hashes and candidate dependency edges. This is a pre-edit snapshot. Dynamic imports, worker subprocesses, Lua, PowerShell and cross-version runtime dispatch are not fully resolved. Not a completed manual or mathematical audit.

## Findings and remediation
- A01/A02 (router.js): genuine UTF-8 Russian input failed; English worked; generic coding always picked Blender. Restored corrupted patterns and fixtures, separated engineering/research/data/Roblox/general/3D, added explicit domain, bounded dependency-first selection and missing mandatory detection. Heuristic matching only, not a semantic classifier.
- A03 (registry.js validateArgs): wrong type, range, extra fields, enum, nested type and nonfinite numbers reached the handler. Ajv 8.20.0 was already in the SDK dependency tree; declared it directly and compile each schema at registration, no coercion/default mutation. All 160 currently registered schemas compile. Runtime JSON job schemas and arbitrary custom external tools are separate audit scope.
- A12 (skills/engine.js loadMany): first item could exceed byte cap; removed exception, regression verifies first-item skip.
- A11 additional evidence (skills-test.mjs): old fixtures corrupted Russian text and expected full upstream skill resources inside wrapper-only package. Restored all 22 scenarios; separate portable wrapper assertions and actual pinned upstream resource assertions. Missing resources remain explicitly NOT_TESTED or NOT_FOUND, not fabricated. No automatic upstream loading added.

## Reproduction and test receipts
Before changes: node mcp/tests/audit-contracts.mjs 4/18 pass, 14 fail.
After changes: audit-contracts 24/24, skills-test 45/45 including 22 routing examples and actual pinned original upstream (ARK_TEST_UPSTREAM points to local checkout), ark_runtime_test PASS with 160 tools and 110 skills, schema registration 160/160, ark.ps1 test 8/8. Local CI workflow extended; remote CI not run. New suite includes mock handler only for validation tests; actual MCP runtime smoke is separate. Old full seven-suite count is historical, not rerun this pass.

Remaining P0 A04-A06: provenance/release gates, missing mapped checks, missing Blender helpers. A07-A11 remain open (except targeted improvements described above). Full source-by-source semantic/security/mathematical audit, independent fresh installation, all worker E2E and real 3D/Roblox acceptance not complete.