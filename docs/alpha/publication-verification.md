# Publication and personal-alpha verification — 2026-12-18

The owner authorized publication of the frozen stack. Four open, dependency-ordered
PRs preserve the reviewed boundaries; **no PR was merged and main/settings were not
changed**. Commit `674c2b6` remains an ancestor of the published top branch.

| PR | Base | Actual source checks observed |
|---|---|---|
|[8 — Foundation](https://github.com/avibpy/KeepTabs/pull/8)|`main`|13/13 success; Python/actions CodeQL analyses, zero current results/open alerts|
|[9 — Durable Inbox](https://github.com/avibpy/KeepTabs/pull/9)|`keeptabs/slice-1`|Same|
|[10 — Organization](https://github.com/avibpy/KeepTabs/pull/10)|`keeptabs/slice-2`|Same|
|[11 — BYOA + readiness](https://github.com/avibpy/KeepTabs/pull/11)|`keeptabs/slice-3`|Same|

The [evidence](publication-evidence.json) binds these observations to head and
merged-result SHAs **before this documentation-only follow-up**. Check each PR's
current checks for the final documentation revision; prior/superseded runs are not
success evidence. The main ruleset remains active with no bypass actors, required
CI/Security/CodeQL gates and separate High+/Errors CodeQL enforcement. It targets
main, not every stacked feature base. The ruleset’s lack of bypass actors is
distinct from the previously accepted solo-maintainer secret push-protection
bypass limitation. Retarget/reverify dependent PRs deliberately
as their bases land; publication does not authorize landing.

## Security findings and publication integrity

- The offline bundle and all four manifest/diff/body hashes were revalidated;
  remote main matched `81bd7a9`. Full-history secret scanning and a comparison
  against generated local credential values found no matches. No private context,
  generated account/configuration files, live tokens, TLS keys or backup payloads
  entered the publication. Unit fixtures retain explicitly fake tokens.
- Actual CodeQL initially raised a High alert in the synthetic HTTPS fixture.
  `eb32233` explicitly sets its TLS minimum to 1.2. Python 3.12 already defaulted to
  that floor, but the finding required an explicit declaration. TLS 1.1 was denied;
  TLS 1.2/1.3 succeeded; all 30 focused regressions passed. No alert was dismissed,
  suppressed or excluded. Normal merge commits propagated this one-line fix up the
  published branches; no history was rewritten. Before this documentation update,
  accepted Slice 2/3/4 diffs remained byte-identical to their prepared patches.
- Fresh scanning of the same selected Keycloak 26.8.3 digest still reports one
  High: **CVE-2026-91403**, no fixed package listed, no Critical. The exception stays
  **synthetic/loopback only through 2026-12-31 UTC**, without extension. No package
  or image substitution occurred. [Vendor status](https://access.redhat.com/security/cve/cve-2026-91403).

## Operational verification

| Operation | Observed result |
|---|---|
| Clean local source/config/DBs and empty uv/npm caches | `setup-ci` passed in 151.37s; source from reviewed bundle. Tools/Python/OS trust preinstalled, Docker layers warm, existing development CA reused with new leaf key |
| Fresh hosted Linux setup | Top source PR's actual integration-environment setup step 61s; excludes queue/tool bootstrap and human interaction |
| Full local checks on isolated fresh installation |548 security/549 total passed; lint/types/build/npm/pip/zizmor/secret scans passed |
| Full reference recovery | App+IdP quiesced, dumps/config protected, disposable volume removed, roles/config/bootstrap and both DBs restored on a fresh volume; app/IdP schemas and owners/ACL/RLS; runtime/migrator role attributes and memberships; database ACL/settings match baseline with no PUBLIC access |
| Restore safety | Old browser cookie and access token denied by KeepTabs quarantine; pre-backup access/refresh pair denied after actual IdP backup/restore/reset (refresh → HTTP 400 `invalid_grant`); post-backup deletion replayed before serving; versions preserved; post-backup record loss demonstrated |
| Disclosure after restore | Fresh consent inherited no old grants; explicit current-version grant enabled read; revocation denied it again |
| Upgrade/rollback | Real PG revision 0004→0009; v2/history/classification and deletion survived; repeated upgrade idempotent; MCP denied by default. Matching old source/lock/DB rollback verified on an empty target, then migrated forward |

Two rehearsal issues were corrected openly: PostgreSQL normalizes redundant
parentheses in a pure-AND title constraint during restore (known exact normalization,
all other DDL/privileges compared); and restoring an older dump over newer schema
objects fails. Rollback now requires an empty target, not a blanket `--clean`.
[Recovery instructions](backup-and-upgrades.md) preserve these lessons.

## Personal-alpha checklist

- [x] Four PRs published with independent boundaries; reviewed history retained.
- [x] Actual source CI, security execution and separate CodeQL results verified.
- [x] Isolated clean installation, backup/fresh-volume recovery, grant revocation,
  upgrade idempotence and matching-snapshot rollback rehearsed with synthetic data.
- [x] Non-sensitive-data entry conditions and agent-side/physical-erasure limits
  [defined](personal-data-conditions.md), without granting a new data scope.
- [ ] Resolve/review the remaining Java finding before retiring its exception;
  stop reference operation at expiry if unresolved.
- [ ] Complete a truly cold intended-host/OS trust walkthrough and **human**
  capture/acceptance timings. Owner timing requests are pending; automated timings
  are not human measurements or an end-to-end cold-machine onboarding promise.
- [ ] Obtain explicit authorization before non-sensitive real data; synthetic-only
  restrictions remain. Human review, governance cooling requirements and explicit
  merge approval also remain. No public deployment is authorized.

Focused static operational review and follow-up returned PASS WITH CONDITIONS.
The final [disposition](../security/reviews/publication-ops-disposition.md) narrows
evidence claims and records remaining real-data conditions.
The final rehearsal also reconciled standalone proposal purges and post-backup
acceptances before serving; an operator quarantine audit event was recorded. General real-user quarantine/replay remains an explicit,
separately reviewed and owner-authorized entry condition, not an implemented tool.

The synthetic recovery harness is not a generalized real-user recovery tool.
No automatic backup/retention/deletion-journal service was added. Operators must
protect recovery material and supply current authority/deletion history. Clients
can retain or transmit granted text to providers; revocation cannot recall it.
