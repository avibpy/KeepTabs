# Slice 1 verification

Date: 2026-12-14 (historical Slice 1 baseline).
The [2026-12-17 focused review](slice1-focused-review.md) supersedes its image and
provider-revocation residuals; the original evidence below is retained. Scope: local browser authentication and private workspace
foundation only. No record/task/MCP/sharing implementation, public deployment,
commit, push, PR, merge or GitHub-settings change is claimed.

## Implemented and locally verified

| Control | Evidence |
|---|---|
| Established login, server-bound identity | Real Keycloak authorization-code/S256 exchange through Authlib; two actual accounts receive distinct private workspaces; only validated issuer/subject is mapped |
| OIDC rejection | Real issuer exchanges reject corrupted PKCE/nonce; real signed-token tests reject issuer/audience/azp/nonce/expiry/future issuance/signature/algorithm failures; callback state is browser-bound, one-use and expires after five minutes |
| Server sessions | CSPRNG opaque handles, only hashes stored; 60-minute idle/24-hour absolute server expiry; login rotation, logout and bulk revocation; Secure/HttpOnly/SameSite=Lax host-only cookies; no retained provider tokens |
| Current authorization | Each request checks current session/user/workspace state; `/api/me` repeats the DB decision at delivery; tests cover disablement, revocation, expired sessions and expiry while blocked on a real database lock |
| Tenant isolation | Actual `keeptabs_runtime` PostgreSQL 18.7 role: non-owner, NOSUPERUSER/NOBYPASSRLS; forced RLS on workspaces/audit; two tenants, mismatched principal, missing/failed context, commit/rollback and pooled reuse deny disclosure |
| Privilege isolation | Runtime direct writes, auth-table reads, role escalation and audit update/delete deny; migration owner is also subject to forced RLS for cross-tenant writes; startup rejects migration credentials |
| Audited provisioning | One workspace per enrolled user; provisioning/session changes and metadata audit share a transaction; injected audit failure rolls back both workspace and session; runtime has no direct workspace mutation grant |
| Operator accountability | Disable/bulk revocation atomically revoke sessions and record operator DB role, operation and separate target user ID; no administrative HTTP endpoint |
| Browser boundary | Origin + CSRF checks, bounded requests, no permissive CORS, CSP/frame denial/no-store/no-referrer/nosniff, generic errors and disabled access logs; identity overrides and unknown fields deny |
| Local TLS and UI | macOS certificate verification and real Chromium with `ignoreHTTPSErrors: false`; real sign-in/private landing/logout, denied tokenless logout, empty browser token storage, no page exceptions, desktop/mobile screenshots |

Auth bootstrap tables are protected by narrowly granted SECURITY DEFINER functions,
not tenant RLS before identity exists. Function search paths are fixed; PUBLIC
execution is revoked. Tenant RLS covers the workspace and its audit. Runtime
cross-tenant writes are denied by lack of DML grants; separate owner-role tests
exercise forced RLS WITH CHECK. Do not conflate those mechanisms.

The response authorization point is the final current-database check immediately
before constructing the bounded `/api/me` response. It does not recall bytes
already sent or attest human presence. No derived records exist, so transitive
information-flow controls and their full RT-FLOW suite remain specified.

## Check results

- `scripts/check.sh`: exit 0; Ruff lint/format, strict mypy, locked frontend install,
  TypeScript/Vite build, npm audit, **237 security tests** and **238 full tests**,
  offline zizmor, hash-locked pip-audit and redacted Git history gitleaks passed.
- A redacted gitleaks scan of the complete 88-file source snapshot (including new
  uncommitted files, excluding ignored local credentials/builds) found no leaks.
- The original Phase 0 regression files/collection guard were preserved. CI retains
  both original full/security commands and gates; test setup now starts the real
  pinned PostgreSQL/OIDC environment. Locked npm audit joins the Security gate.
- `npm test --prefix web`: **2 real Chromium browser tests passed**, with TLS
  verification enabled. Screenshots: `.context/slice1-desktop.png`,
  `.context/slice1-mobile.png`. Browser: Chromium 160.0.8195.19, revision 1259,
  installed by the locked Playwright 1.66.0 tool.
- Synthetic dedicated-test-DB mutation experiments: disabling workspace RLS and
  omitting provisioning audit each cause the corresponding regression to fail.
  Both controls were restored in `finally` before the final full suite. A separate
  test process omitting nonce validation also makes the signed-token test fail.
  Expected failures are sensitivity evidence, not failed final checks.
- System used: macOS, Python 3.12.14, Node 25.6.1, npm 11.9.0, Docker Engine 29.1.3,
  Compose 2.40.3. PostgreSQL and Keycloak ran as linux/arm64 containers. The separately reviewed Psycopg binary wheel
  supplies **libpq 18.7 / OpenSSL 3.5.10** on this Mac; the host libpq 14.20 is
  not used. Wheel-native dependency patching remains part of dependency upgrades.

Local command logs/raw scanner reports are under `.context/`; sanitized selected
artifact inventories and the image findings are committed-source candidates in
this directory. The local snapshot manifest binds exact source files/hashes;
no containing commit ID is invented for uncommitted work.

## Dependency and container results

[Dependency review](slice1-dependencies.md), [Python inventory](slice1-python-inventory.json),
[npm inventory](slice1-npm-inventory.json), [image findings](slice1-image-review.json).

The locked Python and npm advisory audits found **zero known vulnerabilities**.
The initial vulnerable JOSE candidate and Bookworm image candidate were rejected,
not installed as final selections. Container scans are **not clean**:

| Selected image | Trivy findings by severity | Disposition |
|---|---|---|
| PostgreSQL 18.7-alpine3.25 | 1 Critical, 25 High, 31 Medium, 3 Low, 6 Unknown | Critical/High findings are in the Go standard library embedded in the `gosu` privilege-drop CLI, not the PostgreSQL server or OS packages. This configuration invokes it locally with fixed entrypoint arguments; it is not an HTTP/TLS service. Findings remain recorded, not declared fixed or suppressed. |
| Keycloak 26.8.2 | 2 High, 30 Medium, 33 Low | High findings: CVE-2026-91403 (OpenJDK CA trust) and CVE-2026-102554 (Guava object deserialization). No external identity federation or Java object-deserialization API is configured. Full reachability has not been independently proven; upstream patching/review remains required. |

Scans used Trivy 0.70.0; vulnerability DB updated 2026-12-14 07:10 UTC, Java DB
updated 2026-12-14 00:59 UTC. The checked-in image report retains every reported
finding and raw-report digests. No ignore policy or severity suppression was used.
Loopback-only exposure and a closed synthetic realm limit the reference local
setup; they do not justify public deployment or an assertion that these advisories
are harmless. Re-scan/review patched exact image digests before confidential
production use. The application is working locally, not production certified.

## Explicit limitations and unverified controls

- IdP-only logout/disablement cannot immediately revoke an application session.
  The KeepTabs operator must disable/revoke too; otherwise the remaining 24-hour
  absolute session lifetime is the bound. No refresh token is retained, and no
  Keycloak administrative API or back-channel logout integration is used.
- The local machine, Docker operator and database administrator remain trusted.
  Database owners can alter audit/control code; append-only runtime grants are not
  tamper evidence against them. No host/process-isolation guarantee is made.
- HTTPX's current compatibility path emits two upstream deprecation warnings.
  The reviewed exact versions interoperate in real tests; future HTTPX2 migration
  needs its own artifact review. No unreviewed replacement was substituted.
- Public-load hardening, real external-provider compatibility, full accessibility
  certification, independent security review and remote GitHub/CodeQL results were
  not performed by this local task. Existing CodeQL Python/actions checks remain;
  new frontend validation here is TypeScript/build/npm audit plus browser tests.
- Record versions/permanent content purge are [specified](data-lifecycle.md), not
  implemented. No record payloads, search, tasks, MCP, provider execution,
  connectors or team collaboration are enabled by this slice.
