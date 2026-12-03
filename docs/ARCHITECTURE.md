# Architecture
Agent -> MCP skill router -> trusted job manifest -> ARK dispatcher -> numerical or Blender/Roblox worker -> report and artifact hashes -> explicit reviewer -> acceptance.

The Node server uses the MCP SDK, a Windows task manager and local configuration. ark_runtime_capabilities queries the actual dispatcher. ark_runtime_run validates a project-scoped JSON job and starts a tracked process. The Python dispatcher keeps versioned legacy directories to preserve imports and compatibility. Blender workers run headless with scripts disabled and use explicit source/output paths. Runtime job manifests are trusted inputs, not a sandbox for hostile users. Model/Studio adapters are optional.

The unified package retains the old source layout rather than a high-risk rewrite. A future stable release should consolidate duplicate runtime modules and validate every backend with isolated end-to-end fixtures.
