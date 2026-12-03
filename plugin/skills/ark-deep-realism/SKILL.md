---
name: ark-deep-realism
description: Use for selected-mesh UV overlap and density checks, smart unwrap, actual Cycles PBR baking and material verification.
---
# ark-deep-realism
Read `<ARK_HOME>\engine\ark-universal-0.6.0\RUNTIME.md` on the authorized workstation. CPU jobs: `<ARK_PYTHON>` with `<ARK_HOME>\engine\ark-universal-0.6.0\runtime\ark_v6.py` and absolute project-local job.json; use actual Universal PC MCP run_powershell/run_command. Job schema and worker contracts are in RUNTIME.md. Use versioned outputs, no overwrite; check report and exit code. If runtime unavailable disclose and use verified 0.5 fallback. No unattended agent, no elevation or new service.

Use `uv_quality` for positive area intersections and density; `ark_uv_blender.py` audits selected base UVs or creates a new Smart Project UV layer in a separate saved copy only after gate passes. Single tile per object, not multi-object atlas overlap or semantic seams. `ark_bake_pbr.py` writes actual Base Color, Roughness, Metallic, Normal, AO PNGs on one direct Principled material per UV-mapped object; selected-to-active Normal contract exists but is not verified in 0.6.0. Inspect resulting files and values, actual rendered appearance; no inferred height, exact inverse BRDF or general multi-material bake. Retain layered material, lookdev, baking/export skills and independent texture acceptance. No guaranteed photorealism.
