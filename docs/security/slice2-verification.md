# Durable Inbox — local implementation evidence

Scope: owner-authorized Slice 2, 2026-12-17. **Implemented and locally verified with
synthetic data**, not publicly deployed or merged. Slice 1 is independently
reviewable at `115feae`; this slice builds on it. No dependency, image, service,
repository-setting or workflow change. The one-shot Alembic connection now closes
explicitly; a fresh temporary PostgreSQL database passed migrations 0001–0003 and
runtime create/edit/history/purge, then was removed. The [Slice 1 review and CVE triage](slice1-focused-review.md)
remain applicable, including the one local-only High Java exception expiring 2026-12-31.

| Control | Implemented / verified evidence |
|---|---|
| INV-01/02: tenant, user, object isolation | Shared `RecordService` authenticates inside every transaction; explicit scoped SQL plus forced RLS on heads/versions; two-user denial for read/list/edit/archive/history/purge/cursor, mismatched/missing context, pooled reuse and cross-tenant insertion tests |
| INV-04: current authority | Real session revocation, inactive user/workspace and freshness expiry deny every operation; final expiry/denial rolls back mutation; payload reads/history/list lock heads through final authorization, serializing deletion |
| INV-05/06: inert private input | Plain text only; strict schemas reject identity/classification overrides, control characters, size excess and selected secret patterns; actual request-byte bound before parsing; React text rendering, exact Origin/CSRF on every mutation, no response cache/browser storage |
| INV-07: atomic metadata audit | DB triggers and deferred head/version consistency; actual audit-insertion failure rolls back create/edit/archive/purge; runtime cannot change versions or write audit; privilege tests require SQLSTATE 42501 |
| Lost updates / deletion races | Expected version plus conditional update; DB-observed lock races edit/edit, edit/purge and archive/purge in both orderings; exactly one mutation/audit wins |
| Durability | New service pool and new session read committed versions; actual application + PostgreSQL restart, new OIDC login, current and original versions retrieved; synthetic smoke record then purged |
| Browser behavior | Real trusted-TLS OIDC, capture/reload/edit/history/conflict/archive/purge; logout/new browser persistence; revoked/rotated-session draft recovery; account change does not render another workspace into stale UI |

Evidence: `tests/security/test_inbox.py`, `test_inbox_concurrency.py`,
`test_request_limits.py`, existing Phase 0/Slice 1 regressions, and
`web/tests/inbox.spec.ts` / `workspace.spec.ts`. Local logs/screenshots are under
`.context/`: `inbox-review-regressions.log`, `inbox-browser-final.log`,
`inbox-restart.log`, `restart-evidence.json`, `inbox-mutation-evidence.json`,
`slice2-desktop.png` and `slice2-mobile.png`. Four deliberate weakenings (RLS,
immutable-history grant, audit trigger, optimistic update predicate) each made its
specific regression fail; the harness restored the exact controls in `finally`
and the final checks use the restored implementation. These local artifacts are
not repository secrets or substitutes for remote CI.

Independent static review followed the [repository procedure](independent-review.md),
using the installed `gstack-claude` skill in the same restricted tool-free fallback as Slice 1: no repository execution,
MCP tools or OS-sandbox claim. [Raw initial review](reviews/slice2-initial.txt),
[exact input manifest](reviews/slice2-initial-manifest.json), and
[effective capabilities](reviews/slice2-capabilities.json). Initial verdict:
**PASS WITH CONDITIONS**, no local/synthetic blocker. Its C1–C3 and L1–L7
corrections are implemented: lock-observed races, meaningful hostile-title DOM
assertions, stale-CSRF/account recovery, insert guard, read/purge serialization,
direct ASGI byte test, exact privilege failures, final-check reachability, startup
RLS checks and honest best-effort credential-pattern wording.
[Follow-up](reviews/slice2-followup.txt) closed those items. Its N1 NULL SQL
precondition and N2 list/edit consistency observations were corrected; the
[final scoped correction review](reviews/slice2-final.txt) returned **PASS**.
[Follow-up manifest](reviews/slice2-followup-manifest.json) and
[final correction manifest](reviews/slice2-final-manifest.json) bind their inputs.
Final additions address the review's remaining evidence notes: a lock-observed
list waiting on an edit returns the new title/version, runtime isolation is
explicit READ COMMITTED, and a fresh migration smoke verifies the finalized 0003.
The original unpublished Slice 1 checkpoint was replaced only to lay out source
hashes without secret-scanner false positives; no scanner rule was changed.

## Editing and permanent deletion

Normal edits and archive append full immutable versions with server-generated
version IDs; archived records cannot be edited. Every existing-record mutation
requires the current expected version. A current owning browser session with
same-origin/CSRF can permanently delete an active or archived record: all live
SQL title/description versions disappear atomically; a non-content tombstone and
metadata-only audit remain. Old version reads/history then return 404. A browser
session is authority for this private-data action, **not proof of human presence**.

Purge does not prove physical erasure from dead tuples/WAL/backups/SSD, recall
already delivered bytes or delete a user's copies. No backups are configured;
backup retention, purge-ledger replay on restore, retention quotas and broader
operations remain **specified/unverified**, required before real confidential data
or public use. No derivation, sharing, task kinds, search or external integration
was introduced. The reusable service admits only the server-established browser
channel now; a future separately authorized gateway needs its own credential,
scope/channel and actor enforcement, while reusing these transactions and rules.

Local final checks: `scripts/check.sh` runs all Phase 0 and current security gates;
330 tests (329 security), strict Python/TypeScript checks, frontend build, zero
known Python/npm dependency findings, zizmor and full-history gitleaks. Six real
Playwright cases exercise the built app with trusted TLS. No remote CI, repository
settings or independent human review is claimed. Raw check/source hashes are
recorded in `slice2-source-evidence.json` when the final run completes.
