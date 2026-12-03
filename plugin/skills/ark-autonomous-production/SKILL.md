---
name: ark-autonomous-production
description: Run bounded candidate selection and independent Blender checks, then bind review to artifact hashes.
---

# ark-autonomous-production
Load `ark-master-router`, `ark-blender-production` and `ark-verification` for complex tasks. Maximum Fidelity is the default for requested detailed 3D and animation work. No local neural network, LLM, pose estimator or diffusion model.

## Executable implementation
Runtime is installed separately on the authorized Windows workstation at `<ARK_HOME>\engine\ark-universal-0.3.0`. Read `RUNTIME.md` there before using. Verified operations: **ark_workflow.py run/review; ark_reference_fit.py**. Use Universal PC MCP `run_command` with the isolated `.venv\Scripts\python.exe` for CPU jobs, or the trusted installed Blender executable for Blender jobs. Use project-relative JSON paths. Do not overwrite files or alter live scenes without explicit scope.

Use one request to perform internal iterations. Preserve originals and versioned outputs; if technical passes but visual review pending, exit nonzero intentionally. Never fabricate approval. Use actual review observations and receipt hash; if not approved return best incomplete evidence. No background chat agent.

Check actual output, exit code, errors and images. Technical success does not imply visual acceptance. If the executable, reference or test is missing, state that; do not invent results.
