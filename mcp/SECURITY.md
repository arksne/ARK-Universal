# ARK Universal — security and trust boundary (0.1 alpha)

## Supported deployment and owner trust

ARK runs code under the Windows account that starts it. It is a privileged automation framework, not a multi-tenant service, security sandbox, or malware analysis environment. Use a separate limited account or VM where appropriate. Do not run elevated, expose the raw port, or authorize untrusted clients. Do not send secrets in commands or job manifests.

The active source defaults to stdio; HTTP requires explicit selection and binds only 127.0.0.1 or ::1. Unauthenticated HTTP is rejected, even on loopback. A local stdio client and the static owner bearer token are trusted owner-level access. They can use arbitrary command tools, subject to tool-specific checks. The owner token is not a limited OAuth credential.

For HTTP, the canonical origin is the bound loopback origin unless config.auth.publicBaseUrl explicitly specifies a canonical HTTPS origin. Forwarded headers cannot set issuer/resource. Host and Origin must match the canonical or bound local origin. A TLS reverse proxy must preserve a permitted Host; external proxy setup is not covered by this pass. Do not use a public tunnel as a substitute for an isolation boundary.

## OAuth and administrative authority

The default OAuth profile allows only ark_runtime_capabilities. config.auth.oauthAllowedTools may contain explicitly chosen tool names. An operator can set config.auth.oauthFullAccess=true locally only after accepting owner-equivalent execution risk. An allowed tool may delegate to other operations or run code: an allowlist is not transitive capability isolation. Never allow a general runner, arbitrary shell, router, or code execution tool for an untrusted principal.

OAuth uses exact registered redirect URIs, S256 PKCE, mandatory client and redirect matching, canonical resource and mcp scope binding, expiring single-use codes, one-hour access and 30-day refresh lifetime, and rotating refresh tokens. The old access credential is revoked when refreshed. Omitted resource/scope are bound to this server's canonical resource and mcp scope. Tokens and codes are persisted as SHA-256 digests, not plaintext. The local state directory is still a trusted store; its Windows ACL and concurrent-writer integrity have not been certified.

The new OAuth state format preserves registrations but invalidates old grants on migration or canonical resource change. Clients must reauthorize after a future deployment. Owner token rotation revokes OAuth grants and closes sessions. This does not terminate already-started tasks. A session ID is bound to its original credential; refresh requires a new session.

OAuth cannot access owner panel APIs, change roots, rotate the owner token, or clear the panel stop switch. The panel accepts only an owner header; query-string tokens are rejected. The new panel keeps the owner token in page memory, not persistent browser storage. Public /health exposes only a minimal status. Auth request size, registration, pending grants and session counts have basic limits. Not a complete rate-limit/DoS review or independent OAuth conformance certification.

## Filesystem checks

Direct file tools check canonical and lexical paths against roots, deny paths and protected write paths; internal configuration, secrets and state are denied. Ambiguous Windows device paths, alternate data streams and hardlinked files are refused. Recursive list/search/tree operations skip protected and linked entries. Copy/move/delete/backup use bounded tree preflight; protected descendants and overlapping copy/move destinations are rejected. Archives created through archive_files also preflight sources. Backups must complete with a receipt before mutation when enabled; failure blocks mutation. Application checks are subject to TOCTOU, case-sensitive Windows directories, reparse-point variation and unreviewed indirect access paths. Existing archive extraction, patch grammar, backup restore provenance, arbitrary execution, debug, external MCP and app adapters require more review.

## Audit and emergency control

New audit entries contain only tool, timestamp, PID, outcome, error code and duration, not arbitrary argument contents. The audit API projects old entries to metadata. Old files are not erased or sanitized on disk. Task manifests, command logs, backups and application data can still contain sensitive content. Do not supply secrets there; ACLs, quotas and retention require further work.

Managed Windows TaskManager jobs use Job Objects to contain descendant processes and confirm cancellation by kernel active-process count. Pause/resume is direct-child only. Other backends and orphaned tasks are not globally confirmed stopped. Owner emergency stop is a cooperative application gate, not a Windows-wide shutdown or revocation of all prior side effects.

## Incident response and release status

Use owner emergency stop, isolate the machine/network when necessary, revoke credentials, inspect task status and logs locally, recover verified backups, and investigate external processes separately. Do not assume all tasks stopped simply because the server stopped. The historical installed MCP is independent of this checkout. No public deployment or live connector migration is included in audit pass 06. No independent security audit, full filesystem sandbox, or stable release certification is claimed. See docs/audit/PASS-06.md for the reproducible tests and remaining work.
## Pass 07 — local changes
Limited OAuth profiles now accept only code-reviewed oauthSafe tools. External MCP disabled by default; Claude discovery separately opt-in. Backup v2 verifies complete inventories; old unverified payloads are refused. Restore saves prior target; patch stages text-only hunks, archive extraction requires new destination. Native managed jobs default to 4 GiB commit, 32 processes, 75% CPU hard cap, 30 minutes and 8 MiB per log stream; 4 active/unconfirmed tasks per manager. CPU cap readback tested, actual workload utilization not benchmarked. New state/secrets directories use verified ACL current user + SYSTEM. Existing ACLs and historical backup/task state require explicit migration. Per-job limits are not global quotas, and this is not an OS sandbox. See docs/audit/PASS-07.md.

## Pass 08 — indirect access and artifacts
Crash input obeys project path policy and bounded reads. Inspector attachment requires debug.enabled=true and loopback. Remote Git requires git.allowRemote=true; push also git.allowPush=true. Restore requires explicit literal files and backups; bulk restore currently refused. Artifact payload uses .payload.ext separate from receipt, bounded 32 MiB and digest-verified on read; historical layout requires migration. Existing state untouched. Git hooks/filters, persistent terminal, other execution backends, untrusted repository isolation, aggregate quotas and concurrency remain open.
