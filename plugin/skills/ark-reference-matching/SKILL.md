---
name: ark-reference-matching
description: Use for aligned image masks, reference landmarks, depth and optical flow comparisons.
---
# ARK 1.0 preview local runtime
Load ark-universal-core and relevant existing domain skills. Read `<ARK_HOME>\engine\ark-universal-1.0.0\RUNTIME.md`. Discover actual Universal PC MCP run_command or run_powershell tool. Use existing isolated Python `<ARK_PYTHON>` with `<ARK_HOME>\engine\ark-universal-1.0.0\runtime\ark_v10.py` and a new project-local JSON job, or documented Blender worker.
Operations: **silhouette_compare, landmark_compare, depth_compare, optical_flow**.
Use calibrated/aligned data and supplied masks; not semantic segmentation or inferred depth.
Check actual exit code and report. Preserve previous versions and live scenes. Missing evidence is not a pass. If the runtime is unavailable, disclose and use only verified legacy operations.
