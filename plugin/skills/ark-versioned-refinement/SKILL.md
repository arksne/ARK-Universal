---
name: ark-versioned-refinement
description: Use for non-destructive candidate improvements, version comparison, evidence receipts, benchmark regression and controlled local repairs.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
Use `version_compare` with higher-is-better normalized metrics measured under identical conditions. At least one metric must improve without regressions beyond explicit tolerance, all required Boolean gates must pass, missing gates fail. `receipt` and `verify_receipt` bind files to SHA256. Keep original and versioned candidate, record exact defect and repair scope, rerun relevant tests plus unchanged invariants. Do not average away a critical failure or fabricate visual approval. Agent authors semantic repairs; no autonomous image critic or generalized automatic repair is implemented. Use reference-fit and prior workflow review receipt where appropriate.
