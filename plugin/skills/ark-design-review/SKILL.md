---
name: ark-design-review
description: Use for architecture design, codebase improvement, API boundaries, domain
  modeling and hard-to-reverse engineering decisions.
---

# Architecture and review
Consult `<ARK_HOME>\upstream\matt-skills\skills\engineering\improve-codebase-architecture\SKILL.md`, `<ARK_HOME>\upstream\matt-skills\skills\engineering\codebase-design\SKILL.md`, `<ARK_HOME>\upstream\matt-skills\skills\engineering\domain-modeling\SKILL.md` and relevant references. For an explicit grilling session use ark-grill-me.
- Inspect the actual module graph, interfaces, dependency direction and representative code paths. Identify concrete friction (change amplification, duplicated invariants, tight coupling, unstable interfaces, test seams) with file evidence.
- Separate requirements from implementation choices. Use concrete scenarios to stress-test terminology and boundaries. Compare alternatives against latency, memory, complexity, correctness, security, maintainability and migration risk. Avoid premature distributed architecture.
- Prefer cohesive deep modules with small interfaces and explicit ownership. Define invariants and how to enforce them. Propose migration in reversible increments with tests and rollbacks.
- Write a glossary or ADR only when useful; record actual tradeoffs rather than speculative prose. Ask about consequential unresolved product decisions, not facts accessible by tools.
- For review, rank findings by severity with file/line and reproducible impact, then suggest the smallest viable fix. Distinguish evidence from conjecture.
