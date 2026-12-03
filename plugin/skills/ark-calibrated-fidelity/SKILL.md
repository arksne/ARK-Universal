---
name: ark-calibrated-fidelity
description: Use for fixed-camera multi-view reconstruction and normalized landmark error, measured dimensions, and independent reference acceptance.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
Use `landmarks` with corresponding pixel positions, image size, normalized tolerance. Pair with existing 0.3 reference fit/mask/triangulation operations, keeping calibration and held-out views independent. Require source identity, view angle, image scale and uncertainty. Check outline, internal landmarks, panel alignment and dimensions separately; never align merely to increase score. Missing real references blocks exact fidelity. Visual hull cannot infer occluded or concave features. Photogrammetry workflow requires an actual licensed photo series and separate validated reconstruction tooling; do not claim it is implemented automatically.
