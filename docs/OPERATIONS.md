# Operations
Use `ark.ps1 capabilities` or MCP `ark_runtime_capabilities` to retrieve actual operation signatures and worker names. The catalog is generated at runtime, not a frozen feature promise. Examples: fabrik, sdf_mesh, sweep_mesh, template_fit, sculpt_strokes, weight_audit, contact_audit, multi_effector_ik, regional_compare, execute_pipeline, cached_pipeline and release_gate.

To check a reviewed job from PowerShell without running it or writing a report:
```powershell
./ark.ps1 validate -Job ./examples/fabrik.json
```
This checks the [job structure](JOB_CONTRACT.md), not whether the computation will succeed. To execute a reviewed job, use `./ark.ps1 job -Job path/to/job.json` or MCP `ark_runtime_run`. Both launcher commands take one literal file path; quote paths containing spaces. The job must specify a new output file relative to its own directory.

For Blender headless jobs, select an explicit installed executable and create a project-local JSON worker spec with a distinct report/output. Do not run live scripts against unsaved work. For optional live bridge, configure blender.enabled=true in mcp/config.json, host 127.0.0.1 and your installed Blender MCP Pro port. Supported wrapper routes: blender_tools, blender_preflight, blender_call, blender_task_status. The previous standalone QA/review/export wrapper source is retained but not registered because its helper scripts are not included. Use engine workers or documented Blender MCP Pro tool calls, and independent technical/visual review. No task completion claim without evidence.

Optional Roblox jobs require a locally installed Studio and a separately approved test copy. No automatic asset publication. Optional photo models/templates are separately provided; never use arbitrary downloaded weights without license and hash review.
