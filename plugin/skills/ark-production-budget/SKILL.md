---
name: ark-production-budget
description: Set resource, candidate, voxel, triangle and time limits for Maximum Fidelity production.
---

# ark-production-budget
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **profile; grid, topology, reference-fit and workflow budgets**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Default Maximum Fidelity, eight candidates, eight review views, two million triangle cap in CPU topology, eight million voxels, all requested animation frames. Limits are per implemented operation, not global GPU or memory enforcement. Use MCP task timeouts, inspect memory and split heavy jobs.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
