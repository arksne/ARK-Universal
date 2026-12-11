# Installation
## Requirements
Windows 10/11, PowerShell 7, Node.js 22, Python 3.12 and Git. Blender is optional for numerical jobs. Use an explicitly selected executable with ARK_BLENDER_EXE. A known local test used Blender 5.4 alpha; stable LTS compatibility is not certified.

Run `./setup.ps1` to create an isolated Python environment, install core requirements and npm dependencies, and generate a local configuration. Core transitive dependencies are pinned in requirements-core-constraints.txt. It does not start the server or configure a public tunnel. For an existing tested Python installation, set ARK_PYTHON to the absolute executable and use `./setup.ps1 -SkipPython`. Set ARK_BLENDER_EXE before setup if needed.

`./ark.ps1 capabilities` lists operation signatures. `./ark.ps1 smoke` uses a fresh workspace directory, creates a simple FABRIK job and checks its report. `./ark.ps1 mcp` launches stdio MCP. For clients configure command pwsh, args -NoProfile -File followed by the absolute ark.ps1 path and mcp. HTTP is opt-in with local loopback only; use your own approved TLS/authentication integration.

Pinned upstream skill checkouts may be fetched with `./setup.ps1 -Upstream`. These are optional, keep upstream licenses and inspect their instructions. The repository contains skill wrappers, not every upstream script. A public GitHub clone does not install a ChatGPT plugin or attach a private app. Connect your own MCP server in your supported client.

## Optional Python packages

Skip this step for the core setup. Install only the packages your task needs, using the same Python executable as `ark.ps1`. For example, to add DuckDB at the version pinned by this checkout, run from the repository root in PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m pip install -c .\requirements-optional.txt duckdb
```

Only if you need the **entire optional set**, use this command instead:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r .\requirements-optional.txt
```

These commands assume the default project environment. If you set `ARK_PYTHON`, replace `.\.venv\Scripts\python.exe` with `$env:ARK_PYTHON`; otherwise, if `local.settings.json` specifies `python`, use that executable. Native wheels may not be available for every package on your platform. Models, templates and fixture datasets are separate and are not downloaded automatically.

## Local fixtures
Some legacy tests require old local Blender files, reports, models and templates. Do not copy third-party assets without rights. Use synthetic fixtures for portable CI. Actual Blender/Studio acceptance remains an independent gate.

For optional live Blender bridge, follow docs/OPERATIONS.md. Four wrapper tools are registered only when blender.enabled=true; 156 base tools are registered without the live bridge. The portable CI covers smoke, contracts, file integrity, OAuth, task containment/resources, concurrency and actual stdio integration, not full Blender/Roblox or security acceptance.

## Verify the installation
After setup, run from the repository root:

```powershell
.\ark.ps1 smoke
.\ark.ps1 test
npm --prefix mcp test
```

The first command checks FABRIK on a new workspace. The second runs the portable Python test suite. The npm test command runs disposable fixture suites and an actual SDK stdio client against temporary server state. npm --prefix mcp run test:quick runs the contract and stdio tests only. The old tests/gates.mjs is historical and not the supported portable test entrypoint. Do not run that legacy suite against an existing workstation. The first clean-source test used cached package downloads but no existing project environment. Optional dependencies, upstream resources and production workers remain separately tested.
