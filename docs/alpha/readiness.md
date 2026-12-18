# Personal Alpha Readiness — 2026-12-18

Historical acceptance snapshot at `674c2b6`, before owner-authorized publication.
See [publication verification](publication-verification.md) for current PRs,
subsequent security findings, operational evidence and outstanding conditions.

**Ready for a bounded local trial with synthetic data, through the existing Java
exception only.** No confidential-data/public-deployment readiness, publication,
human security sign-off or merge approval is claimed. New feature development
remains frozen. [Install](quickstart.md), [three workflows](workflows.md),
[revoke/troubleshoot](troubleshooting.md), [publication preparation](publication.md).

## Verified capabilities

| Capability | Local evidence |
|---|---|
| Private browser capture, organization, persistence and history without AI | Full backend checks and nine real OIDC/strict-TLS browser journeys |
| Browser session, MCP consent/grant and canonical-mutation separation | Real IdP tokens + PostgreSQL/SDK integration journey; bearer-only browser acceptance denied; browser logout leaves separate MCP authority intact |
| Private duplicate intake and reconciliation | Duplicate submissions have distinct private receipts; no canonical change before browser acceptance; repeated same-receipt acceptance returns 409 without another version; conflicting updates reject; stale grants stop search/count disclosure |
| Cross-agent handoff | Explicit pinned Claude Code 2.1.351 submitted; browser accepted and granted v1 to Codex 0.164.0; separate Codex session searched/read checksum `opal-7942`, omitted from its prompt |
| Unauthorized identity, revocation, audit | Real Bob AS identity denied; foreign browser object unavailable; connection revocation denied existing token; accepted proposal/version audit atomic and content-free |
| Hostname IdP deadline | Actual HTTPX `getaddrinfo` fault: 50ms deadline previously returned 656ms, now 51ms while DNS still blocked. Real PG proposal/audit roll back and connection revocation succeeds before DNS cleanup |

`scripts/check.sh`: **548 security tests; 549 total**, strict mypy (63 source files),
Ruff/format, production web build, npm/pip audits with zero known findings, offline
zizmor and Git secret scan passed. Existing Phase0 security tests/workflows and
runtime/image locks are unchanged. `npm test --prefix web`: **9 passed**, no TLS
bypass. After review, stronger DNS event-order/recovery and synthetic receipt-expiry
checks passed (4 cases); lint/types remained clean. See
[verification/source binding](../security/slice5-verification.json).

## Security closure and limits

- **DNS gap closed for each AS exchange.** Five-second caller deadline includes
  hostname resolution/cleanup; four admitted exchange workers, each owning a
  one-thread resolver executor. Timed-out work retains admission even after
  Python 3.12 Runner's 300-second join expires. No late identity/cache/fallback.
  A real OS hang can exhaust all MCP auth and delay process exit. This is not a
  five-second end-to-end tool SLA or an OS syscall-cancellation guarantee.
- **Focused integration review:** independent, tool-free AI static review and
  [follow-up](../security/reviews/slice5-followup-review.md), both PASS WITH
  CONDITIONS for local synthetic use. F1 redundant post-commit authorization could
  hide a committed proposal receipt: fixed by returning the receipt from the
  already-authorized/audited submit transaction. F2 Runner join could release
  capacity before DNS ended: fixed by separately owning/joining its executor.
  F3 per-exchange wording and F4 newest 20 proposal visibility corrected. Follow-up
  test recommendations now prove join completion ordering and recovery; AS-expiry
  injection is explicitly synthetic. Read delivery still rechecks exact versions.
  The reviewer used Claude Code 2.1.352 with no tools/MCP; this is not human review,
  independent execution or compatibility approval for that client version.
- **Java blocker remains.** Fresh Trivy scan of the unchanged Keycloak 26.8.3 digest
  found one High, CVE-2026-91403, no Critical and no fixed package listed. The
  official tag still resolves to the selected digest. Vendor `will_not_fix` does
  not mean safe: intermediate-only correction was insufficient; successor
  CA-store/root fixes are tracked. [Reassessment](../security/slice5-container-review.json).
  **Expiry stays 2026-12-31 UTC; no extension.** Local startup refuses afterward;
  the owner must stop already-running reference services by expiry. A reviewed
  patched image, fresh scan and trust-store verification are required to retire
  the exception. Confidential/public scope remains blocked pending separate review
  and explicit authorization. No substitute package/image was introduced.
- **Deletion limits preserved.** SQL purge removes record versions and linked
  proposal payloads atomically, retaining metadata tombstones. It cannot recall
  WAL/backups/MVCC remnants, unrelated copies or content delivered to clients.
  [Lifecycle contract](../security/data-lifecycle.md). There is no production
  backup/restore-erasure readiness claim.

## Observed usability and timings

| Measured operation | Time | Conditions |
|---|---:|---|
| Fresh `setup-ci` |36.98s| New configuration, venv/npm modules and three DBs; warm caches, preinstalled tools, pretrusted development certificate |
| First browser login + workspace |1.26s| Automated OIDC, separate from setup |
| Policy enable / two browser consents |0.23s /0.44s| Automated; excludes reading/copying/configuration decisions |
| Native OIDC login Claude / Codex |2.77s /0.95s| Real native PKCE/state/exact resource and callback |
| Browser capture |0.049s median| Three automated samples 0.060/0.048/0.049s, fill through HTTP 201 |
| Pinned Claude proposal capture |6.58s| N=1, native startup through exit, including external provider latency |
| Browser acceptance + exact grant |0.27s| Automated, excludes human review time |
| Separate Codex retrieval |20.03s| N=1, search+get, native startup/provider latency included |

These are measured stages, **not total human onboarding time or p95 promises**.
Cold downloads, first OS trust prompt, manual configuration/consent and a
longitudinal daily-use trial remain unmeasured. [Exact measurements](measurements.json).
A launcher version drift to Claude2.1.352 was detected; that first handoff's timing
was excluded and the proof repeated with the existing 2.1.351 binary matching the
reviewed SHA. The print-only setup profiles remain fixed/read-only by default;
proposal permission still requires policy, browser consent and token scope.

## Product friction and proposed improvements

| Current friction | Operator guidance now | Proposed only; not implemented |
|---|---|---|
| TLS/tool prerequisites and native client config still manual | Reproducible locked install, `doctor`, exact public config generator, pin/version checks | Observe first human cold install before changing setup |
| Per-connection, per-version grants require repeat decisions after edits | Briefing explicitly covers authorized selection; regrant intentionally | Improve selection/grant visibility while preserving exact-version consent |
| At-least-once intake can duplicate when a response is lost | Inspect pending proposals before retry; choose one receipt; repeated acceptance is safe, different receipts stay distinct | Review narrowly scoped submission idempotency separately |
| Newest20 pending only; accepted payloads count toward 1,000 bound | Clear pending list to reach older items; documented authorized API purge; no silent dedup/cleanup | Improve reconciliation/retention UI in a separately authorized slice |
| AS busy/outage looks like 401; local cookies ignore port isolation | Troubleshoot AS before re-login; separate browser profiles for checkouts | Improve diagnostic wording without exposing hidden identity/object state |

These are small-sample product limits, not new feature commitments. No team
sharing, connectors, background jobs, managed execution, vectors or new
infrastructure were added.

## Review/publication gates

Four local dependency-ordered review boundaries are preserved. Lower three refs
are unchanged; readiness fixes follow original Slice4 in the fourth branch.
Publication artifacts contain four diffs/bodies, hashes, an offline bundle and
owner-only commands. **Nothing has been pushed, opened remotely or merged.**
Human review, remote CI/security enforcement and explicit owner publication/merge
authorization remain required. An expired Java exception blocks continued
reference operation; no report or local bundle extends it.
