---
name: ark-verification
description: Use before reporting that code, tests, builds, a model, an animation,
  a deployment or an integration is complete or fixed. Evidence-based acceptance gates.
---

# Verification before delivery
Source: Superpowers verification-before-completion; full original `<ARK_HOME>\upstream\superpowers\skills\verification-before-completion\SKILL.md`.
- Identify the exact command, inspection, or acceptance check that would prove each claim. Run it freshly when feasible. Read exit status and substantive output, not only success flags. If a long task is still running, report running, not finished.
- A lint pass is not a build; a build is not functional acceptance; a changed file is not a fixed bug; a saved PNG is not a reviewed render; an FBX export is not Roblox import; a created plugin is not an installed or activated plugin.
- For regressions, reproduce before/after; check that tests detect the failure. For delegation, inspect artifacts and diff instead of trusting a success report. For a visual deliverable inspect actual images and compare requirements; disclose if no vision is available.
- Check deliverable existence, size, format and usability; run relevant integration tests. State exactly what passed, failed, skipped or could not be verified. Never substitute confidence for evidence.
