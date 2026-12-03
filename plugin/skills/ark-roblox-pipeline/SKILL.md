---
name: ark-roblox-pipeline
description: Use for Roblox Studio games, Luau architecture, combat, NPCs, animation,
  physics, UI, world building, optimization and Blender-to-Roblox import.
---

# Roblox production
- Inspect live Studio place and source, scripts/services, playtest logs, and tool catalog. Preserve user work; do not assume Studio tools exist just because a connector is installed. If working on 3D use ark-blender-production and original `<ARK_HOME>\upstream\blender-skills\skills\blender-export-pipelines\SKILL.md` and `blender-game-optimization/SKILL.md`.
- Use modular Luau with explicit client/server boundaries. Server authoritative damage, inventory, currency and progression; validate types, permissions, rate limits, finite numbers, distance and game state. Use server-side checks rather than trusting remote event input. Test with multiple clients where possible. Persist with safe retry/idempotency and avoid overwriting existing player data during tests.
- Build vertical slice of real gameplay first. Animation needs distinct silhouettes, believable weight transfer, anticipation, contact, follow-through, readable telegraphs and synced gameplay markers. Design responsive UI, spatial sound, camera behavior and VFX with accessibility and performance considerations.
- Profile bottlenecks using actual Roblox metrics before optimizing. Use streaming, asset reuse, selective collision, spatial queries, bounded update loops, sensible LOD and texture budgets. Do not blindly preload the whole place or increase object count in the name of detail. Preserve visual quality based on measured device budgets.
- Verify actual playtest, console output, server/client behavior and visual screenshots when available. For exports check latest official Creator Hub documentation, reimport FBX, scale, axes, skeleton, weight limits and animation clips. Never claim Studio import without performing it.
