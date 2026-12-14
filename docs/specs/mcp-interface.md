# External Agent (MCP) Interface

Status: **Proposed — revision 3. No endpoint or supported-client integration exists.**
Normative requirements below must be implemented and tested before shipping.
See [invariants](../security/invariants.md) and [architecture](../architecture.md).

## 1. Purpose and limits

External Claude Code and Codex instances are candidate untrusted clients of a
persistent coordination/memory service. Users run and pay for their agents.
KeepTabs neither invokes models nor obtains provider API keys, subscription
credentials or control of a user's agent.

The MVP offers narrow reads and private untrusted submissions. No tools for
execution, publication, audience expansion, approval, administration, raw SQL,
filesystem access, URL fetching, connector management or bulk export.
No sampling, roots, elicitation, server-driven agent work or local/stdio server.

## 2. Transport and authentication

- Remote Streamable HTTP over HTTPS; target MCP 2026-07-28. Earlier protocol
  versions are candidates only after explicit negotiation/compatibility tests.
- Validate browser Origin when present. A protocol session/state handle is never
  an authentication credential; authorize every request.
- Use established OIDC/OAuth infrastructure and maintained libraries. Select the
  deployment/issuer and library in an ADR before implementation; no bespoke AS.
- Require authorization-code flow with S256 PKCE, OAuth state protection, protected
  resource metadata and resource-bound audience validation. Validate the OIDC
  issuer/subject mapping; tenant and user come from server-side enrollment.
- Initially permit only administratively pre-registered public client IDs and
  redirect URIs for explicitly tested client versions. Disable DCR and arbitrary
  CIMD URL registration. Do not fetch a caller-supplied metadata URL.
- Discovery, issuer keys and other necessary auth endpoints must be deployment-
  configured, restricted destinations, not values selected by request content.
  Authentication infrastructure owns their fetching and token lifecycle.
- Native loopback redirects follow RFC 8252: fixed registered host/path and the
  permitted dynamically chosen port. Do not use permissive URL-prefix matching.
- Public client registration validates configuration, not the executable using it.
  Display the configured identity and full callback host; warn that local software
  can impersonate a public client. No software attestation is claimed or built.
- Access tokens expire within 10 minutes. The established AS must support
  appropriate refresh rotation/reuse handling and revocation for this deployment.
  KeepTabs separately checks active connection and current user/tenant status on
  every call. A self-contained JWT's expiry is not sufficient revocation.
- Tokens never enter URLs, logs or downstream services. The AS owns token storage;
  KeepTabs stores connection metadata and only token hashes if an opaque token
  lookup is needed. No provider credential storage and no MVP PAT alternative.

The fixed-registration profile is a deployment restriction, not a claim that
every MCP client will work automatically. Broader registration requires a new
review, including metadata-fetch SSRF and redirect/public-client impersonation.

## 3. Connections and effective permission

A connection binds one tenant, one user, one configured public client ID, approved
scopes and active/revoked status. Consent is per user/client/tenant and shows that
MCP sends data into a client environment KeepTabs cannot control. A client name,
metadata URL or redirect host is not evidence of software identity.

For every operation intersect:

```
current user permissions
∩ presented token scopes
∩ connection scopes
∩ current tenant policy
∩ current transitive source restrictions
∩ permitted delivery channel
```

No argument may override tenant, user, principal or act-as identity. Reject unknown
schema fields. Reconsent cannot silently expand the authority of an existing
narrower token. Revoked connections fail on the next authorization decision.

Tenant MCP policy defaults disabled and limits scopes, configured client IDs,
source categories/sensitivity, delivery channels, token lifetime, request rates
and result sizes. Restrictions apply to derivatives as well as original records.

## 4. Proposed tool surface

| Scope | Initial consent default | Illustrative tools | Effect |
|---|---|---|---|
| `memory:read` | Read only, if tenant enables MCP | `search_memory`, `get_memory` | Authorized records/snippets |
| `sources:read` | Optional read | `get_source_record` | Authorized KeepTabs source record; no connector fetch |
| `propose:memory` | Off | `propose_memory` | Store author-private, untrusted text |

These are schema-design candidates, not implemented tools. A private submission
cannot set readers, trust, sensitivity overrides or an authoritative source ACL.
Client citations are stored separately from server-observed dependencies.
No `propose_action`, commitment automation, publish or approval tool is offered.

Externally claimed provenance is unverifiable. A read log verifies that a record
was returned, not that a citation supports a claim or that all inputs are cited.
Private submissions cannot be widened in the initial MVP. Any later disclosure
feature must satisfy INV-06, independently of citation text or browser automation.

## 5. Processing and output

1. Enforce TLS, body size and applicable Origin policy.
2. Validate issuer/audience/expiry/scopes and active connection/user/tenant.
3. Apply rate limits; validate the narrow schema and bind identities server-side.
4. Authorize against current source/dependency restrictions before search/ranking.
5. Read records or atomically record a private proposal and audit metadata.
6. Before delivery, recheck current authorization after expensive work. Unknown,
   unavailable or stale authority denies disclosure, including snippets/record IDs.
7. Return bounded structured JSON with provenance, trust and `untrusted_content`
   fields; defang remote images and unsafe links. Labels do not prevent injection.
8. Record actor/connection, decision, record versions and response metadata without
   raw content or credentials. Generic failures use correlation IDs.

Do not cache responses. Pagination cursors confer no authority: bind them to the
connection/query and reauthorize each page. Default result cap is approximately
8k tokens per call, with bounded result count and request/response byte limits.
No external link or submitted citation is automatically fetched.

## 6. Compatibility acceptance — not yet run

Official docs describe remote HTTP OAuth and configured client IDs for
[Claude Code](https://code.claude.com/docs/en/mcp) and
[Codex](https://learn.chatgpt.com/docs/extend/mcp?surface=cli).
This is feasibility evidence only. Neither is claimed supported by KeepTabs.

Before advertising a client/version, record its exact version/platform, configured
registration and callback behavior, protocol negotiation, requested/granted scopes,
successful login/read/private submission, narrow-scope denial, refresh, logout,
revocation on next call, expired-token denial and error/reconnection behavior.
Use synthetic data and dedicated test accounts. Do not record live tokens.

Verify the fixed-registration flow with each actual client; if it fails, that
client remains unsupported. Do not enable DCR/CIMD or weaken scope/audience checks
just to make login pass. No live compatibility test can run against a nonexistent
Phase 0 endpoint. Future acceptance IDs are RT-MCP-01…05 and RT-CLIENT-01 in
[regression-testing.md](../security/regression-testing.md).

Client hardening advice (separate profiles, limited unrelated tools, protected
credential storage) is advisory. KeepTabs cannot enforce how an authorized agent
stores or redistributes received data, and does not rely on permission prompts.
