---
name: ark-organic-geometry
description: Generate continuous organic surfaces and use Blender sculpting for authored anatomy.
---

# ark-organic-geometry
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **generate kind=organic**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Build connected smooth capsule SDFs from explicit anatomy landmarks, refine with sculpt/retopology. Sample joints and cross-sections. Capsule unions are a base, not high-detail anatomy.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
