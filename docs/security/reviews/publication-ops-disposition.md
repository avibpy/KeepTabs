# Operational review disposition — 2026-12-18

The independent static review and narrow follow-up are retained verbatim with their
source/input manifests. Both returned **PASS WITH CONDITIONS**. They did not execute
tests or approve real data. The TLS fixture hardening passed review without a
source finding. No runtime feature, scope expansion or suppression was introduced.

| Finding | Final disposition / evidence scope |
|---|---|
|F1|Full fresh-volume rehearsal now uses an access/refresh pair minted before backup; after actual IdP restore/reset, introspection denies and refresh returns HTTP 400 `invalid_grant` before new consent. Quarantine denial and IdP denial are described separately. No universal causal/provider claim.|
|F2|Complete IdP-side revocation before same-client reconsent is explicit in conditions and troubleshooting.|
|F3|Every rollback follows full restore/quarantine/journal procedure. Tested 0004 rollback had no MCP tables; no arbitrary-version guarantee.|
|F4|Journal and rehearsal cover standalone proposal purge and post-backup acceptance. Resurrected pending receipts were discarded before serving; lost post-backup canonical content is acknowledged, not reconstructed.|
|F5|Real-user written quarantine/replay procedure and separate owner authorization remain required and unfulfilled. The synthetic operator/ASGI rehearsal is not that tool.|
|F6|Comparison scope stated: both schema definitions, runtime/migrator recorded role fields/memberships, DB ACL/settings equality to the trusted baseline, no PUBLIC CONNECT/TEMP and working runtime credentials. No password-hash comparison or independent exhaustive grantee-matrix proof.|
|F7|Publication authorization limited to PRs 8–11/current instructions; not standing future push authorization.|
|F8|Private fixture databases, backups/configuration/pre-disaster copies removed after testing. Ruleset bypass actors and secret push-protection bypass limitation distinguished. Final current-head CI remains required.|

The follow-up's residual R1 manifest-link assertion was removed from the public
verification claim. A quarantine event remains recorded; its metadata was observed
in a separate operator SELECT after the harness. R2's four post-processed summary
flags were removed from the harness-produced check list. The exact executed harness
hash, actual flags and separate metadata/cleanup provenance remain in the evidence;
raw dumps, credentials and private context are excluded.

R3's no-bypass-use assertion was dropped rather than inferred from a successful
push. R4 role/database comparison scope was narrowed as above. R5 cleanup is a
separate actual parent observation, recorded privately and represented only by
metadata/hash. R6's denial-after-reset wording is retained without strengthening it
to a generalized causal guarantee. Minor refresh/error wording was clarified.

Real data remains unauthorized and blocked by the Java exception, missing human
walkthrough measurements and unfulfilled real-user recovery/host conditions.
Publication or these documentation corrections waive none of those conditions.
