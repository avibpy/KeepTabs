# Private data and deletion contract

Status: **Implemented and locally verified for Durable Inbox (Slice 2).**
See [evidence and residual limits](slice2-verification.md). Later record capabilities remain specified.

Normal editing appends an immutable record version and atomically update its
current-version pointer and metadata audit. Immutability is an editing guarantee,
not a prohibition on authorized permanent erasure.

Permanent deletion requires the currently authorized owning principal, tenant and
exact record/version; possession of an ID is insufficient. In one transaction,
remove every content-bearing historical version and current content, retaining
only a content-free tombstone and audit event. Tags, search material and derived
content do not exist in this slice; future implementations must extend the same
erasure/invalidation contract before those capabilities are authorized. There is no sharing or derivation in the
current slice. Any future dependency feature must invalidate descendants before
its next authorization decision; deletion cannot silently leave derived copies.

Audit records contain actor/tenant/object/version identifiers, operation/outcome,
changed field names, request ID and time. They must never duplicate titles,
bodies, tag values, passwords, tokens or provider responses. Deletion must not
copy erased contents into audit, logs, exception messages or a retention table.

An application-level purge is not immediate physical media erasure: PostgreSQL
MVCC, WAL, snapshots and backups can retain bytes. No managed backups are created
by Slices 1 or 2. Before confidential production use, define bounded backup/WAL
retention and a restore procedure that reapplies deletion tombstones before
access. Do not promise erasure from operator-controlled copies or third parties.
No soft-delete-only implementation can claim this permanent-deletion contract.

Slice 1 stores only enrolled identities, private workspace metadata, ephemeral
login transactions, hashed session handles, server-side CSRF values and metadata
audit. Login state is consumed once or expired after five minutes; expired rows
are removed when starting a new login. Logout revokes the server-side session;
it does not purge identity/audit data or claim to erase provider-side sessions.
