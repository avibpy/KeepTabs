# KeepTabs Architecture

Status: **Restricted BYOA architecture frozen — revision 3; Phase 1 authorized.**
Slice 1 implements browser authentication and private workspace isolation; see
[verification](security/slice1-verification.md) for its exact tested scope. The owner
closed Phase 0 on 2026-12-14 and
accepted the enforcement evidence in PR #1 and its documented push-protection
bypass limitation, subject to reviewing bypass alerts. The
[Phase 1 plan](phase1-plan.md) implements the private browser workspace first;
MCP implementation requires separate authorization. The design below stays binding.

## 1. Product and scope

KeepTabs is a persistent coordination and memory layer for agents users already
run. It accepts narrow authenticated requests, stores attributable information,
and returns only information authorized for the requester and delivery channel.
KeepTabs does not invoke Claude, Codex or any model, require provider API keys,
or manage users' agent processes.

The MVP design includes remote MCP, established authentication infrastructure,
private text submissions and permission-filtered record retrieval. Tool names
and interfaces remain proposals until implemented and compatibility-tested.
There is no organization-wide ingestion or authoritative import of external ACLs.

Explicitly deferred: managed execution and provider adapters; autonomous external
actions; consequential approval and dispatch infrastructure; organization-wide
connector ingestion; complex attachments; automated URL retrieval; vector search;
response caching; and external audit anchoring. No deferred capability is
implemented, enabled or supported by this revision.

## 2. Enforcement and components

The [security invariants](security/invariants.md) are the normative contract.
The agent requests; deterministic server code authorizes, records and responds.

```
User's external agent -- HTTPS/OAuth --> MCP endpoint --+
                                                      |
User's browser -------- established login --> Web/API -+--> authorization
                                                            |
                                                      records + audit
                                                            |
                                                       PostgreSQL
```

These are modules in one application, not separate services. Use an established
OIDC/OAuth implementation for authentication and token lifecycle, selected by ADR
before implementation. Do not implement OAuth cryptography or an agent runtime.

| Component | Responsibility |
|---|---|
| MCP endpoint / Web API | Validate requests and credentials; bind tenant, principal and connection server-side |
| Authorization module | Default deny; current permissions, token scopes, connection limits, dependency restrictions and delivery channel |
| Record module | Private submissions, immutable content versions, server-observed dependencies and untrusted claimed citations |
| Database | Tenant-scoped repositories, forced RLS under non-owner runtime roles, atomic mutation/audit transactions |
| Audit | Append-only metadata: actor, connection, operation, versions, decision and disclosure audience; no raw content or credentials |

Only the application has database access. External agents have no DB, shell,
filesystem, raw SQL, arbitrary HTTP or administration capability through KeepTabs.
There is no executor, orchestrator, provider sandbox, connector credential store,
queue, vector database or response cache in the MVP.

## 3. Trust boundaries

| Boundary | Risk | Required control (designed, not implemented) |
|---|---|---|
| External client -> application | Injected or malicious requests; stolen tokens | OAuth audience/scope/expiry/connection checks; server-bound identity; per-request authorization and limits |
| Application -> external client | Confidential data or injection leaves KeepTabs | Current source authorization, inherited channel restrictions, least data, size caps, inert labelled text |
| Browser -> application | Session misuse, CSRF, unauthorized disclosure | Established login, CSRF defense, resource authorization; a session identifies a principal, not human presence |
| Tenant -> tenant | Shared storage leaks or mutates another tenant | App scoping plus forced RLS; real-runtime-role tests |
| Contributors -> repository | Malicious configuration, dependencies, weakened CI | Inert review procedure, pinned artifacts, semantic/mutation tests and separately verified GitHub protections |

KeepTabs cannot control an authorized external agent after delivery. Labels and
redaction reduce risk but cannot prevent prompt injection or guarantee secrecy.
Tenant MCP access is disabled by default. Publication and client allowlisting do
not attest client software or prove physical human presence.

## 4. Record provenance and information flow

Keep three concepts separate:

- **Claimed citations:** untrusted assertions from a client, including external
  URLs. Never fetched, treated as complete, or used to grant access or raise trust.
- **Observed dependencies:** immutable record-version IDs whose content KeepTabs
  itself used or supplied during a bounded operation. Persisted server-side.
- **Submission provenance:** the authenticated submitting principal/connection,
  content version and time. This proves attribution of submission, not truth or
  the origin/completeness of the submitted text.

External submissions are untrusted, author-private records. Missing server-bound
ownership or classification rejects intake. An external citation is not an
authoritative external source record. The MVP cannot verify what else an agent
read and makes no claim to enforce upstream permissions on arbitrary pasted text.

For any server-derived item, inherit the intersection of current reader sets and
allowed delivery channels, the most restrictive sensitivity, and the least trust
of **all transitive observed dependencies**, including dependencies omitted from
model citations. Cycles, missing versions, unknown restrictions or invalid
provenance deny disclosure. A private-submission restriction is never removed
because its claimed citations happen to be public.

No cross-tenant dependencies or global memory. Repetition never increases trust.
A read-log entry proves delivery of a record; it proves neither semantic support
nor complete attribution.

## 5. Current authorization and revocation

MVP authoritative sources are KeepTabs records; authorization is evaluated against
current database state for every read, search result, snippet and mutation.
Persist dependency edges, not independently authoritative copied reader sets.

Permission changes, tenant/user deactivation, connection revocation, policy changes
and source deletion/retraction affect dependent records before the next
authorization decision. Perform the source change and descendant invalidation
atomically, or mark affected descendants unavailable in that transaction until
recomputed. Traverse the complete dependency graph at read time or validate
current dependency versions; do not serve a stale snapshot during recomputation.

Recheck authorization at the response delivery boundary after expensive work.
Revocation cannot recall bytes already delivered; define the response's
authorization point and test revocation between retrieval and delivery.

External authorization snapshots cannot authorize MVP reads. Any future connector
must define an approved maximum age and failure policy before enabling it;
missing/expired snapshots deny disclosure. No unbounded "ACL sync lag" acceptance.

Future caches, vectors, notifications and queued results must satisfy these same
rules. They are deferred, not exemptions. Prefer content-free notification links
if notifications are later added.

## 6. Explicit disclosure

Broader publication requires a separate authorized decision bound to the exact
record version/hash, target audience, channel, restrictions and current dependency
versions. Owning a proposal or confirming its wording is not authority to
declassify its dependencies. Preserve an attributable disclosure audit event.

No MCP tool may publish, expand reader sets or change sensitivity/channel policy.
Unknown provenance or stale authorization cannot be overridden by a normal
confirmation. Unverifiable BYOA material remains private in the initial MVP;
wider publication is disabled until a separately reviewed disclosure policy can
establish the required authority. No dedicated approval/dispatch service is built.

An authenticated browser session is not evidence that a human is present. No
MVP security claim depends on detecting a human rather than browser automation.
A future consequential approval flow requires its own threat model and appropriate
fresh user-presence controls.

## 7. Data and content

Use PostgreSQL with tenant-scoped repositories and forced RLS. Runtime roles are
non-owner, `NOSUPERUSER NOBYPASSRLS`; tenant context is transaction-local.
Migration authority is separate. Test policies as the real runtime role, including
missing tenant context, cross-tenant writes and pooled-connection reuse.

Store immutable text versions and dependency edges. Treat all external and
AI-written text as untrusted. Reject unknown schema fields; return generic errors.
Render inert text/Markdown without raw HTML or remote images, restrict link
schemes, and never fetch links or attachments. Scan high-confidence secret
patterns without claiming complete secret detection.

Use ordinary database search initially; embeddings and response caches are deferred.
Audit metadata is appended in the mutation transaction using restricted privileges.
No hash-chain or external-anchoring guarantee is claimed. A database administrator
can alter records and audit history; that residual risk remains explicit.

## 8. Decisions

[ADR 0001](adr/0001-revision-3-scope.md) supersedes revision 2 decisions D1-D17
where they imply active managed execution, approval/execution infrastructure,
organization ingestion, vector retrieval or hash chaining. Future work requires
a new ADR and applicable invariant tests, not activation of previously "supported"
adapters. See the [remediation register](security/phase0-security-review.md).
