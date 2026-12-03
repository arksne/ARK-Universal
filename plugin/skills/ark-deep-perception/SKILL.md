---
name: ark-deep-perception
description: Inspect saved Blender geometry, materials, rig, ray hits, sections, scene changes and structured code without screenshots.
---
# ark-deep-perception
Read `<ARK_HOME>\engine\ark-universal-0.6.0\RUNTIME.md` on the authorized workstation. CPU jobs: `<ARK_PYTHON>` with `<ARK_HOME>\engine\ark-universal-0.6.0\runtime\ark_v6.py` and absolute project-local job.json; use actual Universal PC MCP run_powershell/run_command. Job schema and worker contracts are in RUNTIME.md. Use versioned outputs, no overwrite; check report and exit code. If runtime unavailable disclose and use verified 0.5 fallback. No unattended agent, no elevation or new service.

Use `ark_perception_blender.py` with exact collection and optional object names, explicit frames, rays and plane. Read focused JSON slices: world matrices, evaluated topology, bounds, surface dihedral stats, material node graphs, bone head/tail, ray intersections and sections. Use `mesh_perception` for OBJ/STL/PLY spatial raycast and slice, `scene_diff` for named component/graph changes. Coordinates are in source world/mesh units; no automatic semantic recognition, occlusion proof, or precise curvature tensor. For code `code_inspect` gives Python AST symbols/imports; use existing project tools for other languages. Preserve source and compare hashes. Do not substitute numeric reports for actual image review where appearance matters.
