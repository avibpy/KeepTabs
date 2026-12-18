# Phase 1 execution plan

Status: **Owner accepted; Slices 1–3 implemented locally with synthetic data. MCP remains unimplemented.** Updated: 2026-12-17.

The owner separately authorized Durable Inbox, including edit/archive, immutable history,
permanent deletion and concurrency controls from later milestones. See the concise
[Slice 2 verification](security/slice2-verification.md); this does not activate other later-slice features.

Slice 3 is now owner-authorized for record types, explicit status transitions,
priority, tags, timezone-explicit deadlines, filters, deterministic text search,
private dashboard counts and server-established source metadata. This includes
organization capabilities originally listed in milestones 4–5 below; later MCP
implementation is still deferred to a separately scoped task. Slices 1 and 2 are
accepted only for isolated local development with synthetic data.

The owner closed Phase 0, accepted PR #1 enforcement evidence and authorized
Phase 1, including the documented solo-maintainer push-protection bypass limitation
subject to reviewing bypass alerts. This supersedes historical blockers; it is
owner acceptance, not fresh platform verification. Revision 3 and INV-01–08 remain
binding. Deliver a useful personal workspace without an AI connection.

## 1. Application and database structure

One Python 3.12/FastAPI modular monolith: `src/keeptabs/{auth,authorization,records,audit,db}`;
Alembic migrations in `migrations/`; React/TypeScript/Vite in `web/`.
Routes validate; services authorize and own transactions; repositories require
server-established tenant/principal context.

PostgreSQL: separate application/IdP databases and credentials; non-owner
`NOSUPERUSER NOBYPASSRLS` runtime role, forced RLS, transaction-local identity,
tenant/object composite foreign keys and separate migration authority.
Use synchronous SQLAlchemy. UI/API share one origin; Vite proxies local API calls.

## 2. Authentication ADR and dependencies

[ADR 0002](adr/0002-phase1-authentication.md) selects Keycloak OIDC and Authlib,
backend-held credentials and revocable server-side sessions. Complete the
release-specific dependency review before additions; owner accepted ADR 0002 and its session defaults.

| Proposed direct dependency | Necessity / license / main review concern |
|---|---|
| FastAPI, Pydantic | API and strict schemas; MIT; parser limits and transitive Starlette/AnyIO/Pydantic Core |
| Uvicorn (minimal extras) | ASGI server; BSD-3-Clause; HTTP parser and proxy-header configuration |
| SQLAlchemy, Alembic | Parameterized persistence and migrations; MIT; migration code and Mako execute as trusted code |
| Psycopg 3 | PostgreSQL driver; LGPL-3.0-only; retain notices and review redistribution obligations; libpq artifact/patch provenance |
| Authlib, HTTPX | OIDC client and its configured-endpoint transport; BSD-3-Clause; JOSE/cryptography and HTTP/TLS transitives |
| React, React DOM | Browser UI; MIT; render text safely and review shipped browser code |
| TypeScript, Vite, React Vite plugin | Build-time only; Apache-2.0 / MIT / MIT; npm transitive and install-script execution |
| PostgreSQL, Keycloak | Required infrastructure; PostgreSQL License / Apache-2.0; patching, image provenance and configuration |

Preliminary upstream documentation/metadata review: 2026-12-14. Published releases
are maintenance signals, not security clearance. Before installation, record exact
artifacts, ownership/security-response signals, advisories, license obligations,
resolved transitives and install/import risks under
[supply-chain §2](security/supply-chain.md#2-dependencies), including owner review
for security-boundary dependencies. Use `uv add`/hashed `uv.lock`, locked npm/`npm ci`
and digest-pinned images. Apply the same review to test tools. No broad extras.

Sources: [FastAPI](https://fastapi.tiangolo.com/),
[SQLAlchemy](https://www.sqlalchemy.org/), [Alembic](https://alembic.sqlalchemy.org/),
[Psycopg metadata](https://pypi.org/project/psycopg/),
[Authlib metadata](https://pypi.org/project/Authlib/),
[HTTPX metadata](https://pypi.org/project/httpx/), [React](https://react.dev/),
[Vite](https://vite.dev/). Exact selected artifacts and review results are in [slice1-dependencies.md](security/slice1-dependencies.md).

## 3. Minimum data model

- **User / external identity:** active flag, unique verified `(issuer, subject)`;
  no email-based identity or self-selected membership.
- **Workspace:** tenant ID, one unique owning user, active flag. One private
  workspace per enrolled user; no memberships, invitations or sharing roles.
- **Login transaction / session:** expiring one-use login state/nonce/PKCE material;
  hashed opaque session handle, server-bound user/workspace, expiry and revocation.
  narrowly privileged auth lookup; no product read before identity binding.
- **Record / immutable record version:** tenant, owner, current version, timestamps;
  versioned title, plain-text body, kind (`inbox`, `task`, `commitment`, `decision`,
  `question`, `blocker`), status (`open`, `in_progress`, `done`, `cancelled`, `archived`),
  priority (`none`, `low`, `normal`, `high`), bounded tags and optional UTC deadline.
  Server-generated attribution, private/browser-only classification and untrusted
  provenance; updates require the expected version.
- **Audit event:** tenant, actor, request ID, operation, object and old/new versions,
  changed field names, outcome and timestamp, committed with the mutation.
  No content/credentials in audit/logs; runtime cannot update/delete audit.
  Deletion removes content versions, leaving a content-free tombstone.

No derivation or citation/dependency API in this phase. Converting an inbox item
changes its kind in place with a new version; it does not create a derived record.
Future derivation must implement INV-03/04 before activation.

## 4. API and UI boundaries

Backend: login, fixed callback, CSRF-protected logout, `/api/me`;
`/api/records` create/list/search, `/api/records/{id}` read/version-checked edit/delete,
and an authorized per-record audit view. Identity, ownership and classification
arguments are forbidden. No mutation over GET. All product endpoints require login.

UI: sign-in, quick-capture inbox, list/detail editor, filters, search and history.
Plain text, no automatic links/images. Responsive keyboard-accessible layout,
visible private state, empty/loading/error states, save/conflict feedback.

## 5. Security acceptance criteria

Every slice includes positive and negative authorization/isolation/validation tests:

- **INV-01/02/04:** deny missing/forged/revoked identity and guessed IDs; two-user/
  two-tenant CRUD/search/history tests; PostgreSQL runtime-role RLS tests for missing
  context, cross-tenant writes and pooled reuse (RT-POL/TEN/DB and applicable REV).
- **INV-02/04:** scope before search/ranking/counts/pagination; hidden rows cannot
  affect visible results. Reauthorize each page and final delivery; test concurrent
  deactivation. No response caching.
- **INV-05/06:** reject unknown fields, bound input/rates/results, parameterize SQL,
  render inert text, apply CSRF/Origin checks and browser headers. Test XSS,
  injection, oversized input and absent sharing controls (RT-DATA/DISC).
- **INV-07:** test mutation/audit rollback, stale writes, denied audit tampering,
  content-free deletion and fake-secret exclusion from logs/errors/audit (RT-AUD/SEC).
- **INV-08:** retain Phase 0 tests; pass `scripts/check.sh`, frontend build/type/
  browser checks and real PostgreSQL tests without skips. Track **specified →
  implemented → verified** per control/revision; applicable security tests must
  fail with the control deliberately broken. Slice 1 evidence is in [slice1-verification.md](security/slice1-verification.md).

## 6. Ordered implementation milestones

Each slice includes its schema/API/UI and applicable negative tests.

| Slice | Working result / exit evidence |
|---|---|
| 1. Sign-in and private workspace | Reviewed auth dependencies/ADR; local PostgreSQL + Keycloak; login/logout, `/api/me`, empty UI; real issuer/session and two-user RLS tests |
| 2. Durable private capture | Create/list/read plain inbox items after restart; migration, immutable version and atomic audit; hostile input, guessed IDs and audit-failure rollback tests |
| 3. Organize and edit | Convert inbox into all five kinds; edit status/priority with version conflict handling; foreign-owner and stale-write denials |
| 4. Track commitments | Tags/deadlines, due/overdue views; timezone, validation and isolation tests |
| 5. Find and review | PostgreSQL text search, filters and bounded pagination; private history and deletion; count/snippet isolation, audit grants and content-removal tests |
| 6. Finish the personal workflow | Responsive/accessibility polish and complete capture-to-completion browser test; full checks and synthetic backup/restore smoke test |

## 7. Exclusions and remaining decisions

No MCP, managed agents, provider credentials, automatic ingestion, team sharing,
vectors, autonomous execution, connectors, unrestricted fetching, attachments,
notifications, response caching, derived summaries or publication. No public deploy,
merge, repository-setting change, push or PR creation is authorized by this plan.

Defaults: local-only, operator-enrolled users, self-hosted Keycloak, plain text,
one workspace/user, UTC storage/local display. Remaining: reviewed artifact pins/
test tools, local TLS setup and session timeouts (ADR 0002). Future public deployment
needs hosting, IdP operations/recovery and backup-retention decisions; these do not
block local development. Slice 1 is complete; later implementation needs its own scoped task.
