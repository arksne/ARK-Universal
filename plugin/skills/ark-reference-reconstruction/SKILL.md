---
name: ark-reference-reconstruction
description: Reconstruct bounded volumes from calibrated multi-view silhouettes or aligned 3D references.
---

# ark-reference-reconstruction
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **visual_hull**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Use at least two calibrated projections, ideally opposite views. Reject a volume touching its ROI boundary. Visual hull cannot recover invisible concavity, interior or texture; mark inferred regions.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
