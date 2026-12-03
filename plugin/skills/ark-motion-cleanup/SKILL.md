---
name: ark-motion-cleanup
description: Use for trajectory smoothing, loop tests, and key reduction.
---
# ARK 1.0 preview local runtime
Load ark-universal-core and relevant existing domain skills. Read `<ARK_HOME>\engine\ark-universal-1.0.0\RUNTIME.md`. Discover actual Universal PC MCP run_command or run_powershell tool. Use existing isolated Python `<ARK_PYTHON>` with `<ARK_HOME>\engine\ark-universal-1.0.0\runtime\ark_v10.py` and a new project-local JSON job, or documented Blender worker.
Operations: **smooth_motion, loop_audit, contact_audit, compress_motion**.
Check preserved contact and motion arcs after filtering; compression is Euclidean sampled position only.
Check actual exit code and report. Preserve previous versions and live scenes. Missing evidence is not a pass. If the runtime is unavailable, disclose and use only verified legacy operations.
