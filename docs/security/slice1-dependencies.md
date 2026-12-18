# Slice 1 dependency review

Review date: 2026-12-14 (historical baseline). The [2026-12-17 focused review](slice1-focused-review.md)
and [selected images](slice1-reviewed-images.json) supersede the image selections below. Owner approved Authlib/OIDC, reference Keycloak and the
Phase 1 stack; these selections implement that authorization. No AI SDKs.
`uv.lock` and `web/package-lock.json` are the artifact authorities (hash/integrity).
The adjacent Python/npm inventories record exact versions, licenses and transitives.

| Direct Python runtime selection | License | Necessity / risk |
|---|---|---|
| FastAPI 0.168.0 | MIT | ASGI routing; Starlette/AnyIO parsers and request lifecycle |
| Pydantic 2.14.4 | MIT | Strict configuration/response validation; native Pydantic Core |
| Uvicorn 0.56.0 | BSD-3-Clause | Minimal ASGI + TLS server; h11/Click; no standard extras |
| SQLAlchemy 2.1.10 | MIT | Bound SQL, pooling and transactions; no asyncio extras |
| Alembic 1.20.1 | MIT | Reviewed migrations; Mako/MarkupSafe execute trusted migration code |
| Psycopg + psycopg-binary 3.3.10 | LGPL-3.0-only | PostgreSQL protocol and pinned native client bundle; avoids the host’s unsupported libpq 14.20 |
| Authlib 1.9.11 | BSD-3-Clause | OIDC/OAuth client and claims validation, not an authorization server |
| HTTPX 0.29.0 | BSD-3-Clause | OIDC HTTPS transport and integration-test client |
| joserfc 1.7.6 | BSD-3-Clause | Authlib's maintained typed JOSE verification backend; explicit security floor |

The initial joserfc 1.6.8 candidate failed pip-audit (CVE-2026-119283/119284).
It was replaced **before runtime installation** by reviewed 1.7.6, the published
fixed release. Final locked Python audit: zero known vulnerabilities.
Authlib/JOSE bring cryptography (native Rust/OpenSSL), CFFI/pycparser; review these
as executable native dependencies. HTTPX brings httpcore/h11, certifi and idna.
No source builds are needed: installation uses `uv sync --locked --no-build`.
The pure-Python candidate loaded host libpq 14.20, so the separately reviewed
`psycopg-binary==3.3.10` wheel is selected through the exact Psycopg binary extra.
It is the same maintained upstream and license, with no extra Python dependencies.
Its bundled libpq/OpenSSL add native import-time execution and patch responsibility;
wheel hashes are locked, source builds are disabled, and its actual native versions
are recorded in the verification evidence. LGPL notices and relinking/source obligations
must be retained for redistribution; no product distribution is made here.

| Browser / build selection | License | Necessity / risk |
|---|---|---|
| React / React DOM 19.3.1 | MIT | Browser rendering; scheduler transitive; no HTML injection APIs |
| TypeScript 7.0.2 | Apache-2.0 | Build-time type check |
| Vite 8.4.3 / React plugin 6.3.1 | MIT | Build only; review native bundler and transform transitives |
| @types/react 19.3.3 / @types/react-dom 19.3.0 | MIT | Build-time typing |
| @playwright/test 1.66.0 | Apache-2.0 | Real Chromium OIDC and CSRF integration tests |

`npm audit` of the exact lock returned zero vulnerabilities. Install via `npm ci
--ignore-scripts`; optional fsevents has an install hook that is **not executed**.
Playwright's browser installation is an explicit separate test-tool action, never
an npm postinstall. Vite does not serve the authenticated application in the
reference setup; Uvicorn serves the compiled static assets with security headers.

Maintenance/source review: published current stable releases from the documented
upstream projects; upstream source/security policies and release channels are
available. Authlib/joserfc share an upstream, so are correlated supply-chain risk.
Release recency, hashes and clean advisory scans do not prove code benevolent.
Preserve notices for all permissive-license packages in the inventories. No
unreviewed optional extras, dynamically selected provider packages or floating
container tags are permitted.

## Infrastructure selections

- PostgreSQL **18.7-alpine3.25**, official Docker Library image:
  `postgres:18.7-alpine3.25@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58`.
  PostgreSQL License; Alpine/musl base components have their own package licenses.
  Current supported minor of the established 18 series; no new-major dependency.
- Keycloak **26.8.2**, upstream image:
  `quay.io/keycloak/keycloak:26.8.2@sha256:8671e6d0c04be1cbad611282a4f01180c548af08a2b028686b00245e90c24406`.
  Apache-2.0 plus upstream third-party notices; includes JVM/Quarkus and OS packages.
  Only local realm import/configuration is Keycloak-specific; application auth uses
  OIDC endpoints exclusively. Public signup is disabled in the imported realm.

Digests above bind multi-platform manifests; the verification record identifies
actual platform/image and container vulnerability scan results. Do not treat a
successful pull or scanner execution as a clean vulnerability result. Scans cover
known advisories, not a source audit. Pending scan results must be resolved before
calling this slice verified.

Sources: [PyPI metadata](https://pypi.org/), [Authlib](https://github.com/authlib/authlib),
[joserfc](https://github.com/authlib/joserfc),
[PostgreSQL support](https://www.postgresql.org/support/versioning/),
[Docker Library PostgreSQL](https://github.com/docker-library/postgres),
[Keycloak downloads and third-party notices](https://www.keycloak.org/downloads),
[React](https://github.com/facebook/react), [Vite](https://github.com/vitejs/vite),
[Playwright](https://github.com/microsoft/playwright).

The Bookworm candidate was rejected after its broad OS advisory findings. The
selected, separately reviewed Alpine 3.25 build has no detected High/Critical OS
package findings. High/Critical Go findings are in the `gosu` privilege-drop CLI,
not PostgreSQL or a network service. Keycloak findings and full dispositions are
recorded in `slice1-verification.md`; no advisories are filtered from the record.
