# Security Invariants

Status: **Revision 3 design contract; Slices 1–3 have a verified local subset.**
See [Slice 1](slice1-verification.md), [Slice 2](slice2-verification.md) and
[Slice 3](slice3-verification.md) for exact implemented/tested controls. The full
future MCP/information-flow mappings below remain acceptance requirements, not
claims that those deferred capabilities exist.

## INV-01 — Default deny

An operation requires an explicit server-side allow decision. Missing identity,
scope, resource, dependency, classification or policy information denies it.
Model instructions, successful login and possession of an object ID are not grants.

Future: RT-POL-01 table-driven adjacent allow/deny cases; RT-MCP-01 missing,
expired, wrong-audience or revoked credentials; RT-MCP-02 scope intersection;
RT-MCP-05 unknown client/redirect and arbitrary CIMD/DCR requests rejected without
fetching caller-selected metadata.

## INV-02 — Tenant isolation

Bind tenant and principal server-side to the authenticated connection. No tool
accepts identity overrides. Every dependency, query, mutation and audit event is
tenant-bound. Enforce application scoping and forced PostgreSQL RLS separately.

Future: RT-TEN-01 two-tenant direct/search/mutation/audit tests; RT-DB-01 runtime
role isolation and missing context; RT-DB-02 transaction/pool context reset;
RT-MCP-03 schema rejects identity overrides and unknown fields.

## INV-03 — Transitive information-flow restrictions

Claimed citations are not server-observed dependencies. A server-derived record
inherits the intersection of current dependency readers and delivery channels,
the most restrictive sensitivity and the least trust, transitively. Source
categories excluded from MCP also exclude their derivatives. Missing dependency
versions, cycles and unknown restrictions deny disclosure.

Future: RT-FLOW-01 public citation plus omitted private observed dependency;
RT-FLOW-02 multi-hop reader/sensitivity/channel inheritance; RT-FLOW-03 cycle,
missing source, empty/forged citations and unknown classification; RT-FLOW-04
MCP-excluded source cannot leak through memory, snippets or search.

## INV-04 — Current authorization

Authorize against current authoritative source state, including at final delivery.
Do not treat stored derived reader sets as authority. A source/policy change
atomically invalidates dependent authorization, or makes descendants unavailable
until recomputed. An outage never extends a stale permission indefinitely.
External permission snapshots are unsupported in the MVP; future adapters must
have an approved maximum age, with missing or expired evidence denied.

Future: RT-REV-01 revoke source membership after derivation; RT-REV-02 deactivate
user/tenant or revoke connection; RT-REV-03 retraction/deletion invalidates all
descendants; RT-REV-04 revoke between retrieval and delivery; RT-REV-05 unknown,
expired or unavailable authorization evidence denies disclosure.

## INV-05 — Untrusted AI output

AI output and client citations are data, never authority, executable code or proof
of origin. Do not execute or interpolate them into SQL/shell/HTML or use them as
identity, URL or path authority. External agents are untrusted regardless of their
location, client metadata or permission mode. KeepTabs does not run agents/models.

Future: RT-DATA-01 hostile input/schema/SQL/HTML cases; RT-DATA-02 inert links and
images, size and rate limits; RT-MEM-01 arbitrary BYOA text/citations remain
untrusted and author-private; RT-MCP-04 static tool metadata/no execution tools.
Existing: test_nested_and_local_agent_config_rejected and
test_additional_agent_config_paths_rejected guard known configuration paths, not
arbitrary repository execution safety. Future RT-CLIENT-01 verifies the actual
fixed-registration flow for each advertised pinned client/version, including
scope denials, refresh and revocation. Registration restrictions in RT-MCP-05
also map to INV-05.

## INV-06 — Explicit disclosure

Externally submitted information is private by default. Broader publication needs
separate authority for the exact content version, audience, channel and every
dependency restriction. Confirmation of wording never implies authority to share.
Unknown provenance or stale authorization cannot be bypassed by confirmation;
unverifiable BYOA submissions cannot be published more widely in the initial MVP.
MCP has no publication, ACL-change, approval or administration capability.
A browser session identifies a principal; it does not prove human presence.

Future: RT-DISC-01 private default and absent MCP publication capability;
RT-DISC-02 unauthorized audience/channel expansion rejected; RT-DISC-03 changed
content, policy or dependency versions require a fresh decision; RT-DISC-04
unverifiable provenance cannot become shared through confirmation.

## INV-07 — Attributable mutations and auditability

Record the authenticated actor/connection, tenant, operation, content/dependency
versions and decision in the same database transaction as each mutation. Audit
contains metadata, not raw content, tokens or credentials. Runtime mutation roles
cannot update/delete audit history. Database-administrator tampering remains a
documented residual; external anchoring and hash chaining are deferred.

Future: RT-AUD-01 mutation/audit atomic rollback; RT-AUD-02 actual runtime grants;
RT-AUD-03 deletion tombstones without retained raw content; RT-SEC-01 seeded fake
secrets absent from output/errors/logs/audit.

## INV-08 — Fail-closed security verification

Mandatory checks must run, and failure/skip/cancellation/empty results must not
be interpreted as success. Analysis completion is distinct from clean security
results. Repository tests cannot establish their own integrity against a PR that
rewrites them, nor verify remote GitHub settings. Review and platform evidence
are separate acceptance requirements.

Existing: test_required_gate_behavior; test_check_names_are_unique_across_workflows;
test_mandatory_steps_use_approved_execution_context;
test_mutation_shell_execution_bypass_rejected;
test_gate_runner_uses_script_file_and_approved_bash_options;
test_mutation_execution_environment_rejected;
test_gate_runner_ignores_inherited_shell_execution_overrides;
test_gate_runner_uses_declared_inherited_environment;
test_mutation_conditional_security_steps_rejected;
test_mutation_always_successful_gate_rejected;
test_mutation_duplicate_required_name_rejected;
test_mutation_duplicate_name_across_workflows_rejected;
test_collection_skip_in_security_module_fails; test_security_deselection_fails;
test_collection_exclusion_options_fail; test_empty_security_selection_fails.

Pending external verification: enforced PR/status protections and CodeQL
vulnerability-result thresholds, per [repository-enforcement.md](repository-enforcement.md).
See [regression-testing.md](regression-testing.md) for test scope and limitations.

## Slice 4 implemented/verified mapping

The normative requirements above are unchanged. Local synthetic-data evidence
adds `test_mcp_tokens` / `test_mcp_oidc` (live AS code/PKCE, refresh/revocation and
strict token validation), `test_mcp_protocol` (six tools, scope/credential/schema
boundaries, bounded output, final delivery and denied metadata audit),
`test_mcp_isolation` (real PostgreSQL exact grants, current policy and pool context),
`test_mcp_proposals` (separate private intake, browser CAS acceptance, privileges,
atomic audit/purge) and `test_mcp_concurrency` (real lock ordering and slow-final-AS
revocation). `test_mcp_browser` covers browser CSRF/ownership and bearer rejection;
`test_mcp_transport` preserves browser OIDC wire bounds after the SDK's HTTPX2
addition. `web/tests/agents.spec.ts` covers safe rendering, exact/stale grants,
acceptance and logout privacy. See [Slice 4 evidence](slice4-verification.md) for
native client results and the distinction between execution, static review and
remaining deployment restrictions. No wider publication or shared derivatives
are implemented; unknown BYOA provenance remains private.
