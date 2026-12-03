# ARK 0.1 — audit pass 03

Local-only continuation, baseline d9b177f and preserved prior uncommitted changes. Read AGENTS.md and PROJECT_MEMORY.md before work. Scope: cached_graph and task lifecycle (tasks.js, runner.mjs, proc.ps1, tasks_tools.js, server.js). Not a full security audit.

## Findings and corrections
| ID | Before | After / status |
|---|---|---|
| A14 P0 | Replacing report and matching checkpoint digest produced a cache hit. | Each cache hit recomputes in a disposable workspace with snapshots of declared relative input files; compares actual bytes, checks input consistency. Forged result rejected. No compute speedup claimed. |
| A08 P1 | A recycled/stale PID from metadata was treated as a running task. | Runner-owned request/ack protocol; run/task/runner binding, fresh heartbeat, no PID-based recovered-task cancellation. Real recovered manager controls its owned direct child. |
| A18 P1 | Five leaked waiters in ~850 ms. | Bounded polling without callback accumulation; tested on active task. |
| A19 P0 | Unbound exit.json with code 0 accepted as completed. | Bound receipts, timestamp and exit-code validation; historical/unverified terminal metadata cannot authorize retry. |
| A20 P1 | Dead paused task stayed paused indefinitely. | Expired/missing heartbeat becomes orphaned (unknown process state); no unsafe control. |
| A21 P1 | readOutput read whole log and returned caller limit 1000 despite cap 32. | Bounded file reads with enforced server cap; no whole-file allocation. Disk log size still needs separate quota. |
| A22 P0 | Direct child cancellation does not guarantee whole process tree. | OPEN. A detached self-terminating test descendant wrote a marker after confirmed parent cancellation. Explicitly report unconfirmed descendants; no claim all processes stopped. |

## Trust boundary and design decisions
- Cache receipts and reports writable by the project are not independent trust anchors. Replay uses known allowed operations and temporary root; file-bearing compare_view has exactly two declared inputs and one output. Input/output aliases blocked. Replay assumes trusted runtime and stable filesystem; concurrent hostile writes and malicious code are not isolated. Caches can avoid overwriting a validated artifact, not save numerical compute. Do not claim cryptographic attestation or security against an attacker with arbitrary runtime write access.
- Task state directory is trusted local state, not authenticated against same-user modification. run_id is an execution identifier, not a secret or signature. Heartbeats and matching receipts distinguish accidental stale state, not malicious forged state. Control requests go to the owning runner; recovered metadata alone cannot signal a PID. Pause/resume checks Windows process creation timestamp against the same open process handle. Completion receipt follows log flush. Forced cleanup and retry of unknown tasks blocked. Direct-child cancellation is deliberately narrower than unsafe recovered-PID tree killing.
- A22 requires OS-level descendant containment (Windows Job Object or equivalent), created before untrusted child execution; verify kernel capability, nested job behavior, descendants, failure, crash, timeouts. Until then no full emergency-stop assurance. First ad-hoc descendant fixture was inconclusive; second used a positive started marker and demonstrated survival. Reproducer: node mcp/tests/task-descendant-probe.mjs (expected FAIL until fixed; not in passing smoke suite).
- Pending: task log disk quota, state directory ACLs and receipt authenticity threat model, full process restart/kill fault injection, multiple concurrent manager ownership, timeout semantics, UTF-8 pagination across byte boundaries, retry command/env policy. No live service or unrelated process control.

## Test receipts
Before: A14 test failed and replay metric absent; TaskManager synthetic suite 0/5. After: 12/12 release audit (includes 2 new A14 tests), 13/13 deep21, 89/89 current runtime suite, ark.ps1 test 8+12 PASS, task-audit 11/11 (includes real success, nonzero, recovered direct child pause/resume/cancel), MCP smoke PASS 160 tools/110 skills, contracts 24/24, git diff --check PASS. A22 real probe separately FAIL. Previous historical suite count 367 from pass 02; not rerun all seven in pass 03. Local CI extended with task-audit; no remote CI. Existing NumPy/skimage deprecation warnings.
Release status still 0 verified/5 partial/29 blocked (unchanged acceptance scope). No new version, push, published release, live MCP or user scene change.

## Next
A22 Windows process-tree containment and full lifecycle failure tests first, then A09 unified job/legacy contracts, A10 security, A06/A07 actual Blender adapters. Continue semantic audit per inventory; do not close global audit.