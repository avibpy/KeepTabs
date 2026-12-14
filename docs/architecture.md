# KeepTabs Architecture

Status: **Proposed (Phase 0, revision 2)**. Nothing here is implemented yet. Changes
to this document after acceptance go through an ADR in `docs/adr/`.

Revision 2 adds the Bring-Your-Own-Agent (BYOA) integration mode as the MVP
priority, source-ACL inheritance, and detailed control requirements from the
[Phase 0 security review](security/phase0-security-review.md).

## 1. Purpose and scope

KeepTabs is an AI-assisted organizational coordination and memory platform. It
ingests organizational activity (messages, documents, tickets, meetings), keeps
a durable, attributable memory of decisions, commitments and ownership, answers
questions about it, and proposes coordination actions (reminders, follow-ups,
ticket updates).

Large language models are **interchangeable reasoning engines** that KeepTabs never
trusts with state, permissions, memory, or the ability to act. They reach KeepTabs
in one of two ways (§3).

## 2. Core principle

> **The agent proposes. KeepTabs decides, records, and executes.**

Every consequential operation passes through deterministic KeepTabs code that an
agent cannot influence except by producing a *request*, which is validated,
authorized, and (when sensitive) approved by a human before it has any effect.
This holds identically whether the agent is the user's own Claude Code/Codex or an
agent KeepTabs runs itself.

Consequences:

1. Authorization is computed from server-side identity, never from agent output.
2. Agent output, tool results, and ingested content are **data**, never
   instructions to KeepTabs.
3. Tools exposed to agents are narrow, typed, tenant-bound capabilities, not
   general-purpose primitives (no shell, filesystem, SQL, or arbitrary HTTP).
4. Every state change is recorded with who/what caused it and from which inputs.
5. Derived information is never more visible than the sources it came from (§7).

## 3. Integration modes

| | **Mode A — External agents (BYOA)** | **Mode B — Managed agents** |
|---|---|---|
| Priority | **MVP** | Optional, after MVP |
| Who runs the model | The user's own Claude Code, Codex, or other MCP client, on the user's subscription or key | KeepTabs, in an isolated sandbox |
| Who pays for tokens | The user | The organization (API keys) |
| Interface | Remote MCP server, OAuth 2.1 ([spec](specs/mcp-interface.md)) | Provider adapters ([spec](specs/agent-provider-interface.md)) |
| Agent identity | *Agent connection*: one user + one client + scopes | *Run*: one requesting principal + capability grant |
| Trust in the agent | None. Local ≠ trusted | None. The sandbox is assumed compromisable |
| Who starts work | Always the user, from their agent | A user request or a schedule owned by a named user |
| Enforcement | Tool Gateway + Policy Engine | Same Tool Gateway + Policy Engine |

Provider policy constraints that shape both modes (verified, see
[provider-policies.md](security/provider-policies.md)):

- KeepTabs never collects, stores, or relays claude.ai or ChatGPT credentials.
- KeepTabs never launches or schedules a user's subscription-backed agent; in Mode A
  it only answers requests.
- Mode B uses organization-owned API keys only.

## 4. Components

```
  Users (browser) ──TB1──► Web/API ─────────────┐
                                                │
  User's agent (Claude Code / Codex / other)    │
   on user's machine, with other tools/MCPs     │
        │  ▲                                    ▼
        │  │ TB10: results flow into an    ┌──────────────────────────── Trust zone: CORE ───────────────────────────┐
        │  │ environment we don't control  │ Identity & OAuth AS   Policy Engine (deny-by-default)   Audit (append)   │
        ▼  │                               │        │                    ▲      ▲                         ▲         │
   ──TB9──► MCP endpoint ─────────────────►│        ▼                    │      │                         │         │
                                           │  Orchestrator ──► TOOL GATEWAY ──► Domain services (Memory, Tasks,       │
                                           │    (Mode B)          │              Sources w/ ACLs) ──► PostgreSQL+RLS  │
                                           │        │       Approval Service ──► Action Executor ──TB5──► External    │
                                           │        │       (human, UI only)     (connector creds)        systems     │
                                           └────────┼──────────────────────────────────────────────────────────────────┘
                                                    │ TB3 (run-scoped token, RPC only)
                                           ┌────────▼────── Trust zone: AGENT SANDBOX (Mode B) ──────┐
                                           │ Provider adapter (Claude Agent SDK | Codex | OpenAI API) │──TB4──► LLM API
                                           │ no DB, no connector creds, no shell, egress allowlist    │
                                           └──────────────────────────────────────────────────────────┘
  External sources ──TB2──► Webhooks / Ingestion ──► Sources store (UNTRUSTED content + provenance + source ACL)
```

| Component | Responsibility | Holds secrets? | Talks to |
|---|---|---|---|
| **Web/API** | Browser sessions via tenant IdP (OIDC), CSRF, input validation, rate limits, approval UI | Session signing key | Core services |
| **Identity & OAuth AS** | Issues audience-bound MCP access tokens; manages agent connections and consent | Token signing keys | IdP, database |
| **MCP endpoint** | Remote Streamable HTTP MCP server; authenticates tokens; forwards tool calls to the Tool Gateway; shapes results | No | Tool Gateway |
| **Policy Engine** | Pure function `authorize(principal, actor, action, resource, context) -> Decision`. Deny unless an explicit rule allows | No | Nothing (pure) |
| **Orchestrator** (Mode B) | Starts runs, assembles context with provenance labels, issues run-scoped grants, enforces budgets | No | Agent sandbox, Tool Gateway |
| **Tool Gateway** | **Single enforcement point for both modes.** Schema validation, binds tenant/principal server-side, calls Policy Engine per call, classifies side effects, filters results (ACL, secrets, size), records provenance | No | Domain services, Approval Service |
| **Domain services** | Memory, tasks/commitments, sources. Tenant-scoped repositories only | DB credentials (runtime role) | Database |
| **Approval Service** | Approval state machine; binds approvals to exact payload hash; human UI sessions only | No | Users (via Web), Executor |
| **Action Executor** | Executes approved actions; the **only** component holding write-capable connector credentials | Connector credentials | External systems (egress allowlist) |
| **Webhooks / Ingestion** | Verify webhook signatures; fetch and normalize content; attach provenance and source ACLs; never interpret content | Read-only connector credentials, webhook secrets | External sources (egress allowlist) |
| **Agent sandbox** (Mode B) | One provider session per run; translates provider events to the interface | Provider API key only (target: none) | LLM provider, Tool Gateway |
| **Audit Log** | Append-only, per-tenant hash-chained metadata (no content) | No | Database (insert-only role) |

## 5. Trust boundaries

| ID | Boundary | What crosses it | Primary controls |
|---|---|---|---|
| TB1 | Internet ↔ Web/API | Browser requests | OIDC, CSRF protection, CSP, rate limiting |
| TB2 | External sources ↔ Ingestion/Webhooks | Third-party content — **assumed hostile** | Signature verification, replay protection, provenance, size limits, content normalization, stored as data |
| TB3 | Core ↔ Agent sandbox (Mode B) | Context in; tool-call requests and text out | Run-scoped token, schema validation, per-call policy check, taint tracking, budgets |
| TB4 | Agent sandbox ↔ LLM provider (Mode B) | Tenant data leaves our infrastructure | Data minimization, retention terms, per-tenant provider opt-in, egress allowlist |
| TB5 | Executor ↔ External systems | Side-effecting actions with org credentials | Human approval, payload-hash binding, execution-time re-authorization, idempotency keys, least-privilege connector scopes |
| TB6 | Tenant ↔ Tenant | Shared infrastructure | Server-bound tenant, tenant-scoped repositories, forced RLS under a non-owner runtime role, per-tenant retrieval |
| TB7 | Contributors / CI ↔ Repository | Code, dependencies, workflows | Required gate checks, CODEOWNERS, pinned actions, lockfiles, secret scanning, SAST |
| TB8 | Operators ↔ Production | Administrative access | SSO + MFA, just-in-time access, audited break-glass (Phase 2+) |
| TB9 | **User's agent → MCP endpoint** (Mode A) | Tool calls from an untrusted client | OAuth 2.1 + PKCE, audience-bound short-lived tokens, per-connection scopes, per-call authorization, rate limits, no approval capability |
| TB10 | **MCP endpoint → user's agent** (Mode A) | Organizational data into an environment KeepTabs cannot see or control | Least-data responses, source-ACL filtering, secret redaction, untrusted-content labelling, result caps, tenant MCP policy. Residual risk accepted (security review §13) |

## 6. Request lifecycles

### 6.1 Mode A — external agent tool call

1. User connects their agent via OAuth; consent creates an **agent connection**
   (user, tenant, client, scopes).
2. Agent calls a tool. MCP endpoint validates the token (audience, expiry,
   revocation) and connection status.
3. Tool Gateway validates arguments, binds tenant and user from the connection, and
   calls `authorize()` with **principal = user, actor = connection**.
4. Reads are filtered by source ACLs, secret redaction, and size caps; untrusted text
   is returned only in labelled fields. Proposals are stored as `proposed`;
   `propose_action` creates an approval request.
5. Audit event records user, connection, tool, decision, and returned record IDs.

### 6.2 Mode B — managed run

1. A principal (or a schedule owned by one) requests a run.
2. Orchestrator computes the **capability grant** =
   `principal permissions ∩ tenant policy ∩ task template allowlist`, stored
   server-side behind a short-lived run token.
3. Context items are wrapped with provenance; any untrusted item marks the run
   **tainted**.
4. The adapter runs the provider with no native tools; only grant tools, proxied to
   the Tool Gateway, which re-evaluates the grant on every call.
5. Tool results are untrusted and taint the run.

### 6.3 Side-effect classes (both modes)

- `read` — execute, return filtered result.
- `internal_write` — stored as a **proposal**, never authoritative until confirmed.
- `external_action` — always an approval request. Never auto-executed in the MVP.
  Any future auto-execution requires an ADR, tenant opt-in, an untainted Mode B run,
  and is never available to Mode A connections.

### 6.4 Approval and execution

Specified in security review §1–2. In short: immutable canonical payload; approval
bound to payload hash, tenant, requester, approver, connector, policy version and
expiry; single use by compare-and-set; automatic revocation on permission change;
re-authorization of requester and approver at execution; `outcome_unknown` instead of
blind retries; approvals only through a human UI session — never a tool, MCP scope,
or API token.

## 7. Source ACLs and derived data

KeepTabs reads sources with organization-level connector credentials, so it can see
more than any single user. Without care it would act as a confused deputy.

- Every source record stores its **reader set** from the source system (e.g. channel
  membership, document sharing), refreshed on a schedule and on membership webhooks.
- Every derived item (memory, summary, embedding hit, commitment) stores the
  **intersection** of its sources' reader sets.
- Retrieval filters by the requesting user *before* ranking, in both modes, and in
  Mode B the run's grant can only include items the requesting principal can read.
- Public-to-tenant sources may be marked readable by all tenant members by policy.
- Residual: ACL sync lag (security review §8).

## 8. Memory model and poisoning resistance

- Memory item fields: `tenant_id`, `content`, `sources[]` (versioned record IDs),
  `reader_set`, `trust` (`verified` | `user_asserted` | `derived_untrusted`),
  `status` (`proposed` | `active` | `retracted`), `created_by` (user, connection, or
  run), timestamps, audit lineage.
- Agents in either mode can only **propose**. Citations must reference records the
  proposing run or MCP connection actually retrieved (server-side read log) and the
  user can read.
- Trust of a derived memory = minimum trust of its sources. Proposals from external
  agents are `derived_untrusted` regardless of the user, because the agent may be
  injected. Only human confirmation in the KeepTabs UI raises trust.
- Repetition never raises trust. Proposal rate limits per author and source.
- Retracting or deleting a source cascades to derived memories.
- No cross-tenant or global memory; no training or fine-tuning on tenant data.

## 9. Provider isolation (Mode B)

Both the Claude Agent SDK and Codex are agent harnesses with built-in shell, file,
and web tools. KeepTabs uses none of them. Adapters disable built-ins, load no
ambient configuration, run in an empty per-run directory with a scrubbed
environment inside a container (non-root, read-only root FS, egress allowlist), and
refuse to start if a guarantee cannot be enforced. Details and Codex-specific
hardening: [agent-provider-interface.md](specs/agent-provider-interface.md) §3–4, §7.

## 10. Content and output handling

Untrusted content is normalized (NFC, invisible-character stripping), rendered with
raw HTML disabled, no remote images, restricted link schemes and visible
destinations, under a strict CSP. Attachments are served only from a separate
cookieless origin as downloads. Agent output is data: validated against schemas,
never interpolated into SQL, shell, HTML, paths, or URLs. Details: security review §6.

## 11. Data layer

PostgreSQL with application-level tenant scoping **and** forced Row-Level Security.
Runtime roles are non-owner, `NOBYPASSRLS`, with tenant context set per transaction
(`SET LOCAL`). Migration runs under a separate role. Embeddings in `pgvector`, in the
same database under the same RLS. Details: security review §7.

## 12. Audit and deletion

Append-only per-tenant hash chain of **metadata only**, written in the same
transaction as each state change by an insert-only role. Content deletion leaves
tombstones without breaking the chain. External anchoring of chain heads is a
Phase 2 item; until then a database superuser can rewrite history undetected
(accepted). Details: security review §11.

## 13. Technology choices

| Area | Choice | Rationale |
|---|---|---|
| Language | Python 3.12+ | First-class Claude Agent SDK, OpenAI SDKs, MCP SDK; mypy strict |
| Packaging | `uv` with committed `uv.lock` | Reproducible, hash-verified installs |
| Lint/format | `ruff` (incl. bandit rules) | One tool for lint, format, basic SAST |
| Types / tests | `mypy --strict`, `pytest` | Standard, strict |
| Database (Phase 1) | PostgreSQL 15+ (for `security_invoker` views) + RLS, `pgvector` | One datastore; tenant isolation enforced in the DB too |
| Authorization | In-process policy module | Simple, testable; revisit Cedar/OPA if policies outgrow code |
| Web framework, MCP SDK, OAuth library | Deferred to Phase 1 ADRs | Each is a security-relevant dependency needing review |
| License | Apache-2.0 | Owner decision |

## 14. Key decisions and trade-offs

| # | Decision | Trade-off accepted |
|---|---|---|
| D1 | Agents are stateless reasoning engines; KeepTabs owns state, auth, memory, execution | More application code; no provider-hosted memory or tools |
| D2 | Provider built-in tools disabled in Mode B; only gateway-proxied tools | Every capability must be built explicitly |
| D3 | Mode B runs in a sandbox with no DB access or connector credentials | Extra hop and deployment complexity |
| D4 | No tool or MCP argument carries tenant or principal identifiers | Less flexible tools; removes a class of IDOR/cross-tenant bugs |
| D5 | All external actions require human approval in the MVP; Mode A never auto-executes | Slower workflows; strong injection containment |
| D6 | Approvals bound to canonical payload hash, single-use via CAS, revalidated at execution | More state-machine code; prevents replay, races, and approve-one-execute-another |
| D7 | Agents only propose memories; trust inherits from sources; BYOA proposals untrusted | Memory grows slower; needs review UX |
| D8 | PostgreSQL with app scoping **and** forced RLS under non-owner roles | Migration/testing overhead |
| D9 | Append-only, metadata-only audit hash chain (not event sourcing) | Weaker than external WORM log until anchoring |
| D10 | Policy engine in code | Policy changes need code review |
| D11 | Python + uv + ruff + mypy + pytest; minimal dependencies | Some analysis delegated to CodeQL |
| D12 | **BYOA via remote MCP is the MVP integration mode** | KeepTabs cannot see or control the client environment (TB10, accepted) |
| D13 | MCP auth is OAuth 2.1 + PKCE with audience-bound short-lived tokens; no PATs in MVP | Clients without OAuth support are unsupported |
| D14 | Approvals only in the KeepTabs UI, never via MCP or API tokens | External agents cannot complete workflows end-to-end |
| D15 | Derived data inherits the intersection of source reader sets | ACL sync machinery; some useful cross-source memories become narrowly visible |
| D16 | Codex supported in Mode B with mandatory container and fail-closed shell disable | Larger attack surface than a plain API adapter |
| D17 | Each CI workflow has one fail-closed gate job; branch protection requires only gates | Gate logic must be kept in sync with jobs (enforced by tests) |

## 15. Explicitly out of scope for Phase 0

Web UI, MCP server, connectors, database schema, authentication implementation,
provider adapters, deployment infrastructure. They are designed here only to the
extent needed to fix security invariants.
