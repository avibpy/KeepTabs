# Phase 0 Security Review

Status: **Proposed — pending owner sign-off and independent review**
(see [`independent-review.md`](independent-review.md)). Phase 1 does not start
until this review is accepted.

Scope: the Phase 0 repository (docs, CI, tests) and the proposed architecture,
including the Bring-Your-Own-Agent (BYOA) MCP integration added in this revision.

## How to read this document

Each area lists **gaps found** in the previous Phase 0 revision, the **required
controls** (normative for Phase 1), and a **status**:

| Status | Meaning |
|---|---|
| **Mitigated** | Control fully addresses the risk *as designed*. |
| **Partially mitigated** | Control reduces the risk; a documented residual remains. |
| **Accepted** | Residual risk knowingly accepted (owner sign-off required). |

Separately, **Evidence** says whether the control is **Implemented** (exists in
this repository and is tested now) or **Designed** (a requirement that must be
implemented *with its regression test* before the feature ships). Almost
everything outside CI is *Designed*: Phase 0 contains no product code.

Regression-test IDs (`RT-…`) are the tests Phase 1 must add; see
[`regression-testing.md`](regression-testing.md).

## Summary register

| # | Area | Status | Evidence |
|---|---|---|---|
| 1 | Approval replay, expiry, races | Mitigated | Designed |
| 2 | Authorization revalidation at execution | Mitigated | Designed |
| 3 | SSRF and network egress | Partially mitigated | Designed |
| 4 | Webhook authenticity and replay | Mitigated | Designed |
| 5 | Resource exhaustion, unbounded tokens | Partially mitigated | Designed |
| 6 | Malicious HTML, Markdown, URLs, attachments | Partially mitigated | Designed |
| 7 | PostgreSQL RLS bypass, DB runtime privileges | Mitigated | Designed |
| 8 | MCP authentication, authorization, confused deputy | Partially mitigated | Designed |
| 9 | Secret leakage via prompts, logs, tool responses | Partially mitigated | Designed |
| 10 | Memory poisoning, provenance integrity | Partially mitigated | Designed |
| 11 | Audit tampering, deletion semantics | Partially mitigated | Designed |
| 12 | CI bypass (skipped jobs, filters, modified tests) | Partially mitigated | **Implemented** (gates, fail-closed, tests); review dependency accepted |
| 13 | External agent configurations and MCP servers | **Accepted** (with mitigations) | Designed |

---

## 1. Approval replay, expiry and race conditions

**Gaps found.** D6 bound approvals to a payload hash but did not define a state
machine, atomic single use, invalidation when permissions change, or behavior
when execution crashes midway.

**Required controls.**

- Approval request states: `pending → approved → executing → succeeded | failed | outcome_unknown`,
  plus terminal `rejected`, `expired`, `revoked`. No other transitions.
- The action payload is stored server-side, canonicalized (sorted-key JSON, NFC
  strings) and immutable once the approval request exists. The executor runs the
  **stored** payload; nothing is resubmitted by a client or model.
- Approval binds: `approval_id`, `tenant_id`, `action_type`, `sha256(canonical payload)`,
  `requester`, `approver`, `connector_id`, `policy_version`, `expires_at`.
- **Single use via compare-and-set:** `UPDATE … SET state='executing' WHERE id=$1 AND state='approved' AND expires_at > now() RETURNING …`.
  Zero rows → abort. Two concurrent executors cannot both win.
- Default expiry 24h, tenant-configurable downward only. Expiry is checked by the
  database clock in the same statement, not by the worker clock.
- Approvals are **revoked** automatically when: the requester or approver loses the
  relevant permission, the connector is disconnected, the originating run is
  cancelled, or the target resource changes tenant or is deleted.
- Concurrent approve/reject: first committed decision wins (same CAS pattern).
- Crash after `executing`: never auto-retried unless the connector operation is
  idempotent with a provider-side idempotency key derived from `approval_id`;
  otherwise the state becomes `outcome_unknown` and a human reconciles.
- Approvals are never exposed as a tool or MCP operation. They are granted only in
  the KeepTabs UI by an authenticated human session (not an API token).
- The approval UI renders the canonical payload deterministically and shows which
  agent/client proposed it and whether the run was tainted.

**Status:** Mitigated · Designed.
**Tests:** RT-APR-01 replay after success rejected; RT-APR-02 concurrent execute (N
workers) → exactly one execution; RT-APR-03 expired approval rejected using DB time;
RT-APR-04 payload mutation after approval rejected; RT-APR-05 approval revoked on
permission loss; RT-APR-06 cross-tenant approval ID rejected; RT-APR-07 no MCP tool
or API token can approve.

## 2. Authorization revalidation at execution time

**Gaps found.** The architecture said the executor "re-checks authorization" without
saying for whom, and capability grants were evaluated only at run start.

**Required controls.**

- At execution the executor calls `authorize()` with **current** policy for both the
  requester (may this principal cause this action?) and the approver (may this
  principal perform it?). Either denial aborts with `failed`, audited.
- The target resource is re-loaded and its tenant re-verified; connector scopes are
  re-checked.
- Tool Gateway re-evaluates the grant on **every** tool call (not cached for the
  run). Grant revocation and permission changes take effect on the next call.
- Run tokens and MCP access tokens are short-lived (≤ 15 min for run tokens; see §8
  for MCP) and revocable server-side; revocation is checked on each request.
- Background/scheduled runs re-validate their owning human's permissions at each
  execution; a deactivated owner stops all their scheduled runs.

**Status:** Mitigated · Designed.
**Tests:** RT-AUTHZ-01 permission removed between approval and execution → denied;
RT-AUTHZ-02 grant revoked mid-run → next tool call denied; RT-AUTHZ-03 deactivated
owner's scheduled run does not execute.

## 3. SSRF and network egress restrictions

**Gaps found.** ST-09 only noted "connector endpoints from allowlist". There was no
egress model per component, no DNS-rebinding or redirect handling, and no rule for
self-hosted connector URLs (e.g. on-prem Jira).

**Required controls.**

- **No model-, user-, or content-supplied URL is ever fetched** in the MVP. Links
  found in content are stored as text.
- Egress is deny-by-default per component (network policy / security groups):
  - Agent sandbox: LLM provider endpoint and Tool Gateway only.
  - Ingestion and Executor: an allowlist of connector API hostnames, via an egress proxy.
  - API and core services: no general internet egress.
- Self-hosted connector base URLs, when supported, are admin-configured and validated:
  `https` only; resolve and reject loopback, private (RFC 1918, RFC 4193), link-local
  (incl. `169.254.169.254` and `fd00:ec2::254`), CGNAT, multicast and unspecified
  addresses; pin the resolved IP for the connection; disable redirects or re-validate
  each hop; no credentials sent after a cross-origin redirect.
- Outbound requests have connect/read timeouts and response-size caps.
- Cloud metadata endpoints are blocked at the network layer as well (IMDSv2 with hop
  limit 1 where applicable).

**Status:** Partially mitigated · Designed. **Residual:** a compromised connector
host can return malicious content (handled as untrusted content), and allowlisted
SaaS domains could be abused as exfiltration channels if an executor action is
approved (relies on approval review).
**Tests:** RT-SSRF-01 private/link-local/metadata addresses rejected (IPv4, IPv6,
IPv4-mapped IPv6, decimal/octal encodings); RT-SSRF-02 DNS rebinding (first resolve
public, second private) rejected; RT-SSRF-03 redirect to private address rejected.

## 4. Webhook authenticity and replay protection

**Gaps found.** ST-02 named signature verification and replay windows only.

**Required controls.**

- Verify the provider's signature over the **raw request body** before parsing,
  with a constant-time comparison, using a per-connection secret.
- Enforce the provider's timestamp header where one exists (±5 min); reject otherwise.
- Deduplicate by provider event/delivery ID in a store whose retention exceeds the
  replay window. Providers without timestamps rely on dedupe plus a per-connection
  secret rotation procedure.
- The tenant and connection are derived from the **verified registration** (URL path
  token mapped server-side + secret that verified), never from the payload body.
- Size limit before reading the body; rate limit per connection; the handler only
  verifies and enqueues — no processing inline.
- Authentic ≠ trustworthy: webhook content is still untrusted content (taint applies).
- Secrets are stored in the secrets manager and support overlapping rotation.

**Status:** Mitigated · Designed.
**Tests:** RT-WH-01 bad/missing signature rejected before parsing; RT-WH-02 stale
timestamp rejected; RT-WH-03 duplicate delivery processed once; RT-WH-04 tenant in body
ignored; RT-WH-05 oversize body rejected without buffering it fully.

## 5. Resource exhaustion and unbounded token consumption

**Gaps found.** Only per-run limits existed. There was no per-tenant budget
enforcement point, nothing for BYOA traffic, and no limits on ingestion parsing.

**Required controls.**

- **Managed mode:** per-run limits (turns, tool calls, output tokens, wall clock)
  enforced by core independently of the adapter; per-tenant and per-user daily token
  and cost budgets checked *before* each model call (estimate) and charged after
  (actual); hard stop when exceeded; agents cannot spawn agents.
- **BYOA mode:** KeepTabs does not pay tokens, but must not burn the user's
  subscription or our infrastructure: per-client and per-user rate limits on MCP
  calls; every tool result is size-capped and paginated (default cap ~8k tokens per
  result) so a single call cannot flood the client's context; search result counts
  bounded.
- Ingestion: per-item size limits, per-tenant volume quotas, queue backpressure,
  decompression ratio and size limits, timeouts on parsers, no regexes with
  catastrophic backtracking on untrusted input.
- Circuit breaker per provider and per connector.

**Status:** Partially mitigated · Designed. **Residual:** quota tuning; a determined
tenant can still consume its full allotted budget.
**Tests:** RT-RES-01 run halts at each limit even if the (fake) adapter ignores it;
RT-RES-02 tenant budget exhausted → model call refused before dispatch; RT-RES-03 MCP
result larger than cap is truncated/paginated; RT-RES-04 MCP rate limit returns an
error without doing work.

## 6. Malicious HTML, Markdown, URLs and attachments

**Gaps found.** Output handling covered model output only; nothing covered ingested
HTML, attachments, Unicode smuggling, or content returned to external agents.

**Required controls.**

- **Ingestion:** keep the raw original as an opaque blob; derive plain text with a
  non-executing parser; never execute scripts, macros, or follow embedded resources.
- **Unicode:** normalize to NFC; strip Unicode tag characters (U+E0000–U+E007F) and
  other invisible formatting used for hidden-instruction smuggling; flag bidi
  control characters.
- **UI rendering:** Markdown with raw HTML disabled; no remote images; link schemes
  limited to `https`, `http`, `mailto`; full destination shown (punycode for IDN);
  strict CSP (`default-src 'self'`, no inline script, `img-src 'self'`).
- **Attachments:** type allowlist checked by content sniffing as well as declared
  type; size caps; served only from a separate cookieless origin with
  `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`; complex
  formats (PDF, Office) parsed only in an isolated worker with CPU/memory/time limits
  (Phase 2+; MVP ingests text-bearing formats only).
- **MCP responses:** content returned to external agents is structured JSON with
  untrusted content in clearly named fields, not free-form Markdown; remote image
  Markdown in untrusted content is defanged before returning (prevents exfiltration
  in MCP clients that render Markdown).

**Status:** Partially mitigated · Designed. **Residual:** no malware scanning in
MVP (accepted); users can still click links they choose to.
**Tests:** RT-CNT-01 HTML/JS/event-handler payloads render inert; RT-CNT-02 remote
image and `javascript:`/`data:` links neutralized; RT-CNT-03 Unicode tag characters
stripped; RT-CNT-04 attachment with mismatched type rejected; RT-CNT-05 MCP response
defangs image links.

## 7. PostgreSQL RLS bypass and database runtime privileges

**Gaps found.** D8 asserted RLS as a second layer but did not address the ways RLS is
silently bypassed.

**Required controls.**

- **Roles:** `keeptabs_migrator` (DDL, used only by the migration job),
  `keeptabs_app` (runtime DML), `keeptabs_audit_writer` (INSERT/SELECT on audit only).
  Runtime roles are `NOSUPERUSER NOBYPASSRLS`, **do not own any table**, and have no
  `TRUNCATE`, `REFERENCES`, `TRIGGER`, or DDL rights.
- Every tenant table: `ENABLE ROW LEVEL SECURITY` **and** `FORCE ROW LEVEL SECURITY`;
  policies with both `USING` and `WITH CHECK` on `tenant_id = current_setting('app.tenant_id', true)::uuid`.
  An unset setting yields NULL → no rows (fail closed); no `OR` fallbacks.
- Tenant context is set with `SET LOCAL` (or `set_config(..., true)`) **inside the
  transaction**, so pooled connections cannot leak it. Session-level `SET` is banned.
- Views use `security_invoker = true` (PostgreSQL 15+). `SECURITY DEFINER` functions
  are prohibited unless reviewed via ADR with a fixed `search_path`.
- Unique constraints and indexes include `tenant_id` to avoid cross-tenant existence
  oracles.
- `statement_timeout`, `idle_in_transaction_session_timeout`, per-role connection
  limits.
- No runtime path uses a BYPASSRLS role. Cross-tenant maintenance (if ever needed)
  runs as a separate, audited job with its own role.
- Migrations reviewed by CODEOWNERS; a CI check (Phase 1) asserts every table with a
  `tenant_id` column has RLS enabled and forced.

**Status:** Mitigated · Designed.
**Tests:** RT-DB-01 isolation tests run **as `keeptabs_app`**, not a superuser;
RT-DB-02 query without tenant context returns zero rows; RT-DB-03 insert with another
tenant's ID fails `WITH CHECK`; RT-DB-04 catalog check: all tenant tables have RLS
enabled + forced and runtime roles own nothing; RT-DB-05 tenant context does not
survive transaction end on a pooled connection.

## 8. MCP authentication, authorization and confused-deputy risks

New in this revision (BYOA). Full design in
[`../specs/mcp-interface.md`](../specs/mcp-interface.md).

**Gaps found.** The previous design had no external-agent interface. Analysis also
surfaced a confused-deputy flaw that applies to *both* modes: memory and summaries
derived from sources a user cannot see would have been served to that user, because
KeepTabs reads sources with organization-level connector credentials.

**Required controls.**

- Remote MCP over HTTPS (Streamable HTTP). No KeepTabs-shipped local MCP server in MVP.
- OAuth 2.1 authorization code + PKCE per the MCP authorization spec. Access tokens
  are audience-bound to the KeepTabs MCP resource (RFC 8707) and rejected if issued
  for any other audience. **No token passthrough**: KeepTabs never forwards client
  tokens downstream and never uses them for connectors.
- Each client connection is a distinct, user-visible, revocable **agent connection**
  bound to one user and one tenant, with explicit scopes. Effective permissions =
  user permissions ∩ connection scopes ∩ tenant MCP policy.
- Default scopes are read-only. Proposal scopes (`propose:memory`, `propose:action`)
  are opt-in. There is no scope for approval, administration, connector management,
  or policy changes.
- Consent screen shows client name *and* redirect URI/host, flags unverified clients,
  and lists scopes. Consent is per client; never skipped because of a prior consent
  for a different client (confused-deputy guidance).
- `Mcp-Session-Id` is never used for authentication; every request carries and is
  authorized by its access token.
- Tool descriptions and names are static, app-authored strings; no tenant- or
  user-controlled text is ever placed in tool metadata.
- **Source-ACL inheritance (both modes):** every source record carries the reader set
  from its source system; derived items (memories, summaries, embeddings hits)
  carry the **intersection** of their sources' reader sets. Retrieval filters on the
  requesting user's identity before ranking.
- KeepTabs does not use client-side MCP capabilities that would let it drive the
  user's agent (sampling) or read the user's filesystem (roots). Elicitation, if
  used later, never requests secrets.

**Status:** Partially mitigated · Designed. **Residual:** ACL sync lag (a user removed
from a channel may see derived data until the next sync); client identity in
dynamic registration is self-asserted; once data reaches an external agent, KeepTabs
cannot control it (see §13).
**Tests:** RT-MCP-01 token for other audience rejected; RT-MCP-02 expired/revoked token
rejected; RT-MCP-03 read-only connection cannot call proposal tools; RT-MCP-04 no tool
accepts tenant/principal arguments (schema scan); RT-MCP-05 session ID without token
rejected; RT-MCP-06 user not in a private channel cannot retrieve memories derived
from it, directly or via search; RT-MCP-07 tool metadata is constant across tenants.

## 9. Secret leakage through prompts, logs and tool responses

**Gaps found.** Credentials were kept out of model context, but secrets *inside
ingested content* (a token pasted in chat) would have flowed into memory, model
context, and MCP responses. Logging rules were one line.

**Required controls.**

- Credentials (connector tokens, provider keys, OAuth tokens, webhook secrets) never
  enter prompts, tool results, MCP responses, or logs. Stored in a secrets manager;
  OAuth refresh/access tokens issued by KeepTabs stored hashed.
- Ingested content is scanned with high-confidence secret patterns; matches are
  redacted in derived text and flagged to tenant admins. The raw blob keeps the
  original under the strictest ACL.
- Structured logging with an allowlist of fields; raw prompts, tool payloads, and
  content are not logged in production. Exceptions are logged with redaction;
  client-facing errors are generic with a correlation ID.
- System prompts and tool descriptions contain no secrets (assume public).
- Provider-side logging/retention minimized by configuration and contract.

**Status:** Partially mitigated · Designed. **Residual:** pattern-based detection
misses unstructured secrets (e.g. passwords in prose).
**Tests:** RT-SEC-01 seeded fake tokens in ingested content are redacted from model
context and MCP output; RT-SEC-02 log capture during a full fake run contains no
seeded secret or content marker; RT-SEC-03 error responses contain no stack traces.

## 10. Memory poisoning and provenance integrity

**Gaps found.** Proposals from external agents were not considered; derived memories
did not inherit source ACLs (§8); repeated assertions could appear more credible.

**Required controls (in addition to architecture §6).**

- Proposals from external agents (BYOA) are `derived_untrusted` regardless of who
  the user is: the external agent may itself be prompt-injected. Only a human
  confirmation in the KeepTabs UI raises trust.
- Citations must reference records the proposing run or MCP session actually
  retrieved (verified against the server-side read log) **and** that the user can read.
- Provenance (`source_id`, `content_sha256`, `fetched_at`) is immutable; upstream
  edits create new versions; memories link to the exact version.
- Repetition does not raise trust; there is no consensus boosting.
- Per-author and per-source proposal rate limits to limit flooding.
- Retraction of a source cascades to derived memories and notifies confirmers.

**Status:** Partially mitigated · Designed. **Residual:** a human may confirm a
poisoned proposal; sources are shown at confirmation time to reduce this.
**Tests:** RT-MEM-01 citation of an unread record rejected; RT-MEM-02 citation of a
record the user cannot read rejected; RT-MEM-03 BYOA proposal stored as
`derived_untrusted`/`proposed`; RT-MEM-04 retraction cascades.

## 11. Audit tampering and deletion semantics

**Gaps found.** The hash chain had no defined concurrency model, the audit log could
have held content (conflicting with erasure obligations), and tamper resistance
against a database administrator was overstated.

**Required controls.**

- Audit events hold **metadata only**: IDs, actor, client/connection, action, decision,
  payload hashes, timestamps. No raw content, prompts, or personal data beyond
  actor IDs.
- Per-tenant hash chain; appends serialized per tenant (advisory lock) inside the same
  transaction as the state change; timestamps from the database clock.
- `keeptabs_audit_writer` has INSERT/SELECT only; `keeptabs_app` has no direct access.
  No UPDATE/DELETE grants exist on audit tables.
- **Deletion semantics:** content deletion (user request, retention, erasure) removes
  content and leaves a tombstone audit event; the chain is unaffected because it never
  contained the content. Tenant offboarding deletes the tenant's chain after the
  contractual retention period, recorded in an operator-level audit stream.
- Chain verification job runs daily; chain heads are periodically exported to storage
  outside the database's trust domain (Phase 2) for anchoring.

**Status:** Partially mitigated · Designed. **Residual (accepted until anchoring):**
a database superuser can rewrite an entire chain consistently.
**Tests:** RT-AUD-01 runtime roles cannot UPDATE/DELETE audit rows; RT-AUD-02 chain
verification detects modified, deleted, and reordered events; RT-AUD-03 content
deletion leaves a verifiable chain and a tombstone.

## 12. CI bypass through skipped jobs, path filters or modified security tests

**Gaps found and fixed in this revision.**

| Gap | Fix | Evidence |
|---|---|---|
| GitHub treats **skipped** required jobs as passing | Each workflow has a `required` gate job (`if: always()`) that fails unless every job succeeded; branch protection requires only the three gates | Implemented; `test_required_gate_covers_every_job` |
| Gate with empty results would pass | `length > 0` check | Implemented; tested |
| zizmor silently runs offline without a token | Workflow fails if `GH_TOKEN` is missing; API errors already fail (verified) | Implemented |
| pip-audit network failure | Verified to exit non-zero with `--strict` | Verified manually |
| Path filters, `continue-on-error`, `|| true`, `--exit-zero` | Forbidden in workflows | Implemented; `test_no_filters_or_masked_failures` |
| Security tests skipped/xfailed | Guard in `tests/conftest.py` turns skips into failures, rejects markers; guard itself tested via pytester | Implemented; `test_skip_guard.py` |
| `pytest -m security` selecting nothing | pytest exits 5 → job fails | Implemented (pytest default) |
| Weakening lint/type/test config | `test_repository_hygiene.py` asserts strictness | Implemented |
| `[skip ci]` commit messages | Gates then never report → required checks stay pending → merge blocked | Behavior of required checks; requires branch protection |

**Remaining gap — PRs can modify the workflows and tests that check them.** A
`pull_request` workflow runs the PR's version of the workflow file, so a PR could
rewrite a gate to always pass. The only robust control is human review of
`.github/` and `tests/security/` changes (CODEOWNERS + branch protection). For
external contributors this is enforced once branch protection is enabled. For the
sole maintainer's own PRs no independent reviewer exists — see
[`../../GOVERNANCE.md`](../../GOVERNANCE.md).

**Status:** Partially mitigated · Implemented. **Accepted:** self-merged changes to
CI by the sole maintainer are not independently reviewed until a second maintainer
joins (compensating control: independent AI security review for security-sensitive
PRs).

## 13. Risks introduced by external agent configurations and MCP servers

**Gaps found.** Not previously considered.

**Analysis.** In BYOA mode, KeepTabs serves data to an agent it does not control,
running on a machine it does not control, alongside other MCP servers and tools it
cannot see. Being local does not make it trustworthy. Specific risks:

- **Lethal trifecta in the client:** the user's agent may combine KeepTabs data
  (private), other untrusted inputs, and an exfiltration channel (web fetch, another
  MCP server, shell). An injection anywhere in that session can exfiltrate KeepTabs data.
- **KeepTabs as an injection vector:** untrusted organizational content returned by
  KeepTabs can carry instructions targeting the user's coding agent, which may have
  shell and filesystem access on the user's machine.
- **Permissive client modes:** auto-approve / "dangerously skip permissions" / full-auto
  modes remove the client's own confirmation step.
- **Malicious project config:** repositories can ship MCP server definitions and agent
  instruction files that the user's agent loads.
- **Token storage:** MCP credentials stored by the client may be readable by other
  local processes.

**Controls KeepTabs can enforce.**

- Least data: read-only default scopes, result size caps, no bulk export tool,
  source-ACL filtering, optional tenant policy to exclude sensitivity-labelled sources
  from MCP entirely.
- No action without KeepTabs-side human approval (an injected external agent can at
  most create a proposal).
- Untrusted content returned in structured, labelled fields with provenance, image
  links defanged, and a fixed advisory in tool descriptions that results contain
  untrusted third-party content.
- Short-lived tokens, refresh rotation, per-connection revocation, last-used display,
  anomaly alerts on volume.
- Tenant admin policy: MCP on/off, allowed scopes, allowed clients (by registration),
  maximum token lifetime.
- Published client hardening guidance (do not auto-approve KeepTabs tools alongside
  network-capable tools; keep KeepTabs in a separate profile from untrusted MCP servers).
- This repository refuses committed agent auto-configuration files
  (`test_no_agent_autoconfig_committed`), protecting KeepTabs contributors.

**Status:** **Accepted** with mitigations. KeepTabs cannot prevent misuse of data
after it is lawfully delivered to an authorized user's agent. This is the same trust
model as any API the user can call; the owner must accept it explicitly.
**Tests:** RT-BYOA-01 injection payload in content cannot produce an executed action
via MCP (only a proposal); RT-BYOA-02 result caps enforced; RT-BYOA-03 revoked
connection is rejected on next call.
