# 0003. Fixed-client MCP resource authentication

Date: 2026-12-17. Status: implemented for owner-authorized local Slice 4; pinned-client evidence
and limits are recorded in [Slice 4](../slice4-mcp.md).

KeepTabs is an OAuth resource server using the official Python MCP SDK 2.3.0.
The existing deployment-configured Keycloak remains the reference authorization
server; no KeepTabs OAuth server, DCR, CIMD fetching or provider credentials.
External providers must implement the same fixed-client, S256 authorization-code,
resource-audience, introspection, refresh rotation and revocation profile.

Fixed public client registrations and callbacks are deployment configuration.
Public client IDs identify configured registrations, never attest executables.
The AS owns authorization transactions, codes and token lifecycle. Resource
metadata advertises only the configured issuer. The resource verifies tokens
through the configured HTTPS RFC 7662 endpoint with authenticated introspection,
bounded responses, verified TLS, no redirects, no environment proxies and no
request-selected destinations. No raw bearer token is persisted or logged.

Every decision requires active introspection, exact issuer, subject, configured
client, resource audience and positive expiry with issuance lifetime at most
600 seconds. Current KeepTabs user, workspace, connection, scopes and policy are
separate requirements. A final business-service check precedes commit/delivery.
There is no positive authorization cache or availability fallback. AS outage
denies access. Connection revocation/account disablement applies at the next
authorization decision; IdP revocation is bounded by a fresh introspection at
that decision, subject to the IdP's documented processing of revocation. Already
delivered bytes cannot be recalled; this is not distributed transaction atomicity.

Browser cookies authorize only browser routes and never substitute for a bearer
credential. Stateless Streamable HTTP session handles carry no authority.
Read scope is the initial default; proposal scope needs independent consent and
does not authorize record edits, publication, approval or administration.
Record-service authorization and PostgreSQL RLS remain authoritative.

The dependency review is [here](../security/slice4-dependencies.md). This ADR
does not change the frozen architecture or authorize public deployment.

Reference refresh: both public clients support optional `offline_access`, bounded
to 60 minutes idle and 24 hours absolute with rotation/reuse=0. It grants no
KeepTabs business permission. Codex must request it initially to avoid its refresh
path requesting an unavailable scope. Browser logout revokes only its own session.
Use browser connection revocation for KeepTabs access; native client logout removes
local OAuth credentials, and the AS controls token/refresh-grant revocation.
Reconsent creates a new empty connection: an existing AS refresh credential for
the same user/client may obtain a new token and use that new connection. This is
not executable or OAuth-session attestation. Revoke the AS credential when needed.

Initial introspection precedes database checkout. The final live check runs under
authority locks with a five-second total bound; browser/operator revocation uses
a bounded seven-second lock wait. Unsuccessful revocation reports failure and
must be retried, never treated as a committed revocation. PostgreSQL serializes
committed revocation with in-flight delivery; bytes already delivered remain outside
recall. This does not make AS and database decisions a distributed transaction.

Availability residual: `asyncio.run` may wait for OS DNS executor shutdown beyond
the async timeout with a hostname endpoint. The verified IP-literal reference
avoids DNS. External hostname-based AS profiles require bounded resolver-cleanup
verification before use; the five-second claim is verified only for the reference
profile. Failure remains closed, but availability is not universal.

Slice 5 closes that per-exchange DNS residual using a bounded four-slot standard-
library I/O executor and an independent caller deadline. Slots remain occupied
until real cleanup completes; saturation denies without queuing more work, late
results are discarded, and the request/PG transaction never joins resolver cleanup.
No positive authorization cache, new authentication protocol or dependency is added.
An OS resolver remains uninterruptible and can delay process shutdown; this is
separate from the verified caller/transaction deadline.
