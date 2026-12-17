# Slice 4 verification

Scope: owner-authorized BYOA MCP, **isolated loopback development with synthetic
data only**. No push, remote PR, merge, public deployment or repository-setting
change. The first three local PR review boundaries remain separate.

## Implemented and exercised

| Control | Evidence |
|---|---|
| Established MCP/OAuth | Reviewed Python SDK 2.3.0; actual fixed-client S256/state/resource/callback flow with Claude Code 2.1.351 and Codex 0.164.0 |
| Native handoff | Claude private proposal `c3465f1e-5e61-4b08-a9d8-4a9388813771`; browser acceptance created `90b92ac4-eb3c-45d6-9aba-21349f0dcfb8` v1; explicit Codex version grant; a separate native Codex session retrieved `lantern-6741` |
| Default private / identity denial | Native Codex search returned nothing before a version grant; initialize denied after browser connection revocation; valid synthetic Bob OAuth identity denied by current DB policy |
| Credential lifecycle | Real Keycloak code/PKCE, both audiences, read-only scope, refresh rotation and token revocation for both client registrations; native MCP logout succeeded for both clients |
| Current authorization | Live AS and DB decisions, tenant/user/connection/policy/scope intersection, exact version grants; final delivery rechecks all observed versions; no browser-cookie substitution |
| Private proposals | Separate immutable payloads; no automatic canonical mutation; browser-only version-checked acceptance through the existing record service; trusted actor/connection/configured-client source, no executable attestation |
| PostgreSQL isolation | Real runtime-role RLS, cross-tenant/connection reads, search/count/error isolation, pool-context reset, restricted mutation/column privileges and audit rollback tests |
| Locking and revocation | Real PG barriers reproduce consent/regrant concurrency; final AS stall of 4.8s permits committed browser revocation with 7s lock wait; catalog verifies 10s statement/idle limits |
| Transport / untrusted input | Request/result/wire bounds, exact Host/Origin, duplicate/mismatched headers, unknown paths, WebSocket rejection, generic DB outage responses, malformed tokens/scopes/schema/IDs, stale updates and inert text |
| Browser UX | Nine strict-TLS browser cases cover new/update proposal review, current-text comparison, clearing notice, stale acceptance denial, exact/stale grants, unique panel after acceptance, no private panel after logout, and existing inbox/organization flows |

Native versions, hashes, scopes and the synthetic handoff are recorded in
[client evidence](reviews/slice4-client-evidence.json). Protocol observations were
2026-07-28 for Claude and 2025-06-18 for Codex; SDK tests also exercise 2025-11-25.
These exact client/profile results do not certify every client version or AS.
No provider credential was read/copied and no agent launcher is in KeepTabs.
Synthetic native titles/payloads were absent from application logs.

## Execution evidence

The final serialized `scripts/check.sh` passed: **538 security tests** (one
non-security test correctly deselected), then **539 complete-suite tests**, with
no skipped security checks. Strict mypy covered 57 source files. npm and hashed-lock
pip-audit reported zero known vulnerabilities; zizmor and gitleaks passed. All
**nine browser cases** passed separately. The source manifest is linked below. One earlier run
was invalidated by concurrently running another pytest process against the same
test database: its fixtures changed a global session count in an existing
negative test. No assertion or security control was changed; final backend tests
run serially. The UI harness waits for the real login-rate budget rather than
resetting/bypassing the unchanged runtime limiter.

- [Final local checks](reviews/slice4-check.txt): lint/format, strict mypy, frontend
  build, npm audit, complete security and complete Python suites, zizmor,
  hashed-lock pip-audit and secret scanning. Remote CodeQL and GitHub enforcement
  were not reverified or claimed.
- [Browser run](reviews/slice4-browser.txt): real Chromium, trusted TLS, real
  Keycloak and PostgreSQL; no ignored certificate errors.
- [Source binding](reviews/slice4-source-manifest.json): base `5cfb16b`, exact file
  digests and check-log hashes for the local Slice 4 snapshot.
- [Fresh schema comparison](reviews/slice4-schema-comparison.json): test DB rebuilt
  from empty through 0009; exact main/fresh schema-only equality plus 259 owner/ACL
  catalog entries covering database/schema/relation/column/functions. Function
  bodies, SECURITY DEFINER/search_path, triggers, RLS flags/policies, constraints,
  defaults and indexes match. Main record data was preserved.

## Independent static review

An existing Claude Code installation reviewed inert supplied text outside the
repository with execution tools **empty**, MCP servers **empty**, settings sources
empty and no repository execution. The raw review text and input/source manifests
are preserved: [initial](reviews/slice4-initial.txt),
[follow-up](reviews/slice4-followup.txt), [final](reviews/slice4-final.txt),
[closure](reviews/slice4-closure.txt). This is independent AI static review, not
independent test execution or human review.

The initial blocking duplicate-key defect is fixed and covered through acceptance
and logout. Follow-up fixes cover network work before pool checkout, lock order,
revocation wait, exact transport boundary routing, full update replacement review,
rate-limit/outage handling, active-grant capacity and explicit reconsent semantics.
The final verdict is **PASS WITH CONDITIONS** for local synthetic use: finish the
serialized exact-source checks and bind schema/source evidence. The linked final
results and manifests fulfill those execution/evidence conditions; no broader
readiness or approval is inferred.

## Remaining limits

- **Java CVE-2026-91403 exception expires 2026-12-31**. Existing loopback,
  synthetic-data and no confidential/public-deployment restrictions remain binding;
  no image digest or exception restriction was changed.
- Hostname-based external AS deployments still need resolver-shutdown deadline
  validation. `asyncio.run` can await OS DNS work beyond the async deadline. The
  verified numeric-IP reference avoids that path; failures remain closed.
- A grant racing an edit can fail as generic 404 rather than 409; no stale grant
  is created. A lost committed proposal receipt may lead to duplicate intake.
- Existing AS refresh credentials for the same user/client may obtain tokens for
  new browser consent. Reconsent starts an empty connection; use AS revocation
  to invalidate the underlying credential. Public IDs do not attest executables.
- SQL deletion removes record versions and linked proposal payloads, retaining
  metadata tombstones. Backups/WAL/physical remnants, arbitrary copies and earlier
  agent deliveries remain outside the deletion guarantee. No shared derivatives,
  publication, provider invocation or broader source provenance is claimed.

See [configuration](../slice4-mcp.md), [authentication ADR](../adr/0003-mcp-authentication.md)
and [dependency review](slice4-dependencies.md). Standalone task features remain frozen.
