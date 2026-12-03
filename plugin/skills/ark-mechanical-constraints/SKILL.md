---
name: ark-mechanical-constraints
description: Use for wheel rolling, actuator endpoints, mechanical attachment constraints and framewise kinematic QA.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
CPU `rolling_qa` checks signed traveled distance vs unwrapped angle*radius; `actuator_qa` checks endpoint distance across samples. Use headless `ark_asset_audit.py` to evaluate every frame of declared clips, not merely poses. Specify actual rig, wheel radius and axes, explicit pairs, intervals and tolerance. Straight-path rolling does not verify turning dynamics or contact patch deformation. Check suspension, steering Ackermann geometry and physical inertia separately when requested. BVH boundary collision only for declared pairs; containment and unlisted pairs require separate tests. No general physics solver is claimed.
