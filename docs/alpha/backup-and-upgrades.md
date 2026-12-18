# Manual reference recovery and upgrades

**Synthetic reference deployment only.** This runbook adds no service, scheduler or
application endpoint. Operations require trusted operator privileges and a verified
restore target. Do not run destructive recovery against the working workspace.
The non-sensitive-data conditions are [separate and not yet authorized](personal-data-conditions.md).

## Back up a consistent recovery set

1. Finish or cancel edits. Stop the application process and the reference IdP,
   leaving PostgreSQL running. Quiesce both app and IdP so the recovery set is not
   a mixture of independently changing databases. Stop competing test processes.
2. On existing protected/encrypted storage outside Git and the live workspace,
   create a private directory (`umask 077`, directory 0700, files 0600). Use the
   container's pinned PostgreSQL 18 tools and a trusted administrative connection:
   `pg_dump --format=custom` for **both** `keeptabs` and `keycloak`. Keep full owner,
   ACL, policy, function, audit and version data; do not use `--no-owner`,
   `--no-acl`, table-only or runtime-role dumps as a complete backup.
3. Preserve the matching private `.context/local` configuration, bootstrap role
   definitions/credentials, realm configuration, TLS recovery material, exact source
   revision, migration head and immutable image IDs. These contain secrets and
   must never enter Git, PR bodies or ordinary logs. Keep native provider/client
   credential stores outside this procedure; KeepTabs does not read them.
4. Record checksums in a separately protected operator manifest and test a restore.
   A checksum detects accidental changes; it does not authenticate a manifest
   modified together with its backup. Restore only a trusted, inspected backup:
   PostgreSQL restore executes stored SQL/function definitions.
5. Resume the reference services with the same configuration. Record the recovery
   point. Anything created after the snapshot can be lost; there is no continuous
   WAL archival or zero-loss guarantee. Preserve subsequent record and standalone-proposal deletion, proposal acceptance,
   account disablement and disclosure decisions in the protected recovery journal.

## Restore before serving anything

1. Verify source/image/schema versions, backup integrity/provenance and **target
   ownership**. Keep the application listener stopped. Use an isolated empty
   database/cluster with matching least-privilege roles and credentials; never
   connect agents during recovery. Recover private configuration before bootstrap.
2. Restore both databases using the pinned tools, retained ownership/ACLs,
   `--exit-on-error` and `--single-transaction`. **An older dump's `--clean` cannot
   remove objects introduced by a newer schema.** For rollback, use an empty target
   and the matching old code/database snapshot; do not restore an old dump over
   the newer schema. Automatic Alembic downgrade is unsupported.
3. Verify runtime/migration roles remain NOSUPERUSER/NOBYPASSRLS, object owners,
   grants, forced RLS, security-definer functions and policies. A raw dump hash can
   change when PostgreSQL reparses redundant constraint parentheses; compare
   definitions/privileges and the exact known normalization, not a blanket ignored
   constraint or a weakened test. Verify both app/IdP schema, role attributes and
   memberships, database ACLs/settings and intended role connections. Per-database
   dumps without `--create` do not include database-level ACLs/settings; restore
   matching reviewed bootstrap and verify **no PUBLIC CONNECT/TEMP**, runtime
   CONNECT only to app/test DBs, and IdP-role CONNECT only to its own DB. Do not
   assume database creation defaults are private. Role password hashes need not
   match (new salts); verify the recovered credentials through trusted connections.
4. In an explicit audited operator transaction, revoke every restored browser
   session and login transaction, revoke all restored MCP connections and disable
   MCP policies. Quarantine restored account state; reapprove only identities whose
   current issuer/subject and enablement have been independently reviewed. Retain
   an operator event linked to the protected backup/recovery manifest. Do not
   assume a backed-up consent or session is current authority.
5. Reset/revoke restored IdP client authorizations using the provider's established
   procedure. Keep the restored IdP stopped until its approved reset operation;
   create **no new MCP consent for the same client ID until old refresh-token
   denial is verified**. For the **generated synthetic reference realm**, the existing
   `scripts/local.sh setup-mcp` performs an offline realm replacement and resets
   sessions. It is not a general real-user IdP recovery method and must not be
   applied blindly to an external/custom realm. No Keycloak admin API is used by
   KeepTabs.
6. Replay post-backup record and standalone-proposal deletion, account disablement
   and proposal-acceptance decisions while the application is still
   quarantined. The synthetic rehearsal used a trusted in-process ASGI maintenance
   test, a fresh real OIDC login, normal CSRF/record authorization and atomic purge;
   no application network listener or MCP permission was enabled for replay.
   Restored pending proposals must remain unaccepted until reconciled. A receipt
   accepted after backup must not silently return as new pending work; the rehearsal
   discarded that resurrected receipt and acknowledged its post-backup canonical
   record as outside the recovery point. It did not reconstruct lost content. This
   is verification evidence, not a generalized real-user replay tool. If the
   necessary journal/current authority is unavailable, **do not serve the old data**.
7. Verify erased payloads remain absent, legitimate records/history survive,
   old browser cookies/tokens deny, and a new consent has no inherited version
   grants. Reopen only after review. Native refresh credentials and previously
   delivered client copies require their own handling; connection revocation is
   not provider-side credential rotation or erasure.

## Upgrade and rollback policy

**Every rollback is a restore and must follow all steps 1–7 above**, including
account/MCP quarantine, IdP grant reset, current-authority review and journal replay.
Revoking browser sessions alone is insufficient for a snapshot from revision 0005
onward. The tested 0004 rollback had no MCP tables; it does not establish arbitrary
future-version rollback safety.

Quiesce, take a compatible recovery set, record the current revision and revoke
browser sessions through the existing operator CLI before upgrading. Run the
reviewed release's locked dependencies and migration role, then `alembic upgrade
head`. Repeat it once to verify no unintended schema change. Check fresh login,
record history/classification, deletion tombstones, runtime privileges and default
MCP denial before reopening. New MCP capability must not expose old records.

The rehearsal migrated a real PostgreSQL test database from Slice 3/revision 0004 to
0009, preserved v2/history/classification and erasure, confirmed empty/disabled MCP
policy and idempotence, then restored the old snapshot into an **empty** database
and verified it with the old reviewed code/lock. Old sessions were revoked after
restore. It finally returned the disposable test DB to 0009. It did not claim that
old application code is safe against a newer schema or that downgrade is automatic.

For real use, the journal must also cover any changes after the pre-upgrade backup.
The synthetic rollback had no intervening real data. Retire snapshots according
to the approved retention policy, including leftover pre-disaster configuration
copies such as the rehearsal’s private `local-before-disaster` and `synthetic-backup/configuration` directories; deleting files/volumes is not proof of physical
media erasure or deletion from an agent/provider.

Primary tool semantics: [PostgreSQL SQL dump](https://www.postgresql.org/docs/18/backup-dump.html)
and [pg_restore](https://www.postgresql.org/docs/18/app-pgrestore.html).
