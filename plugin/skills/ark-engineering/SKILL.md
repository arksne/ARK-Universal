---
name: ark-engineering
description: Use for coding features, refactors, Rust, Python, TypeScript, Luau, system
  implementation and code review. Integrates the Superpowers TDD and planning workflows.
---

# Engineering workflow
Upstream: `<ARK_HOME>\upstream\superpowers\skills\writing-plans\SKILL.md`, `<ARK_HOME>\upstream\superpowers\skills\test-driven-development\SKILL.md`, `<ARK_HOME>\upstream\superpowers\skills\requesting-code-review\SKILL.md`, and `<ARK_HOME>\upstream\matt-skills\skills\engineering\code-review\SKILL.md`. Read those relevant to the task, including referenced files where useful.
- Inspect repository layout, git status, existing tests, project instructions, dependency and runtime versions. Do not overwrite dirty user changes.
- Identify externally observable behavior and failure cases. Prefer small vertical slices with explicit acceptance checks. Record tradeoffs that actually matter. If the task is small, skip excessive ceremony.
- For behavior changes, write a focused failing test; run it and confirm it fails for the intended reason. Implement the smallest correct fix; run test again; refactor only under green tests. Add boundary, regression, integration, and security coverage appropriate to risk. For non-testable changes explain and use a reproducible alternative.
- Check API contracts, ownership, lifetimes, async cancellation, input validation, timeouts, resource budgets, error paths and backwards compatibility as relevant. Do not introduce dependencies without evaluating their necessity and license.
- Review diff against requirements, check unintended changes, run actual build/test/lint commands. Seek independent review if an actual reviewer tool is available; otherwise label it self-review. Do not fabricate CI or delegate to nonexistent agents.
- Use worktrees or separate branches when appropriate and authorized; avoid destructive git operations or pushing without user scope. Apply ark-verification before final delivery.
