# Slice 4 — Bring Your Own Agent

Implemented for **isolated local development with synthetic data only**. KeepTabs
is a resource server, never a provider client or agent launcher. Slices 1–3 retain
separate local review refs; nothing has been pushed or merged.

## Use locally

`scripts/local.sh setup` now generates the reference registrations. For an existing
Slice 3 environment, run `scripts/local.sh setup-mcp` once, then restart
`scripts/local.sh run`. The offline synthetic realm import resets reference IdP
sessions; it does not call Keycloak administrative APIs or erase workspace records.
Trust the generated local CA; never disable TLS verification.

MCP policy is off for every workspace until an operator enables it:

```sh
PYTHONPATH=src uv run python -m keeptabs.manage enable-mcp \
  --issuer https://127.0.0.1:55121/realms/keeptabs \
  --subject 11111111-1111-4111-8111-111111111111 --allow-proposals
```

This is the generated synthetic Alice account. Omit `--allow-proposals` for a
read-only policy. In the browser, open **Connect your agent**, inspect the fixed
client/callback warning, and allow a connection. Consent defaults to read only;
proposals need the additional checkbox. Existing records remain unavailable until
an exact current version is granted to that connection.

Reference ports below are for this workspace; use the actual values in
`.context/local/settings.json` when another workspace uses different ports.
No provider key belongs in these configurations.

Claude Code **2.1.351**, public registration `keeptabs-claude-2-1-351`:

```sh
claude mcp add-json --scope local keeptabs \
  '{"type":"http","url":"https://localhost:55120/mcp","oauth":{"clientId":"keeptabs-claude-2-1-351","callbackPort":55123,"scopes":"memory:read"}}'
claude mcp login keeptabs --no-browser
```

For private proposals, explicitly add `propose:memory` to its requested scopes
and allow proposals in browser consent and tenant policy. Claude automatically
requests `offline_access` when advertised by the AS.

Codex **0.164.0**, public registration `keeptabs-codex-0-164-0`:

```toml
[mcp_servers.keeptabs]
url = "https://localhost:55120/mcp"
required = true
scopes = ["memory:read", "offline_access"]

[mcp_servers.keeptabs.oauth]
client_id = "keeptabs-codex-0-164-0"
callback_url = "http://127.0.0.1:55124/callback"
callback_port = 55124
```

```sh
codex mcp login keeptabs --no-browser --scopes memory:read,offline_access
```

Keep the exact registered callback host/path/port. The optional refresh scope adds
no KeepTabs authority. Request it initially for this Codex version: otherwise its
refresh path can request an unavailable scope. `required=true` exposes startup
authentication failures instead of silently omitting the tools. Restart an existing
Codex session after changing its MCP configuration; `--no-daemon` can isolate a
CLI compatibility check from an existing shared server. Native clients own their
OAuth credential storage; KeepTabs never reads those files or provider credentials.

## Contract and boundaries

- `list_records`, `get_record`, `search_records`, `get_summary`: current, granted
  versions only. Filters, pagination and counts run after tenant/owner/channel RLS.
- `propose_record`, `propose_update`: separate private immutable submissions,
  never canonical mutations. Updates require an exact granted target version and
  full replacement title/description. The browser compares current text and
  rejects stale acceptance. Acceptance uses the record service, optimistic
  concurrency and atomic audit; it grants no agent access automatically.
- Each edit invalidates the old version's disclosure. Regrant explicitly. Canonical
  deletion removes SQL content versions and linked proposal payloads; audit keeps
  identifiers/metadata. Backups, WAL, physical pages, arbitrary copies and bytes
  previously delivered to an agent remain outside this deletion guarantee.
- Public registration identifies configuration, not software. Source metadata binds
  actor/connection/configured client and untrusted status, without executable
  identity attestation. Browser automation is not proof of human review.
- Every decision uses live authenticated introspection plus current DB authority;
  no token cache or fallback. Both resource URL and resource-client audiences are
  required, lifetime is at most 600 seconds, and AS outage denies access. Browser
  cookies, MCP handles and query parameters cannot replace bearer credentials.
- Fixed registrations only; DCR is denied and no caller metadata URL is fetched.
  No sampling, prompts/resources, tasks, execution, connectors, sharing or agents.
- Bounds: 64 KiB MCP requests; 32 KiB/5-second introspection; 10 records/page;
  3,500 JSON data bytes duplicated for actual-client compatibility; version-bound
  excerpts; opaque query/connection-bound cursors expire after five minutes;
  60 calls/minute/connection, 120 requests/minute/peer; 100 active record grants
  and 1,000 retained proposals/connection. Client retries may duplicate a proposal
  if its committed receipt was lost: inspect browser proposals before resubmitting.

Browser logout revokes its browser session only. Revoke a connection in the
browser to stop KeepTabs access; use AS revocation to invalidate refresh credentials.
Native MCP logout clears local client credentials, not the KeepTabs connection.
Reconsent creates a new connection with no grants; an existing same-user/client
refresh credential can obtain a token for that new consent. It is not an OAuth
session or executable binding. Revoke the AS grant if that credential is unwanted.
Final authorization holds DB authority locks; revocation uses a bounded seven-second
lock wait exceeding the five-second final AS check. A failed revocation is an
error requiring retry. Delivered bytes and an AS/DB race cannot be recalled.

## Verification and remaining restrictions

Actual native clients on macOS arm64 used S256/state, exact fixed callbacks and the
resource parameter. Claude used MCP **2026-07-28** and submitted one private proposal;
browser acceptance plus a version grant allowed a separate Codex session using
MCP **2025-06-18** to search and retrieve the synthetic value `lantern-6741`.
Before that grant, Codex search returned no records. Native Codex was denied after
connection revocation and when authenticated as synthetic Bob, whose policy was off.
No provider credential was copied and no client is shipped or invoked by KeepTabs.

Real Keycloak tests cover both public clients' code/PKCE exchange, both audiences,
read-only scope, refresh rotation and AS revocation. Protocol tests additionally
cover 2025-11-25, invalid/expired/revoked/wrong-audience tokens, scope/identity
manipulation, CSRF and cookie separation, bounds, search/count isolation, stale
updates, inert content, final disclosure revocation and audit rollback. Real
PostgreSQL tests exercise runtime privileges, RLS, pool reset and concurrent
consent/regrant/revocation. Browser tests exercise proposal acceptance, exact and
stale grants, logout privacy and existing inbox behavior.

Exact checks, source bindings, native hashes and independent-review dispositions
are in [verification evidence](security/slice4-verification.md); dependencies are
[reviewed separately](security/slice4-dependencies.md). These checks do not verify
remote GitHub settings or replace independent human review. Other client versions
and external AS deployments need their own compatibility/profile validation.

The existing **Java CVE-2026-91403 exception expires 2026-12-31** and remains
restricted to loopback, synthetic data and no confidential/public deployment.
Permanent deletion limits remain unchanged. No public deployment, merge, provider
credentials, managed agents, ingestion, notifications or standalone task features.

Hostname-based external AS deployments have an additional unresolved availability
check: Python event-loop shutdown can await OS DNS work beyond the async request
deadline. The verified reference uses an IP-literal introspection endpoint and
avoids that path. Validate resolver cleanup bounds before enabling a hostname AS;
no external AS deployment or confidential-data readiness is claimed here.

A grant racing a concurrent edit can return generic not-found instead of stale
conflict; it creates no grant. Refresh the browser panel before retrying.

## Slice 5 readiness follow-up

The historical DNS residual above is closed at the caller/transaction boundary
by a separate wall-clock deadline and four-slot authentication I/O budget; late
resolver results cannot commit or disclose data. OS cleanup can still delay process
shutdown. See the [Personal Alpha report](alpha/readiness.md) for fault-injection evidence and retained
operating limits. `scripts/local.sh client-config claude|codex [--proposals]` now
prints exact public setup using this checkout’s registered ports; it executes no
agent and grants no permissions. The Java exception is unchanged and local
startup checks its December 31 expiry.
