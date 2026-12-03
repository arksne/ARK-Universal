# ARK 0.1 — audit pass 06 (A10, auth / path / backup boundary)

Baseline d9b177f; existing uncommitted work preserved. Read AGENTS.md and PROJECT_MEMORY.md. Local changes only. Tests use temporary fixture files, fake credentials, a real isolated ephemeral loopback listener and a test registry. No live token/config content read, no live server restart or remote changes.

## Confirmed defects and targeted corrections
| ID | Before | After |
|---|---|---|
| A30 | Canonical junction resolved inside roots but bypassed lexical deny/protected paths. | Canonical + lexical checks, fail-closed realpath, Windows path ambiguity and hardlink rejection. |
| A31 | Recursive search read a protected fixture file despite direct read policy. | Per-entry checks in walk, list, tree, search; preflight copy/move/delete/backup/archive sources and reject overlap. |
| A32 | OAuth exchange did not require client ID / redirect, allowed malformed PKCE and refresh without client. | Exact client/redirect, strict S256 syntax, one-time grants, strict refresh client, resource and scope binding. |
| A33 | Invalid redirect fragments/userinfo and arbitrary resource/scope accepted. | Strict redirect policy and canonical audience, reject invalid values. |
| A34 | OAuth credentials persisted plaintext. | Digest-only v2 store, own-property lookups, TTL, refresh rotates access and refresh, canonical resource changes revoke old grants. |
| A35 | HTTP allowed auth.mode=none, arbitrary bind and trusted request forwarded headers. | Loopback authenticated listener only; fixed canonical origin, Host and Origin check, minimal health. |
| A36 | OAuth could use owner panel APIs; query string owner token accepted; session identity not credential bound. | Owner-only panel, header-only credentials, explicit OAuth tool profile, session bound to credential and role, owner rotation revokes OAuth grants. |
| A37 | Audit retained arbitrary args and legacy API returned raw entries. | Metadata-only new entries and projected old API results. No deletion of old logs. Panel no persistent token storage. |
| A38 | write_file started mutation before async backup completed; mocked delayed backup observed new bytes and missing receipt. | Await backup before covered mutations; backup failure blocks mutation; successful receipt returned. |
| A39 | Copying onto same source with overwrite could delete source. | Overlap rejected before mutation; recursive copy option checked before destructive overwrite. |

## Verification
Original unit reproduction: 1/11 PASS (10 failures), after path and OAuth fixes 11/11. Expanded security-audit.mjs final 24/24. HTTP suite 12/12 using real local requests and SDK initialize/list/call flow; initial Host test using fetch did not send requested header (11/12), replaced with native http.get; final 12/12. OAuth registration/owner approval/code exchange, profile listing and denied mutation handler, cross-token session and revocation tested with fixture credentials. Persisted digest state reopened and audience change verified in temp store. Backup sequencing test used mock async backup, not full disk recovery E2E. Security tests do not prove Windows ACL or all file-system paths.
Fresh regressions: MCP contracts 24/24, portable skills 40/40, TaskManager 11/11 (actual test processes), active Python 106/106. No fresh live-config ARK runtime MCP smoke in this pass; previous pass 05 remains historical evidence. Local CI adds both security suites; remote CI not run. git diff --check PASS.

## Decisions and remaining blockers
- Default OAuth profile intentionally restricted to ark_runtime_capabilities; owner may configure explicit tool list. Full trusted owner-equivalent mode requires local explicit opt-in. This changes future connector access; existing working config and installed server not changed.
- Configured publicBaseUrl required for a stable external HTTPS audience. Public tunnel/proxy migration and real ChatGPT OAuth reauthorization not tested. Old state grants invalidated on actual future migration; no live credentials changed.
- Not a sandbox: owner/stdio/arbitrary shell or Python jobs have user privileges; allowlisted tool delegation is not confined. Windows ACLs, same-user state tampering, race/TOCTOU, multi-manager concurrency, resource/disk/CPU/memory quotas and output limits remain open. Directory archive extraction and patch grammar not fully audited (removed unsafe git-apply flag only). Backup restore payload integrity and real backup/restore E2E pending. Other indirect file access via git/debug/router/browser/artifacts/app workers, full emergency-stop behavior and downstream permission scopes remain open. No complete OAuth conformance or adversarial third-party assessment.
- A10 remains IN_PROGRESS. Next pass 07: execution/resource and indirect-file trust boundary (command permissions, task log quotas, archive/patch/restore contracts, state ACL/provenance) before A06/A07 Blender backend. Maintain version 0.1-alpha and no push. Release matrix unchanged 0 verified / 5 partial / 29 blocked.