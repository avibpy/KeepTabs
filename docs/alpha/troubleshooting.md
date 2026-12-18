# Connections, revocation and troubleshooting

## Revoke the right authority

| Action | Effect |
|---|---|
| Browser **Revoke version grant** | Stops that connection reading the record version; cannot recall delivered text |
| Browser **Revoke connection** | Current KeepTabs authorization denies subsequent calls for that consent, even with an active AS token |
| Operator `disable-mcp` | Disables the workspace MCP policy; all connection calls deny |
| Native `claude mcp logout keeptabs` / `codex mcp logout keeptabs` | Removes that native client's local MCP credentials; does not revoke the KeepTabs connection |
| Revoke the client's authorization at the configured IdP | Invalidates the AS credential/refresh grant according to that provider; KeepTabs requires live introspection |
| Browser **Sign out** | Revokes that browser session; deliberately does not revoke separately authorized MCP connections |

For a lost/unwanted client, revoke the KeepTabs connection **and** its IdP grant.
Complete IdP-side revocation before re-consenting the same client ID: an
outstanding refresh token can mint a new access token for that new consent.
Reconsent alone is not credential rotation or executable/session attestation. Default consent stays read only; proposal scope
requires all three independent grants (token, connection, tenant policy).

Revocation waits up to seven seconds for bounded final authorization/DB locks.
An error is not a committed revocation: refresh/check the connection state and retry.
An already-running operation can finish at its serialized authorization point;
bytes already delivered stay outside recall.

## Diagnose without weakening controls

1. Run `scripts/local.sh doctor`. It reports the immutable reference image and
   unchanged Java exception expiry. After expiry, stop the reference environment
   and review a patched selection. Do not edit the date to make startup pass.
2. Confirm `scripts/local.sh run` is running and use the actual app URL from
   `operator.json`. The browser, client resource URL, AS audience and registered
   callbacks must agree. Never switch localhost/127.0.0.1 casually.
3. Trust the generated local CA in the OS/browser/client environment. Do not use
   ignore-certificate flags. `SSL_CERT_FILE` can replace rather than augment the
   public root set; a CA-only file can break the native client's own provider TLS.
4. Generate configuration with `client-config`. Use the reviewed native versions,
   fixed client ID and callback, and no DCR/CIMD or arbitrary metadata fetch.
5. Enable workspace policy and browser consent before native login. Old tokens
   issued before exact consent may deny; complete a new login or native refresh
   unless the client may be compromised (follow the revocation procedure above).
   Codex must initially request `memory:read,offline_access` for bounded refresh.
   It is not a canonical-write scope.
6. Restart the client session after configuration changes. Codex `required=true`
   surfaces startup failures; for an isolated diagnostic session `--no-daemon`
   avoids an existing shared server's stale configuration.

| Symptom | Check / action |
|---|---|
| Browser sign-in unavailable / 429 | Confirm the local IdP is healthy and wait for the real per-peer login budget; do not disable the limiter |
| MCP 401 | Check native login, issuer/audience/lifetime, active user/workspace/policy/connection and reconsent. A slow/busy AS also fails closed with 401; retry after recovery rather than treating re-login as a fix. Browser cookies or MCP session handles cannot replace bearer credentials |
| MCP insufficient scope / proposal denied | Verify explicit proposal scope in all three places; a client setting alone grants nothing |
| Proposal denied after many submissions | Retained payloads, including accepted ones, count toward 1,000 per connection. Review/delete pending duplicates. Accepted receipts are absent from the pending UI; browser-authorized payload deletion by known receipt ID is available through the existing API, and permanently deleting a record cascades to linked proposals. Do not delete records you need merely to clear quota. Cleanup UI is a known limit |
| Tools absent in Codex | Use required=true; inspect the native startup error, refresh scopes and restart the session |
| Empty search/summary | Check exact current version and connection grants. Empty results do not reveal whether hidden records exist |
| NOT_FOUND / stale update | Identifier may be unavailable under current authorization. Review in browser; regrant the current version and propose again. Do not infer foreign-record existence |
| Conflicting acceptance | Current record changed or receipt already accepted; refresh comparison, inspect history, discard/repropose rather than auto-retry |
| Uncertain submission / duplicates | An error or lost response does not prove nothing was stored. Preserve any receipt ID and inspect pending browser proposals before resubmission. Different duplicate receipts are distinct private proposals |
| AS outage / stalled DNS | Each AS exchange fails closed at a five-second caller deadline, including hostname DNS stalls. A call can perform several exchanges; five seconds is not an end-to-end request SLA. Four unfinished exchanges exhaust admission and deny further work. Wait for resolver recovery or restart locally; no late identity is reused |
| Lost local configuration | Preserve the matching credentials/TLS directory with its volumes. Re-running setup cannot recover credentials for an unrelated existing DB volume |

For concurrent checkouts, use separate browser profiles/contexts: cookies are
host-scoped, not port-scoped. A changed or expired workspace/session must sign in
again; do not forge identity headers. `setup-mcp` is an offline reference realm
upgrade that resets IdP sessions, not a daily reconnect command.

An uninterruptible OS resolver can delay process shutdown even though request/DB
waiting is bounded. Each of the four exchange slots owns at most one DNS executor
thread, in addition to its exchange worker (and temporary Runner shutdown thread).
Even after Python 3.12 Runner abandons its default-executor join at 300 seconds,
the separately owned executor retains admission until DNS actually finishes.
A permanent OS hang can therefore deny all new MCP authentication and delay process
exit; recovery may require operator termination/restart. The fix bounds each AS
exchange, not an entire multi-check request or OS syscall cancellation. Keep
logs/bug reports free of tokens, callback codes, secrets and real private content.
