---
name: ark-material-reconstruction
description: Sample reference appearance and create physically plausible procedural Blender materials.
---

# ark-material-reconstruction
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **material_sample; ark_blender.py parts[].material**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Use linear color and explicit metal/roughness/coat/transmission. Color sampling is observed appearance, not recovered intrinsic albedo. Do not claim inverse BRDF or hidden texture reconstruction. Use verified licensed PBR maps where available.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
