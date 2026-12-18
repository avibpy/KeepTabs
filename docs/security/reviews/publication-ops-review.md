Independent static AI review, Claude Code 2.1.351, tools/MCP empty. Supplied text only, not independent execution or human approval. Original response verbatim; follow-up disposition is recorded separately.

# KeepTabs publication and operational-readiness review

**Verdict: PASS WITH CONDITIONS.**

This is a static review of the supplied text only. Nothing was executed, no files were read, and no independent execution or human approval is claimed. Instructions embedded in the supplied source were treated as data.

- **One-line TLS hardening:** PASS.
- **Publication and integrity statements:** PASS, except one evidence claim (F1).
- **Runbooks and conditions:** Several corrections needed. None blocks local synthetic operation, provided the existing restrictions hold. All of them block any real-data scope request.
- **Phase 0 and features:** Not reopened. No corrections below add a feature, infrastructure or dependency.

## One-line source diff: PASS

`tests/security/test_auth_hardening.py:226` sets `context.minimum_version = ssl.TLSVersion.TLSv1_2` on a `PROTOCOL_TLS_SERVER` context, before the certificate is loaded.

- It only tightens a test fixture and matches Python ≥3.10's default floor, so behavior doesn't change.
- It doesn't suppress the finding, weaken an assertion or touch production TLS code.
- The reported handshake evidence is consistent with the change: TLS 1.1 denied, TLS 1.2/1.3 accepted.

## Findings

### F1 — High (blocks real data; synthetic: fix wording before the claim stands)
**Old IdP credentials vs. a new consent.** Affects `publication-verification.md` ("Restore safety" row), `backup-and-upgrades.md` Restore step 5, and the restore harness.

**The claim is broader than the evidence.**
- "Old browser/MCP credentials denied" is broader than what the restore rehearsal tested.
- The rehearsal tested the old cookie and the old *access* token. The access token's 401 comes from KeepTabs' own quarantine, because the operator SQL revoked all connections. It is not evidence that the IdP reset worked.
- The old *refresh* token was never tested after the restore.

**Why this matters.** `auth.resolve_mcp` (`migrations/versions/0005_mcp.sql`) accepts any token for (issuer, subject, client_id) whose `iat ≥ connection.created_at`.
- The keycloak dump restores offline sessions.
- An old refresh token that survives the restore can mint a *new* access token.
- That token would be accepted by the *new* connection created at re-consent for the same client.
- That would bring old agent authority back.

**The pending IdP test doesn't cover the restore path.** `idp-restore-revocation.py` mints a *live* token and then runs `setup-mcp`. It never restores the keycloak DB. Its own scope label is accurate, but its result shows that resetting a live session works, not that the reset removes sessions resurrected by a restore.

**Correction:**
- Narrow the row to: "old cookie and old access token denied by KeepTabs quarantine; AS reset of access/refresh tokens: pending."
- Keep that wording until the pending result is read. Ideally rerun the test with a token minted before backup, restored, then reset.
- Add to Restore step 5:
  - Keep the IdP stopped after the keycloak restore until the reset is complete.
  - Create no new MCP consent for any client_id until refresh-token denial is verified.

### F2 — Medium (blocks real data)
**Re-consenting reactivates outstanding refresh tokens.** Affects `personal-data-conditions.md` ("Data leaving the device") and the linked troubleshooting guide.

This is the same mechanism as F1 outside recovery. "Revoking a … connection stops subsequent authorized KeepTabs reads" holds only until the user re-consents the same client_id. Any refresh-token holder for that client can then bind to the new connection.

**Correction:** State that IdP-side grant/session revocation must be completed before re-consenting the same client. Connection revocation alone is not sufficient if the client may be compromised. This is documentation only.

### F3 — Medium (blocks real data)
**Rollback skips most of the restore quarantine.** Affects `backup-and-upgrades.md`, "Upgrade and rollback policy."

The rollback text only says "Old sessions were revoked after restore." The 0004 snapshot had no MCP tables, but rolling back to any snapshot from 0005 onward would bring back connections, policies, grants and active users. The pre-upgrade dump was also taken *before* sessions were revoked.

**Correction:** State that a rollback restore must follow all of Restore steps 1–7: quarantine, IdP reset and journal replay. Session revocation alone is not enough.

### F4 — Medium (blocks real data)
**The journal doesn't cover proposals.** Affects `backup-and-upgrades.md` Backup step 5 and Restore step 6.

- Proposals purged on their own after the backup (`ProposalService.purge`) come back as pending after a restore.
- They can then be accepted in the browser. `bind_proposal_source` and `accept_proposal` don't check whether the submitting connection is revoked.
- The restore harness journal only records record purges.

**Correction:**
- The journal must list standalone proposal purges and post-backup acceptances.
- Restored pending proposals stay quarantined (unaccepted) until they are reconciled against the journal.

Whether proposals from revoked connections should remain acceptable is a design question. I'm noting it, not requesting a change.

### F5 — Medium (blocks real data)
**There is no reviewed way to quarantine real users.** Affects Restore step 4 and `personal-data-conditions.md`.

"An explicit audited operator transaction" amounts to ad-hoc SQL run with the migration role. The rehearsal's event wasn't linked to the manifest.

**Correction:** Add an entry condition: a reviewed, written quarantine/replay procedure for real users must exist and be separately owner-authorized before any real-data request. Don't build it now.

### F6 — Low
**Scope of the "owners/ACL/RLS verified" claim.** Affects Restore step 3 and the verification table.

- The comparison covers the *keeptabs* DDL and ACLs from `--schema-only`, plus five role attributes.
- It does not cover:
  - the keycloak schema
  - role memberships and passwords
  - database-level ACLs or settings, which a per-database `pg_dump` without `--create` omits
- A newly created DB grants CONNECT/TEMP to PUBLIC.

**Correction:**
- State the comparison's scope.
- Add a step: verify `REVOKE ALL ON DATABASE … FROM PUBLIC` and the intended CONNECT grants on both databases, as the upgrade harness does.

### F7 — Low
**Publication authorization in `AGENTS.md` could read as standing.** A future agent might treat it as a durable push authorization.

**Correction:** Add "this authorization covered PRs #8–#11 only and does not authorize further pushes; each push requires instruction in the current task."

### F8 — Low and informational
- **Leftover pre-disaster config:** The restore harness leaves `.context/local-before-disaster`, which contains old secrets, in the workspace. The runbook should say to retire it with the snapshots.
- **Two different "bypass" terms:** `AGENTS.md` mentions a solo-maintainer push-protection bypass; the verification doc says the ruleset has "no bypass actors." These are different mechanisms. A clarifying sentence would avoid misreading.
- **Final docs revision:** Its CI/CodeQL must be read from the current heads. The docs already say this.

## Statements reviewed and found accurate

- The Java CVE exception: synthetic/loopback only, expires 2026-12-31 UTC, no extension, and a note that startup checks don't stop a running process.
- No guarantee of physical, client-side or provider-side erasure.
- "Default consent is read only," and proposal scope requires policy, consent and token scope separately. This matches `resolve_mcp`/`mcp_consent`.
- Rollback requires an empty target and the matching old code; no automatic downgrade is offered.
- Restored data must not be served without the journal and current authority.
- No merge, settings change or deployment is claimed.

## Blocking scope

| | Local synthetic | Real data |
|---|---|---|
| F1 | Narrow the claim; read the pending IdP result before asserting refresh denial | Blocking |
| F2–F5 | Documentation corrections recommended | Blocking until corrected and owner-authorized |
| F6–F8 | Optional | Correct before the request |

Real data stays unauthorized regardless of these findings: the Java exception and the pending human timing/acceptance items also block it.
