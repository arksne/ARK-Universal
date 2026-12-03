---
name: ark-procedural-library
description: Reuse tested geometry and material generators, with versioned specs and regression fixtures.
---

# ark-procedural-library
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **generate kind=loft/organic/cad; detail; ark_blender.py**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Choose a generator appropriate to the reference. Keep reusable JSON specs, hashes and tests. Add new authored generators when the three built-ins do not fit. Never substitute a generic shape for a requested specific object.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
