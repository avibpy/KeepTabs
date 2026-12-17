# Slice 1 focused implementation review — 2026-12-17

Scope: OIDC, revocable sessions, CSRF, privileges, forced RLS and pooled connections.
Phase 0 architecture was not reopened. Scope remains isolated local development
with synthetic identities and data; no merge or public deployment is authorized.

Independent reviewer: Claude (`claude-opus-5-5`), invoked through the installed
Claude review skill in tool-free static mode. The runner used a fresh directory
outside the repository, restricted mode, no user/project/local settings, no skills,
no session persistence and an explicitly empty MCP configuration. Preflight and
both review streams report `tools: []`, `mcp_servers: []`; no tool-use events occurred.
Built-in CLI plugins were reported, but no host/repository execution tools were
available to the model. Inference authentication remained in the CLI transport,
not in the source bundle. This is the static fallback in the independent-review
procedure, not a claim of a disposable OS sandbox or independent human approval.

Raw results: [initial](reviews/slice1-initial.txt),
[follow-up](reviews/slice1-followup.txt). Corresponding manifests bind exact supplied
files and input digests. Raw JSONL, prompts and capability preflight remain under
`.context/implementation-review/`. No local credentials were included.

| Finding | Correction and evidence |
|---|---|
| F1: disable/logout FK lock cycle | User locks use NO KEY UPDATE, compatible with audit FK KEY SHARE; real concurrent barrier tests cover disablement and login replacement against logout |
| F2: unverified interactive authentication | `max_age=0`, required integer signed `auth_time`, bound to the server's login transaction with 30s skew; actual Keycloak SSO test strips request parameters and is denied |
| F3: unbounded provider exchange | One 15s total deadline; 128 KiB wire limit on token and JWKS; identity encoding only; malformed/recursive/type failures become generic sign-in failure |
| F4: anonymous global login exhaustion | Per-observed-peer login/callback quotas; forwarding headers confer no identity; global count is only a storage backstop; cookie-less callback probes do not consume quota |
| R1–R4 | Migrator global default function privileges deny PUBLIC execution, explicit pg_temp-last search paths, connection/statement/lock timeouts, one TLS context per OIDC instance |
| V1/V2 evidence gaps | Direct transport tests require the intended limit exception for valid oversized JSON, chunked bytes and real gzip; exact 128 KiB passes; live activity cannot extend freshness, and creation bounds are checked against signed and DB time |

Initial and follow-up verdicts: **PASS WITH CONDITIONS**. Follow-up found no code
blocker for the local Slice 2 gate and required the V1/V2 evidence improvements.
Those regressions pass (including 30 focused hardening cases). The complete local check passed **270 tests (269 security)** plus two strict-TLS
browser tests; logs bind the final Slice 1 checkpoint; later inbox work is a
separate reviewable change. The reviewer explicitly permits closing V1/V2 by tests
without another architecture review.

## IdP revocation policy

The effective sign-in freshness limit is now **15 minutes**, independent of user
activity. Store the earlier of DB time +15m and signed IdP `auth_time` +15m; check
it after acquiring locks on every authorization, including delivery. Existing
sessions were expired by migration 0002. Fresh sign-in uses the same established
OIDC code flow. No refresh/access/ID tokens are retained. The approved 60-minute
idle and 24-hour absolute limits remain upper bounds, not permission to bypass
this shorter freshness limit.

Provider-only disablement/logout therefore has a maximum remaining exposure of
15 minutes, plus at most 30s accepted provider clock skew. Local KeepTabs disablement
or revocation denies at the next authorization point. An IdP must enforce account
disablement when authenticating; no upstream state is inferred from a browser
cookie. The 30s auth_time tolerance allows equally recent SSO; this is not human
presence or proof of retyping a password. No silent refresh, Keycloak admin API or
back-channel delivery guarantee is claimed. Fresh interactive sign-in is the small,
provider-independent policy chosen under this task's revocation-hardening authority.

## Containers and remaining limits

[CVE-specific triage](container-cve-triage.json) covers all 28 original Critical/High
CVEs and five additional Go CVEs found by the refreshed scan. PostgreSQL starts as
its existing non-root user; a derived image removes only unused `gosu`, with no new
packages, compiler or service. Compose uses its content-addressed local image and
never pulls a replacement implicitly. Fresh-volume initialization was also checked.
The hardened runtime scan reports **0 Critical/High**, with 3 Medium findings.

Keycloak uses upstream **26.8.3** at digest
`sha256:d4b6ba7b426d96b94d4b47d631d6eaa435c86a4857785491522aec92c51bc222`.
Guava is 33.7.2-jre and its original High advisory is absent. The scan retains one
High, CVE-2026-91403 (Java CA distrust): temporary exception ONLY for the already
provisionally accepted loopback/synthetic scope, owner @avibpy, expires **2026-12-31**
or the next patched upstream image, whichever comes first. No outbound HTTPS
federation is configured in this closed reference realm. Full unreachability is
not asserted; this exception never authorizes real confidential data or public use.
[Upstream Keycloak release](https://www.keycloak.org/2026/12/keycloak-2683-released),
[Red Hat advisory](https://access.redhat.com/security/cve/cve-2026-91403).

Non-blocking limits retained: broad local CA trust, usage-event/session retention,
manual local browser verification, same-user/DB-operator trust, external-provider
compatibility and public-load hardening. They remain requirements before broader
operating scope, not claims of production verification. No CI gate or Phase 0
regression was removed or weakened.

Selected exact runtime digests and refreshed scanner findings are in
[slice1-reviewed-images.json](slice1-reviewed-images.json). The historical image
review remains unchanged. Final source deltas after the follow-up input are the
reviewer-requested mandatory start time, callback-limiter placement, pull-never
policy, stronger V1/V2/V3 regressions and formatting only.
