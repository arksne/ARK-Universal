---
name: ark-deep-tool-control
description: Use for agent-side structured MCP inspection and precise control of Windows, browser, code and Blender without unnecessary screenshots.
---
# ark-deep-tool-control
Read `<ARK_HOME>\engine\ark-universal-0.6.0\RUNTIME.md` on the authorized workstation. CPU jobs: `<ARK_PYTHON>` with `<ARK_HOME>\engine\ark-universal-0.6.0\runtime\ark_v6.py` and absolute project-local job.json; use actual Universal PC MCP run_powershell/run_command. Job schema and worker contracts are in RUNTIME.md. Use versioned outputs, no overwrite; check report and exit code. If runtime unavailable disclose and use verified 0.5 fallback. No unattended agent, no elevation or new service.

Discover actual MCP schemas; use existing browser_accessibility_tree and browser_get_dom before screenshots; DOM and AX verified on isolated local fixture. Use inspect_ui_tree for accessible Windows controls; Blender custom canvas exposed only top-level window, use saved scene worker for geometry. Use bounded read-only inspection first, explicit targets, permissions, actual feedback and verify state after action. Run new local commands via ark_v6.py `capabilities` and documented JSON operations, not imaginary MCP endpoints or slash commands. No new server or permission elevation. Combine tools in small reversible steps, keep user files and live sessions safe. Use 0.5 checkpoint runner for long pipelines; no autonomous background work beyond actual supported job tools.
