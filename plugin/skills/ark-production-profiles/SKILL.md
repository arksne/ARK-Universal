---
name: ark-production-profiles
description: Use to choose asset resource and quality budgets, game/high/cinematic profiles, adaptive detail and hardware-aware scope.
---
# Executable contract
Read `<ARK_HOME>\engine\ark-universal-0.4.0\RUNTIME.md` on the authorized workstation before running. Invoke new CPU jobs with `<ARK_PYTHON>` and `<ARK_HOME>\engine\ark-universal-0.4.0\runtime\ark_v4.py` via Universal PC MCP `run_command`; use a versioned project directory and the documented JSON schema. No new environment or neural model. Verify output and exit code; missing evidence is not a pass. Existing 0.3.0 tools remain compatible.
Use `profile_v4` and `budget_v4` with measured evaluated triangles, texture maximum dimension and material count; defaults are examples, not target hardware guarantees. Game=150k tris/2048/48; high=750k/4096/128; cinematic=5M/8192/256. Set target-specific budgets and LOD/roundtrip tests where requested. Preserve silhouette before detailing; separate visible geometry from bump/normal maps, hidden functional mechanics and instanced repeated components. Check actual RAM/VRAM and render times if material; the profile does not enforce global GPU limits.
