---
name: ark-visual-optimization
description: Compare masks and choose geometry candidates by fixed calibrated metrics, then revise from render critique.
---

# ark-visual-optimization
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **optimize_mask; ark_reference_fit.py**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Mask translation is alignment diagnosis only. Fit multiple authored candidates, score geometry, keep holdout independent, reject critical failures. ChatGPT must inspect actual images and author corrections; no local AI critic.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
