# Stage acceptance — facts, not status colors

A stage is green only if ALL agreed criteria have reproducible evidence, no known blocker in its declared scope, and current tests on the exact source state. A partial PASS never closes a stage. Do not reduce scope without the owner's explicit approval.

| Stage | Current status | Accepted subgates | Blocking evidence still required |
|---|---|---|---|
| 1. Full source audit | IN_PROGRESS | Structural inventory and import graph; targeted findings A01–A46 across passes | Current per-file semantic review of every owned module, duplicate/dead-code and dependency review; unresolved risks traced to source and tests. |
| 2. Core and contracts | IN_PROGRESS | Strict MCP schemas, RU/EN router, 165 explicit registered runtime routes, JSON preflight, job hash, graph structural checks | All public routes have executable positive/negative fixtures and semantic input/resource contracts; legacy adapter compatibility coverage; multi-artifact transaction/recovery. |
| 3. Verification and orchestration | IN_PROGRESS | Independent cache replay, actual managed-process cancel/restart/timeout and kernel containment, strict no self-asserted release verdict | 34 full requirement verifiers and real artifact evidence; cross-manager concurrency/crash recovery, full emergency-stop scope and artifact provenance. |
| 4. MCP security | IN_PROGRESS | Auth/profile/session tests; direct path protections; actual backup/restore, bounded extraction, staged patch, native per-job resource limits, new private-directory ACL | Review every indirect access and execution backend; existing state migration, total quota/retention, same-user threat boundary, race/fault injection and deployment on clean Windows. |

Evidence: docs/audit/PASS-01.md through PASS-07.md. Current checks: file-integrity 17/17, task-resources 6/6, ACL two checks, security 25/25, HTTP 13/13, contracts 24/24, skills 40/40, task audit 11/11, containment 5/5, descendant probe PASS, Python 106/106, isolated actual MCP job PASS. Numbers overlap with past runs; they are not an estimate of percentage complete.

When resuming, read AGENTS.md and PROJECT_MEMORY.md, then this file. For each incomplete stage, enumerate acceptance tasks by file/operation, execute tests with explicit expected and actual behavior, fix the root cause and retest, save evidence. Update only demonstrated subgates. No publication until owner explicitly allows.
## Pass 08 update
398 structural files; 242 Python/JS syntax checks; 165 unknown-argument and 159 required-argument subtests; 394/394 Python executions; 16/16 indirect tests; actual Blender render/GLB/QA and isolated MCP job. 125 lexical reference candidates / 40 with none, not semantic coverage. Release requirements 0 verified / 8 partial / 26 blocked. Stages 1–4 remain IN_PROGRESS, 5–7 partial. Original gates unchanged. See CURRENT_INVENTORY.json and PASS-08.md.

## Pass 09–10 update
Fresh evidence: 20 route fixtures, actual cross-manager admission, cache lock, execution boundary checks; clean-source install and portable Python/MCP/actual SDK stdio suite PASS. Existing full stages 1–4 remain incomplete; no scope reduction. Clean install tested on current machine, not independent machine. See PASS-09.md, PASS-10.md and ../RELEASE_STATUS.md.
