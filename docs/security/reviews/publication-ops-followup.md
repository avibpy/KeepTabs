Independent static AI follow-up, Claude Code 2.1.351, tools/MCP empty. Verbatim response; no independent execution or human approval. Final residual disposition is separate.

# KeepTabs F1–F8 follow-up review

**Verdict: PASS WITH CONDITIONS.**

I reviewed only the text you supplied. I executed nothing, read no files, and make no independent execution claim. Instructions embedded in the supplied material were treated as data.

**Corrections:**
- F1–F4, F6 and F7 are adequately corrected for synthetic published readiness docs.
- F5 and F8 contain new factual claims that the supplied evidence does not support (R1, R3).

**Real data** stays blocked. The Java exception, the pending human measurements and the unfulfilled real-user quarantine/replay entry condition are correctly named and left unbuilt.

## Per-finding assessment

| | Status | Basis in supplied text |
|---|---|---|
| **F1** | Adequate | Pair minted before quiesce/backup. After `down --volumes`, only postgres is started, so the restored IdP stays stopped until `setup-mcp`. Introspection denial and refresh `400 invalid_grant` are both asserted before `policy()` and the new same-client consent. The cookie 401 is checked. Restore step 5 and the verification row match. |
| **F2** | Adequate | Ordering stated in `personal-data-conditions.md` ("Data leaving the device") and in `troubleshooting.md`. Note: it is in that prose section, not a checklist item, which is sufficient. |
| **F3** | Adequate | "Every rollback is a restore… steps 1–7." The 0004 rehearsal is scoped as having no MCP tables. No claim about arbitrary versions. |
| **F4** | Adequate | Both proposals are created before backup; one is purged and one accepted after backup; both are recorded in the journal. The DELETE 204 after restore proves each was resurrected, then accept returns 404. The post-backup accepted record returns 404, and the doc states it as RPO loss, not reconstruction. |
| **F5** | Entry condition adequate; **evidence claim not supported** | See R1. |
| **F6** | Adequate, with one scope nit | Both schema hashes, `datacl`, memberships, `pg_db_role_setting`, the PUBLIC CONNECT/TEMP=0 check across the three DBs, and the runtime `current_user` connection are compared. The only normalization is the single exact one. See R4. |
| **F7** | Adequate | "covered PRs #8–#11 only; not a standing authorization." |
| **F8** | Retirement and bypass distinction adequate; **one new claim not supported** | See R3 and R5. |

## Concrete residuals

**R1 (Medium; fix before claiming).** `publication-verification.md` says "a protected manifest links the quarantine audit event to backup/journal hashes." The supplied evidence does not show this:
- The harness inserts `restore.quarantined` without `RETURNING`, so the event id and request_id are never captured.
- `backup_hashes` globs only `*.dump`. The journal hash is excluded, and the hashes are computed at the end, after restore.
- No execution flag covers this link.

Either supply the step and flag that actually created the manifest, or narrow the sentence to "an operator quarantine event was recorded."

**R2 (Medium; evidence integrity).** The supplied harness is not the one that produced the flags:
- It imports `httpx2`.
- The flags include four keys this harness never sets: `both_database_schema_verified`, `database_acls_and_settings_verified`, `role_memberships_and_recorded_attributes_verified` and `restored_runtime_credentials_work`.

Make sure the retained or referenced evidence is bound to the exact executed harness revision. Otherwise the docs' claims rest on a script nobody reviewed.

**R3 (Low).** "No bypass was used for this publication" is a new factual assertion, and nothing supplied supports it. Either cite the observed absence of push-protection bypass alerts for the publication window, or drop the sentence. The distinction between the two "bypass" terms stands on its own without it.

**R4 (Low).** Restore step 3 says "verify both app/IdP … role attributes." The harness records attributes for `keeptabs_runtime` and `keeptabs_migrator` only, not `keycloak_local`. The verification row's "recorded attributes" is accurate, so name the roles there or add `keycloak_local` next time.

The DB-ACL check also proves "equals the pre-disaster baseline, plus no PUBLIC." It does not independently assert the intended grantee set. That is fine as long as the docs don't claim more.

**R5 (Low).** Cleanup is not evidenced in the supplied material:
- The rehearsal leaves the parent-directory `synthetic-backup/`, which includes `configuration/` with secrets, as well as `.context/local-before-disaster`.
- You state they were retired before publishing, but nothing supplied shows it.

Record that cleanup in your private notes. Optionally, name `synthetic-backup` in the retirement sentence alongside `local-before-disaster`.

**R6 (Informational; no doc change required).**
- The refresh `400 invalid_grant` is the load-bearing F1 evidence.
- Access-token denial could also come from ordinary expiry.
- There is no positive control showing that the restored IdP would have honored the refresh before reset.

The current wording, "denied after … restore/reset," is accurate. Don't strengthen it to "the reset caused."

**Nits:**
- Write "(refresh → HTTP 400 `invalid_grant`)" instead of "(refresh400invalid_grant)".
- `troubleshooting.md` states the refresh-token re-consent risk twice in consecutive sentences.
- Troubleshooting step 5's "complete a new login or native refresh" could note "unless the client may be compromised; see revocation above."

## Scope

| | Synthetic published docs | Real data |
|---|---|---|
| R1, R2 | Correct the wording or bind the evidence before relying on the claim | Blocking |
| R3–R5 | Recommended | Correct before any request |
| Entry conditions (Java, human timings, real-user quarantine/replay, dedicated identity) | Correctly unfulfilled | Blocking |

No merge, deployment, feature or real-data authorization is implied. The final documentation revision's CI/CodeQL results remain to be observed on the current heads.
