# Installation
## Requirements
Windows 10/11, PowerShell 7, Node.js 22, Python 3.12 and Git. Blender is optional for numerical jobs. Use an explicitly selected executable with ARK_BLENDER_EXE. A known local test used Blender 5.4 alpha; stable LTS compatibility is not certified.

Run `./setup.ps1` to create an isolated Python environment, install core requirements and npm dependencies, and generate a local configuration. It does not start the server or configure a public tunnel. For an existing tested Python installation, set ARK_PYTHON to the absolute executable and use `./setup.ps1 -SkipPython`. Set ARK_BLENDER_EXE before setup if needed. Optional numerical libraries can be installed with pip -r requirements-optional.txt; native wheel availability varies. Models, templates and fixture datasets are separate and are not downloaded automatically.

`./ark.ps1 capabilities` lists operation signatures. `./ark.ps1 smoke` uses a fresh workspace directory, creates a simple FABRIK job and checks its report. `./ark.ps1 mcp` launches stdio MCP. For clients configure command pwsh, args -NoProfile -File followed by the absolute ark.ps1 path and mcp. HTTP is opt-in with local loopback only; use your own approved TLS/authentication integration.

Pinned upstream skill checkouts may be fetched with `./setup.ps1 -Upstream`. These are optional, keep upstream licenses and inspect their instructions. The repository contains skill wrappers, not every upstream script. A public GitHub clone does not install a ChatGPT plugin or attach a private app. Connect your own MCP server in your supported client.

## Local fixtures
Some legacy tests require old local Blender files, reports, models and templates. Do not copy third-party assets without rights. Use synthetic fixtures for portable CI. Actual Blender/Studio acceptance remains an independent gate.

For optional live Blender bridge, follow docs/OPERATIONS.md. Four wrapper tools are registered only when blender.enabled=true; 156 base tools are registered without the live bridge. The portable CI covers smoke and hardening, not full Windows/Blender/Roblox acceptance.
