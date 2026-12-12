# Active runtime job contract

The active entrypoint is engine/ark-universal-2.1.0/runtime/ark_v20.py (historical directory name). Project maturity: 0.1.0-alpha; historical published version identifiers are unchanged. No new public release.

## Job format
```json
{"operation":"fabrik","args":{"joints":[[0,0,0],[1,0,0]],"target":[0,1,0]},"output":"result.json"}
```
Exactly operation, optional args, output. Unknown fields, unknown operation names, extra/missing function parameters, duplicate JSON keys, nonfinite numbers, absolute/traversing report paths and existing report targets are rejected. JSON input budget 1 MiB. The report parent must already exist. Kernel-specific numeric, shape and resource checks remain within kernels.

Use `./ark.ps1 validate -Job path/to/job.json` (Python: `ark_v20.py job.json --validate`) for structural preflight only. The runtime returns JSON on stdout with exit 0 on success, or a JSON error on stderr with exit 2 for invalid jobs. It does not run the operation, launch Blender or write the output report. This is not a full dry run and does not reserve the output path.

Execute separately with `./ark.ps1 job -Job path/to/job.json` or Python `ark_v20.py job.json`. Python `--expect-sha256` binds the exact job bytes read by the runtime; MCP uses it in preflight and execution. External input files, nested manifests, local dependencies and live app state are not collectively frozen by this binding.

Exit codes: 0 explicit operation pass; 1 explicit negative result; 2 invalid job or execution error (JSON error on stderr). Reports contain the operation-specific result and strict boolean pass. For seven explicitly listed informational legacy operations, pass indicates execution only and verdict_scope=execution_only. It is not technical or visual certification. A failed runtime may leave partial artifacts; the report alone is published atomically using an exclusive same-directory hardlink, with no overwrite fallback. Requires supported filesystem hardlink behavior (tested NTFS). Multi-file transaction and crash durability remain incomplete.

## Migration
capabilities.operations enumerates all 165 callable routes with exact parameter signatures, origin and execution scope. Historical CLIs remain separately available for regression and recovery; active dispatch does not fall through to them.
- Historical mesh-producing calls use args.mesh_output (OBJ/STL/PLY), with a separate top-level output JSON report. Includes generate, detail, uv, section_loft, lathe, pipe, and prior 0.6 mesh adapters. cylinder_assembly uses args.mesh_outputs.
- The old calibrated masks/projections visual_hull is explicitly legacy_visual_hull; modern visual_hull retains its newer signature.
- execute_pipeline is the canonical report-producing DAG. IDs, dependencies, cycles, operations, required/extra parameters and statically declared report/output collisions are checked before executing the first node. Runtime-dependent inputs are checked at execution; graph execution is not atomic.
- execute_graph is compatibility for inline pure operations, limited to 40 tasks. File-producing inline graph nodes are rejected: migrate to execute_pipeline.
- cached_pipeline supports only the explicit cache allowlist; hits are independently recomputed (no compute speedup claim).
- Worker JSON must declare a new report (contact/perception use output), and known explicit artifact paths are checked against outer reports and each other. The worker report must exist, parse, and carry explicit pass=true for positive job-mode execution verdict. Directory fixtures still use exit code only. Blender --disable-autoexec is applied before loading source. This is not a complete per-worker schema, transactional guarantee, or sandbox. Generated output names, nested input manifests, every optional dependency and all 37 worker E2Es remain audit items.

See docs/audit/PASS-05.md for actual verification and limitations.