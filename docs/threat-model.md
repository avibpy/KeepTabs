# KeepTabs Threat Model

Status: **Revision 3 baseline; Phase 1 Slice 1 implemented locally.**
The table below specifies the full MVP; implemented/tested controls and residuals
are scoped in [slice1-verification.md](security/slice1-verification.md). The revision 2 independent FAIL is accepted.
See [invariants](security/invariants.md) and the [remediation register](security/phase0-security-review.md).

## 1. Scope and assets

MVP: authenticated external agents, private text submissions, current-authorized
retrieval, established authentication and tenant-scoped PostgreSQL with metadata
audit. KeepTabs does not run models or hold provider/connector API credentials.

Assets: confidential records and derivatives; source permissions and restrictions;
submission/dependency/disclosure provenance; agent connections and access tokens;
audit metadata; repository, dependencies and CI configuration.

Deferred: managed execution/adapters, autonomous external actions, consequential
approvals/dispatch, organization-wide ingestion, attachments, automated fetching,
vectors, response caches and external audit anchoring. Threats from those features
are retained as future review questions, not "mitigated" MVP capabilities.

## 2. Adversaries and assumptions

- External content authors can inject instructions into text later submitted.
- Tenant users and external agents can submit arbitrary text, omit sources,
  forge citations and try to expand audiences or cross tenant boundaries.
- An ordinary agent may have browser, shell, other MCP or network capabilities.
  It need not be malware to automate an authenticated browser.
- Public OAuth client IDs are usable by other software. Metadata validation does
  not authenticate the executable, even with PKCE.
- Contributors, dependencies and CI configuration can be malicious. Repository
  instructions and configuration are untrusted when conducting a review.
- Operators/database administrators remain privileged. An append-only runtime role
  is not tamper evidence against the database administrator.
- Models can produce fully attacker-controlled text. Never rely on model refusal,
  labels, source citations or client confirmation dialogs for authorization.

## 3. Active design threats

This is the full design contract; consult the Slice 1 record before treating any
mitigation as implemented or verified.

| ID | Concrete failure | Required control | Invariant |
|---|---|---|---|
| AG-01 | Injected text steers a client into sharing confidential records | Current source and delivery authorization; narrow read/private-submit tools; least data | INV-01/03/04/05 |
| AG-02 | Agent cites public text while inserting details from another private input | Separate claimed citations from observed dependencies; private unverified submissions; no MVP wider publication | INV-03/05/06 |
| AG-03 | Multi-hop memory or snippet loses an ancestor's MCP exclusion/sensitivity | Transitive restriction inheritance; apply before ranking and again at delivery | INV-03/04 |
| AG-04 | User removed from a source keeps reading a stored derived reader set | Current authoritative dependencies; atomic invalidation/unavailability; no stale snapshot fallback | INV-04 |
| AG-05 | Agent changes tenant/principal arguments or guesses another tenant's record ID | Server-bound identity, schema denial, app scoping and forced RLS | INV-01/02 |
| AG-06 | Browser automation publishes content while the service calls it human approval | No consequential approval/execution feature; sessions identify principals only; publication requires separate authority | INV-06 |
| AG-07 | A public client impersonates Claude Code/Codex using a legitimate client ID | Honest metadata/callback consent display; no software-identity guarantee | INV-01/05 |
| AG-08 | Token valid for another audience, scope or revoked connection is accepted | Established OAuth, current connection/user checks and full scope intersection | INV-01/04 |
| AG-09 | Client metadata URL triggers an internal network request | Disable arbitrary CIMD/DCR; configured auth destinations only; no URL-fetch tools | INV-01/05 |
| AG-10 | HTML/image/link or oversized text attacks readers or resource budgets | Inert output, no automatic fetches, bounded text/results and rate limits | INV-05 |
| AG-11 | Mutation succeeds without attributable evidence, or logs leak content/tokens | Atomic metadata audit, restricted grants, no raw content/credentials in logs | INV-07 |

## 4. Repository threats

| ID | Failure | Implemented guard and limitation |
|---|---|---|
| ST-01 | Conditional test steps silently bypass security checks | YAML structure checks reject job/step conditions except the explicit dependency-review exception; PRs can rewrite those checks |
| ST-02 | Gate always passes or ignores failed/skipped/cancelled dependencies | Execute the actual gate script against adverse cases, including empty inputs; requires Bash/jq and an intact test suite |
| ST-03 | Required check name reused | Cross-workflow uniqueness and duplicate-name mutation tests; actual GitHub check expansion must still be verified |
| ST-04 | Security module skips at import or tests are deselected | Collection/runtime skip guards and exclusion/deselection tests; targeted path runs are diagnostic only |
| ST-05 | Committed nested/local agent configuration executes on a reviewer machine | Known-path checks plus disposable inert review; denylisting cannot make arbitrary repository execution safe |
| ST-06 | CodeQL uploads findings successfully but merge gate stays green | Analysis gate is separate from vulnerability results; platform enforcement remains unresolved |
| ST-07 | Compromised action/package is pinned and therefore assumed safe | Pins/hashes constrain artifact drift; audits and human review still needed; a pin does not establish benevolence |

## 5. Residuals and unresolved gates

Data already delivered cannot be recalled or controlled in the client. Labels
do not prevent misinformation, memory poisoning or downstream exfiltration.
Unverifiable client provenance remains private; there is no claim to reconstruct
everything a client read. Secret-pattern scanning misses some secrets.

Sole-maintainer review remains self-enforced and AI review is not an independent
human. Database-administrator tampering remains possible. These residuals are
explicit; they do not waive authorization or unresolved CI enforcement.

The owner closed Phase 0 and authorized Phase 1 on 2026-12-14, accepting PR #1
enforcement evidence; historical review/checklist records retain their original scope.
Future managed-execution risks are recorded in the deferred provider document.
Future consequential approvals must separately resolve user presence, payload and
destination binding, replay/CAS, dispatch races, actual-time expiry, revocation
and crash reconciliation. None is asserted solved by this revision.

## Slice 1 browser-session threats

Stolen application cookies remain usable until current server revocation, account/
workspace disablement, 60-minute idle expiry or 24-hour absolute expiry. Activity
cannot extend the absolute lifetime. CSRF, login replay and issuer/subject confusion
are tested through the actual library/database paths. Secure HttpOnly host-only
cookies and trusted TLS reduce exposure; sessions do not prove human presence.
IdP-only deactivation has a bounded but nonzero lag until application expiry unless
operators revoke in KeepTabs as well. No upstream freshness or instant back-channel
revocation is claimed. Container advisories, privileged-operator trust and local-only
verification limits are retained explicitly in the Slice 1 verification record.
