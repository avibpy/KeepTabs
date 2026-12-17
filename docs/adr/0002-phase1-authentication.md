# 0002. Phase 1 browser authentication

- Status: Accepted by owner on 2026-12-14; Slice 1 implementation authorized
- Date: 2026-12-14

## Context

The owner authorized a private personal web workspace, deferring MCP. Revision 3
requires established OIDC/OAuth infrastructure and a library selected before
authentication implementation. KeepTabs must not implement passwords, OAuth
protocol machinery, JWT verification or cryptographic primitives itself. Login
identifies a principal; deterministic KeepTabs code decides access.

## Decision

Use **Keycloak as the configured OIDC provider and Authlib as the backend OIDC
client**, with HTTPX for its auth-only transport. Keycloak owns passwords, account
recovery, MFA and identity-provider token lifecycle. KeepTabs is one confidential
web client, using authorization code + S256 PKCE, state and nonce through Authlib.
No implicit/password grant, dynamic registration or browser bearer-token API.

The backend exchanges the code and uses the library to validate signature,
algorithm allowlist, exact issuer, audience/authorized party, expiry and nonce.
Configure the issuer, discovery/JWKS/token destinations, client and exact callback
at deployment; requests cannot choose them. Verify discovered endpoints against
that configuration and deny redirects to unapproved destinations. Login return
locations are same-origin allowlisted paths, never arbitrary URLs.

Use PostgreSQL-backed one-use login transactions (five-minute expiry), bound to
the initiating browser, for state/nonce/PKCE material. Authlib owns protocol and
cryptographic validation; its session/cache integration uses server-side storage.
Keep transient protocol secrets and any tokens out of browser-readable cookies,
URLs beyond the unavoidable code callback, logs and error reports. Consume state
once, redact callback queries and redirect immediately to a clean UI URL.
Do not copy the demo's signed-cookie token storage pattern.

Map only verified `(issuer, subject)` to operator-enrolled active users and their
one private workspace. No email-based linking, open signup, tenant claim trust or
client-supplied act-as fields. Restrict pre-auth lookup privileges; unavailable or
unknown identity denies access. Workspace provisioning is idempotent, server-side
and atomically audited. Keycloak uses a separate DB and migration/admin credentials. Local realm import is
automated with registration disabled; application code has no Keycloak admin APIs.

After login, use an opaque random application session identifier generated with
standard-library CSPRNG facilities; store only its hash with server-bound user,
tenant, idle/absolute expiry and revocation. This is storage/binding around library
authentication, not a custom token format or signature algorithm. Initial timeout
defaults: 60-minute idle, 24-hour absolute; rotate on login, revoke on logout and
check active user/workspace/session in current DB state on every request and final
delivery. App logout always invalidates locally even if the IdP is unavailable.

Cookie: `__Host-` prefix, `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, no Domain.
Serve UI/API on the same origin using local TLS for the auth slice; no permissive
CORS or production insecure-cookie mode. Protect all unsafe methods with a
session-bound CSRF token plus exact Origin checks. Callback CSRF uses one-use
state/nonce. Set bounded requests, rate limits, CSP, frame denial, `nosniff`,
`Referrer-Policy: no-referrer` and `Cache-Control: no-store` on private/auth responses.
Honor forwarded headers only from explicitly configured trusted proxies.

Do not retain refresh tokens for this phase: expired sessions require login again.
Document that IdP-only logout/deactivation does not itself revoke an already issued
application session immediately; local revocation does, with absolute expiry as
the external-logout bound. Immediate IdP-driven revocation would require verified
back-channel logout or session introspection, not a claim inferred from JWT expiry.

## Alternatives considered

- **Managed OIDC:** viable later, but adds an external account/operating dependency
  for local development. Deployment-configured external OIDC endpoints use the same client; no Keycloak admin API dependency.
- **SPA token storage / custom password auth:** unnecessarily expands browser
  credential exposure or makes KeepTabs responsible for authentication internals.
- **Auth reverse proxy:** established option, but adds another application boundary
  and trusted-header configuration when a backend OIDC client suffices.

## Consequences and verification

Keycloak adds a service that must be patched, backed up and configured securely;
it is authentication infrastructure, not a second product service. Authlib/HTTPX
are BSD-3-Clause; Keycloak is Apache-2.0. Authlib brings JOSE/cryptography and HTTPX
brings HTTP/TLS dependencies. The exact artifact/license/advisory review is in
[slice1-dependencies.md](../security/slice1-dependencies.md); published docs
are feasibility evidence, not KeepTabs conformance tests or owner artifact approval.

Test actual Keycloak/Authlib login and logout plus wrong issuer/audience/nonce,
expired token, missing/replayed state, PKCE mismatch, hostile redirects, forged
headers, session fixation/expiry/revocation, inactive user/workspace, CSRF and
auth-outage denial. No insecure auth bypass enters the application; deterministic
test doubles are confined to tests. Preserve AG-05/08/09/11 protections and add
browser-session tests under INV-01/02/04/05/07. MCP registration, consent and client
compatibility remain unimplemented and separately authorized work.

Sources checked 2026-12-14:
[Keycloak OIDC](https://www.keycloak.org/securing-apps/oidc-layers),
[Authlib Starlette integration](https://docs.authlib.org/en/v1.7.0/oauth2/client/web/starlette.html),
[Authlib source/license](https://github.com/authlib/authlib),
[Keycloak source/license](https://github.com/keycloak/keycloak).
The integration documentation demonstrates the approach; the release to pin is
chosen by the artifact review, not by this documentation URL.

## Owner session defaults and freshness validation

The owner accepted 60-minute idle, 24-hour absolute and 5-minute login-transaction
lifetimes. These are KeepTabs PostgreSQL session policy, not Authlib token-lifetime
settings. Authlib validates the OIDC exchange/claims; PostgreSQL enforces expiry
using actual time after relevant locks. Idle activity cannot extend absolute expiry.
The browser cookie is Secure/HttpOnly/SameSite=Lax with a 24-hour maximum lifetime;
server revocation remains authoritative. Session/state/CSRF values come from the
standard-library CSPRNG, with opaque session handles stored only as SHA-256 hashes.
No custom cryptographic or OAuth implementation is introduced.

Local disablement atomically marks the user inactive and revokes all sessions.
Operator bulk revocation is separately available. Current checks deny disabled
accounts/workspaces and revoked/expired sessions at the next authorization point.
The 24-hour IdP-only revocation lag is a documented residual, not a freshness claim
about upstream account state. Immediate IdP-driven revocation/back-channel logout
is not implemented. Browser sessions still do not establish human presence.

Real Keycloak/PostgreSQL, hostile signed-token and strict-TLS browser tests are
recorded in [slice1-verification.md](../security/slice1-verification.md). External
OIDC compatibility is limited to the documented RS256/confidential-client profile;
no untested external provider or MCP client is advertised as verified.

## 2026-12-17 focused implementation correction

The owner requested a tighter bounded IdP revocation policy. Migration 0002 adds
an activity-independent 15-minute sign-in freshness limit, derived from signed
`auth_time` and DB time; the maximum provider-clock allowance is 30 seconds.
Expired freshness requires a fresh OIDC code flow, without retaining provider
tokens or implementing provider admin APIs. This supersedes the earlier 24-hour
provider-only revocation residual. Cookie absolute and idle upper limits remain
24h/60m. Exact review findings and evidence: [focused review](../security/slice1-focused-review.md).
