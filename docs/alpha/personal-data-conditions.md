# Conditions for a non-sensitive personal-data trial

**Proposed entry conditions, not authorization.** The owner accepted Slice 5 and
froze the restricted BYOA MVP. Publication is authorized; merging, public deployment
and lifting synthetic-data restrictions are not. The current Java exception permits
**synthetic data only**, expires **2026-12-31 UTC**, and cannot authorize real data.
After expiry, stop the reference services unless a separately reviewed resolution
has been approved. Startup checks do not stop an already-running process.

## Minimum conditions before requesting a scope change

- [ ] Replace the vulnerable reference IdP image with an independently reviewed,
  immutable patched selection; scan it and verify the vendor CA-store correction.
  The current exception is not extended or broadened by this document.
- [ ] Obtain explicit owner authorization for a bounded **loopback-only,
  non-sensitive, single-user** trial after reviewing current CI, CodeQL findings,
  these conditions and the remaining limitations. No public deployment or sharing.
- [ ] Provision and verify a dedicated owner identity through the established IdP:
  validated issuer/subject, strong authentication (MFA where available), public
  registration off and unused test identities disabled. Do not turn synthetic
  account/realm fixtures into an unreviewed real-user provisioning process.
- [ ] Use only replaceable, low-impact information that the owner is entitled to
  disclose: generic reminders or public notes. Exclude credentials, private keys,
  financial/health/legal records, third-party confidential information and anything
  whose disclosure or loss would be consequential. This is a manual content policy;
  KeepTabs does not implement an automatic sensitivity classifier.
- [ ] Verify trusted local TLS, loopback bindings for app/IdP/DB, no public tunnels
  or port forwarding, a private OS account, encrypted host/backup storage and
  restricted configuration permissions. The reference setup trusts the operator,
  Docker daemon and host. MCP authorization does not protect against an agent or
  other process that already has filesystem/DB-administrator access on that host.
- [ ] Complete the human capture, proposal review/acceptance and reconnect/revocation
  walkthrough. Record actual human timings/friction separately from automation.
  Confirm the cold-machine prerequisites and OS trust steps on the intended host.
- [ ] Have a reviewed, written **real-user** quarantine/replay procedure, separately
  owner-authorized before requesting real-data scope. It must cover current
  identities, credential rotation/revocation, standalone proposal deletion, prior
  acceptance decisions and rollback. The synthetic SQL/ASGI rehearsal is not that
  procedure; no real-user maintenance feature is implemented.
- [ ] Follow the [recovery procedure](backup-and-upgrades.md), keep a protected
  deletion/disablement/proposal-decision journal outside the live database, and rehearse restoration
  on an empty isolated target. Explicitly accept a recovery point/loss budget.
  Proposed minimum: manual daily and pre-upgrade backups, at most 24h accepted loss,
  no more than 7 days retained snapshots, and journal retention until all older
  snapshots are retired. These are proposed operator commitments, not automated
  retention or erasure controls.
- [ ] Review the external client's/provider's data handling before any MCP grant.
  Browser-only use remains useful. If connecting an agent, grant only appropriate
  exact versions to the intended connection; default consent remains read only.
  Proposal scope requires policy, browser consent and token permission separately.

## Data leaving the device

A loopback KeepTabs server does **not** mean that agent-retrieved text stays local.
Claude Code/Codex can send tool output to their own provider, retain transcripts,
write files or use other configured tools/plugins. KeepTabs does not control those
systems, collect provider credentials, invoke providers or verify deletion there.
Review applicable provider/client retention, training, logging and tool settings.
A public client ID/source label is not executable identity attestation. Record text
and proposals remain untrusted even after browser acceptance.

Revoking a version grant or connection stops subsequent authorized KeepTabs reads
under that consent. If a client may be lost or compromised, finish IdP-side
grant/session revocation **before re-consenting the same client ID**: an outstanding
refresh token can otherwise mint a new access token for the new consent. New
consent is neither credential rotation nor executable attestation. Revocation
cannot recall bytes already delivered. Browser logout and native MCP logout
are separate from connection/IdP-grant revocation. See
[revocation guidance](troubleshooting.md).

## Erasure and operational limits

SQL purge removes current/history payloads and linked proposals atomically while
retaining metadata tombstones. WAL, MVCC, backups, operator copies and external
agent/provider copies can retain bytes. This is not immediate physical erasure.
Restoring an old snapshot can resurrect deleted content or old authority unless
quarantined and reconciled before serving. Missing deletion/current-identity
history means the restored data must remain unavailable or be discarded.

No managed backup, background reconciliation, automatic migration downgrade,
production disaster-recovery service, host sandbox or provider-side deletion
control was added. The proposed trial does not waive any security invariant.
