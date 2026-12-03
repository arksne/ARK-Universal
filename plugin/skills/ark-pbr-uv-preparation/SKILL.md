---
name: ark-pbr-uv-preparation
description: Use for initial UV generation on versioned Blender copies, PBR material recipe validation, texture and material budgeting.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
CPU `material_recipe` checks bounded metallic, roughness, coat, transmission and micro-bump by material category. This is heuristic, not physically recovered BRDF. Headless `ark_uv_prepare.py` uses Smart UV on missing per-mesh maps and writes a new .blend only after checks; verify same geometry, transforms and animation after independent reopen. UV presence is not seam quality, texel density, packing/overlap or game acceptance. For real texturing create licensed PBR maps, physically grounded layers, decals, microstructure and selective wear; render closeups. Do not report texture maps or baking unless produced and checked.
