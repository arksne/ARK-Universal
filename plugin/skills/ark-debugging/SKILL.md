---
name: ark-debugging
description: Use when a build, test, MCP connection, Blender script, Roblox gameplay
  feature, or application behaves unexpectedly. Applies Superpowers systematic debugging.
---

# Root-cause debugging
Load `<ARK_HOME>\upstream\superpowers\skills\systematic-debugging\SKILL.md` and, where relevant, `<ARK_HOME>\upstream\matt-skills\skills\engineering\diagnosing-bugs\SKILL.md`.
1. Reproduce with a minimal case; capture exact errors, environment, versions, timing and expected vs observed behavior. Inspect the full failure chain before modifying code.
2. Trace data and control flow across boundaries. Check working cases, recent changes, logs, inputs, outputs, and invariants. Add targeted temporary instrumentation instead of guessing. Distinguish symptom and cause.
3. State one falsifiable hypothesis and test it with a minimal change or experiment. If disproved, update the model of the system rather than accumulating speculative patches.
4. Fix the proven root cause, add a regression test, rerun original reproduction and relevant integration tests. Remove temporary instrumentation unless useful and appropriate.
5. If several attempts fail, stop piling on fixes; reassess architecture and missing evidence. Report the true blocker. Do not hide errors or weaken tests just to get green.
