# ARK Universal
**3.0.0-rc.1 | Windows-first | release candidate**

One repository for a local AI execution harness: Universal PC MCP, ARK numerical and 3D production engine, and 110 task-routing skills. ARK connects an MCP-capable agent to real workstation tools, reproducible computations, Blender headless jobs and scoped Roblox Studio experiments. It does not contain an LLM or run an autonomous AI service by itself.

[Русский README](README.ru.md) · [Installation](docs/INSTALL.md) · [Architecture](docs/ARCHITECTURE.md) · [Operations](docs/OPERATIONS.md) · [Release status](docs/RELEASE_STATUS.md) · [Security](SECURITY.md) · [Upstream notices](NOTICE.md)

## What is implemented
- MCP: filesystem, processes, terminal, browser/desktop integrations, Git, task receipts, skill routing, authenticated HTTP and stdio. The unified server exposes ARK capability discovery and JSON job execution.
- Engine: authored geometry, SDF, retopology helpers, numerical sculpting, IK, motion checks, materials, UV checks, rendering, collision primitives, local evidence and bounded execution graphs.
- 37 registered Blender worker routes; the catalog is not a claim that every worker passed fresh integration testing.
- Optional adapters for local photo/depth models and Roblox Studio. These require separately installed programs/assets and compatible permissions.
- 110 skill definitions; wrappers can load original upstream resources from pinned checkouts.

## Quick start (PowerShell 7, Windows)
Install Git, Node.js 22 and Python 3.12. Run from this checkout:
```powershell
.\setup.ps1
.\ark.ps1 capabilities
.\ark.ps1 smoke
.\ark.ps1 mcp
```
Use the stdio MCP transport by default. It is a privileged local tool, not a public service. See the installation guide for optional packages, Blender executable and upstream skills.

## Layout
```text
engine/             Versioned runtime modules, tests, contracts
mcp/                Node.js MCP server and Windows integration
plugin/             Portable skill source and package manifest
docs/               Installation, architecture, acceptance and security
examples/           Minimal safe JSON jobs
setup.ps1           Local environment setup
ark.ps1             Single launcher
```

## Release quality
The local migration passed 357 regression-test executions across seven versions, including eight new negative regressions. Several old tests use local fixture files not distributed here. This is **not** a stable 3.0 release. The original 34 requirements remain, including unresolved semantic anatomy, rig automation, cinematic review and full Roblox skinning. A successful technical report is not artistic approval.

No personal files, tokens, user projects, downloaded weights, VDB caches, or proprietary character assets are bundled. This public repository does not automatically grant an open-source license to original ARK code; see NOTICE.md.

## Contributing
Use small, reproducible fixtures and isolated outputs. Include exact inputs, dependency versions, exit codes, failures, artifact hashes and scope limitations. Never reuse stale or unrelated evidence for a passing gate.
