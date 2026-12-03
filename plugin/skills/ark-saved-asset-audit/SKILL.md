---
name: ark-saved-asset-audit
description: Use for independent headless inspection of actual saved Blender assets, all-frame animation checks, topology, materials, UV presence and targeted collisions.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
Open source .blend headlessly with --disable-autoexec --python-exit-code 1 and `ark_asset_audit.py -- job.json`. Use exact collection and rig names, all declared clip intervals, required object inventory, explicit resource profile and pairs. Worker checks evaluated rest-frame topology/material assignments, UV existence, all integer clip frames, motion/loop, optional rolling/actuator/targeted BVH. Report both gate failures and coverage; do not conflate technical PASS with art or game acceptance. Source hash must remain identical. Never alter the live window to perform independent QA. Render reference views independently, review actual images and revise versioned files.
