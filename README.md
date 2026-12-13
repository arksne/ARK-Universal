# ARK Universal

Local development: read [AGENTS.md](AGENTS.md) and [PROJECT_MEMORY.md](PROJECT_MEMORY.md) before any ARK task.

**0.1 alpha maturity | Windows-first | working preview**

Historical package/tag identifiers remain 3.0.0-rc.1. This source revision is not a certified stable release.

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
.\ark.ps1 test
npm --prefix mcp test
.\ark.ps1 mcp
```
Use the stdio MCP transport by default. It is a privileged local tool, not a public service. See the installation guide for optional packages, Blender executable and upstream skills.

With Blender installed, [check an animated skinned GLB](tools/blender_handoff/README.md) by exporting a selected rig and measuring its motion in a fresh import. The standalone demo needs no MCP server.

[Check weight transfer and body clearance](tools/motion_physics/README.md) from measured bone tracks. The Python CLI flags a sliding foot, an off-balance pose or an arm crossing the torso between frames. It compares an edited take against locked samples without editing your rig.

[Audit a saved armature without editing it](tools/motion_physics/SUPPORT_AUDIT.md). See when a load leaves too little support or a planted marker slips, even without a mesh. The read-only command reopens the take and verifies the measured poses. Use [`--rigid-chains`](tools/motion_physics/SUPPORT_CHAINS.md) to follow a hand or foot through up to eight parented bones and check supported motion between samples. If the channels have different key times, use [`--independent-keys`](tools/motion_physics/SUPPORT_INDEPENDENT.md) instead to check for brief shifts near a key without rebaking the take. Add [`--window 40 44`](tools/motion_physics/SUPPORT_INDEPENDENT.md#inspect-part-of-a-longer-take) to check just those frames against the original foot placements.

[Check the deformed surface in Blender](tools/motion_physics/SURFACE.md) when a twist leaves the bones in place but a sleeve clips through the chest. Inspect the intersecting faces at selected subframes, including two separate regions of one mesh.

[Repair one animation key in a copy](tools/motion_physics/REPAIR.md). Test explicit alternatives against the sleeve, body balance and planted feet. Only the smallest passing edit is saved; if none pass, you get a report without a new scene.

[Bound motion between probes](tools/motion_physics/RIGID_SWEEP.md) for two rigidly weighted regions. Add `--require-rigid-sweep` to reject a correction that looks clear at every sampled 1/64 frame but fails between them. Unsupported paths are not approved.

[Catch a fast twist or weight shift](tools/motion_physics/KEYED_SWEEP.md) with `--require-keyed-sweep`. Check the original and each correction at actual action keys and nearby midpoints. Only a supported, synchronized rigid path can pass, even if all the sampled poses look clear.

[Check balance and foot drift between samples](tools/motion_physics/SUPPORT_SWEEP.md) with `--require-support-sweep`. A loaded arm can clear the torso but move too far between keys. For supported rigid tracks, require a bound on the projected center of mass and on each planted marker before saving a correction.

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
The current revision passed a clean-source installation on Windows 10 (new Python 3.12 virtual environment and npm install), the 67 portable Python checks, the full portable MCP test command and a real SDK stdio client performing a confirmed FABRIK job. See [release status](docs/RELEASE_STATUS.md) for the exact tested scope. 165 runtime operations, 156 base MCP tools and 110 skill definitions are registered, not individually certified. Optional Blender/Roblox/GUI/browser/debug and upstream resources require separate setup and verification. The owner-level server executes with workstation user privileges; it is not a sandbox. Do not expose it to untrusted clients.

No personal files, tokens, user projects, downloaded weights, VDB caches, or proprietary character assets are bundled. This public repository does not automatically grant an open-source license to original ARK code; see NOTICE.md.

## Contributing
Use small, reproducible fixtures and isolated outputs. Include exact inputs, dependency versions, exit codes, failures, artifact hashes and scope limitations. Never reuse stale or unrelated evidence for a passing gate.
