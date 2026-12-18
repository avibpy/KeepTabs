# Private data and deletion contract

Status: **Implemented and locally verified for records and private MCP proposals (Slices 2–4).**
See [inbox evidence](slice2-verification.md) and [organization evidence](slice3-verification.md).
See [MCP evidence](slice4-verification.md) and the [alpha report](../alpha/readiness.md).

Normal editing appends an immutable record version and atomically update its
current-version pointer and metadata audit. Immutability is an editing guarantee,
not a prohibition on authorized permanent erasure.

Permanent deletion requires the currently authorized owning principal, tenant and
exact record/version; possession of an ID is insufficient. In one transaction,
remove every content-bearing historical version and current content, retaining
only a content-free tombstone and audit event. Types, status, priority, tags and deadlines live only in the same immutable
version rows and are erased with them. Search is computed from current versions;
no search copy/cache is retained. Derived content does not exist; a future
implementation must extend this erasure/invalidation contract before activation. There is no team sharing or derived-material service in the current slices. Any future dependency feature must invalidate descendants before
its next authorization decision; deletion cannot silently leave derived copies.

Audit records contain actor/tenant/object/version identifiers, operation/outcome,
changed field names, request ID and time. They must never duplicate titles,
bodies, tag values, passwords, tokens or provider responses. Deletion must not
copy erased contents into audit, logs, exception messages or a retention table.

An application-level purge is not immediate physical media erasure: PostgreSQL
MVCC, WAL, snapshots and backups can retain bytes. No managed backups are created by Slices 1–5. Before confidential production use, define bounded backup/WAL
retention and a restore procedure that reapplies deletion tombstones before
access. Do not promise erasure from operator-controlled copies or third parties.
No soft-delete-only implementation can claim this permanent-deletion contract.

Slice 1 stores only enrolled identities, private workspace metadata, ephemeral
login transactions, hashed session handles, server-side CSRF values and metadata
audit. Login state is consumed once or expired after five minutes; expired rows
are removed when starting a new login. Logout revokes the server-side session;
it does not purge identity/audit data or claim to erase provider-side sessions.

Private MCP submissions retain their original untrusted payload separately from
canonical record history, including after acceptance. Browser-authorized proposal
purge removes that payload while retaining content-free identifiers/outcome audit.
Permanently deleting a record atomically purges proposals that target or were
accepted into that record. Unrelated copies are not inferred from text similarity
or citations. Revoking a connection/grant stops future authorized access; it does
not recall text already delivered to an external client or purge its copies.
