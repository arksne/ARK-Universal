---
name: ark-deep-dynamics
description: Use for mesh mass/inertia, linear suspension response and continuous translating bounds plus legacy rig/motion and collision gates.
---
# ark-deep-dynamics
Read `<ARK_HOME>\engine\ark-universal-0.6.0\RUNTIME.md` on the authorized workstation. CPU jobs: `<ARK_PYTHON>` with `<ARK_HOME>\engine\ark-universal-0.6.0\runtime\ark_v6.py` and absolute project-local job.json; use actual Universal PC MCP run_powershell/run_command. Job schema and worker contracts are in RUNTIME.md. Use versioned outputs, no overwrite; check report and exit code. If runtime unavailable disclose and use verified 0.5 fallback. No unattended agent, no elevation or new service.

Use `mass_properties` for closed consistently oriented uniform solids in meters; actual assemblies require component densities and mass distributions. `suspension_response` is one-DOF damped linear free motion; `swept_aabb` exact for translating axis-aligned boxes, broadphase for meshes, not rotating triangle CCD. Use existing spring, mechanics, FCL static closed-mesh containment, Blender full declared-frame and discovery audits for animation, rigging and contact. Use actual engine tests, limits, ground/contact and energy checks before physical claims. No MuJoCo or arbitrary simulation integration, no general continuous mesh collision proof.
