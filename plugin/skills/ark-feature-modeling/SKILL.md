---
name: ark-feature-modeling
description: Use for reusable hard-surface and organic section surfaces, lathed parts, curved pipes, technical component libraries and functional modeling.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
New generators: `section_loft` (ordered corresponding vertices, PCHIP along section centers, convex planar end caps), `lathe` (closed radius/axial profile, Z axis), `pipe` (transported circular sections). Validate geometry budgets, consistent rings, dimensions, topology and actual look. No proof of self-intersection-free meshes or G2 continuity. Build domain-specific panel stamps, real fasteners, tires, joints or anatomy as authored features; do not pass primitives as final. Use measured geometry and reference holdouts. Save parametric specifications alongside resulting meshes; test before registering reusable components.
