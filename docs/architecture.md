# KeepTabs Architecture

Status: **Proposed (Phase 0)**. Nothing here is implemented yet. Changes to this
document after acceptance go through an ADR in `docs/adr/`.

## 1. Purpose and scope

KeepTabs is an AI-assisted organizational coordination and memory platform. It
ingests organizational activity (messages, documents, tickets, meetings), keeps
a durable, attributable memory of decisions, commitments and ownership, answers
questions about it, and proposes coordination actions (reminders, follow-ups,
ticket updates).

Large language models are used as **interchangeable reasoning engines**. Claude
(via the Claude Agent SDK) and OpenAI (via Codex or the OpenAI API) are both
supported behind one provider interface. The models never own state,
permissions, memory, or the ability to act.

## 2. Core principle

> **The model proposes. The application decides, records, and executes.**

Every consequential operation passes through deterministic application code
that the model cannot influence except by producing a *request*, which is
validated, authorized, and (when sensitive) approved by a human before it has
any effect.

Consequences:

1. Authorization is computed from server-side identity, never from model output.
2. Model output, tool results, and ingested content are **data**, never
   instructions to the application.
3. Tools exposed to models are narrow, typed, tenant-bound capabilities, not
   general-purpose primitives (no shell, filesystem, SQL, or arbitrary HTTP).
4. Every state change is recorded with who/what caused it and from which inputs.

## 3. Components

```
                         ┌──────────────────────────────── Trust zone: CORE ───────────────────────────────┐
  Users ──TB1──► API ───►│  Identity & Session   Policy Engine (deny-by-default)   Audit Log (append-only) │
                         │         │                    ▲   ▲                              ▲              │
                         │         ▼                    │   │                              │              │
                         │   Orchestrator ──► Tool Gateway ──► Domain services (Memory, Tasks, Sources)   │
                         │         │                    │                                                 │
                         │         │              Approval Service ──► Action Executor ──TB5──► External  │
                         │         │                                      (holds connector    systems     │
                         │         │                                       credentials)                   │
                         └─────────┼──────────────────────────────────────────────────────────────────────┘
                                   │ TB3 (run-scoped token, RPC only)
                         ┌─────────▼──────── Trust zone: AGENT SANDBOX ────────┐
                         │  Provider Adapter (Claude Agent SDK | OpenAI/Codex) │──TB4──► LLM provider API
                         │  no DB, no secrets, no shell, egress allowlist      │
                         └─────────────────────────────────────────────────────┘
  External sources ──TB2──► Ingestion workers ──► Sources store (content labeled UNTRUSTED + provenance)
```

| Component | Responsibility | Holds secrets? | Talks to |
|---|---|---|---|
| **API** | AuthN (OIDC), session, input validation, rate limits | Session signing key | Core services |
| **Policy Engine** | Pure function `authorize(principal, action, resource, context) -> Decision`. Deny unless an explicit rule allows. | No | Nothing (pure) |
| **Orchestrator** | Starts agent runs, assembles context with provenance labels, issues run-scoped capability grants, enforces budgets | No | Agent sandbox, Tool Gateway |
| **Tool Gateway** | Single entry point for all model-initiated operations. Validates arguments against schema, binds tenant/principal from the run grant, calls Policy Engine, classifies side effects, records provenance | No | Domain services, Approval Service |
| **Domain services** | Memory, tasks/commitments, sources. Tenant-scoped repositories only | DB credentials (least privilege role) | Database |
| **Approval Service** | Creates approval requests for sensitive actions; binds approvals to an exact payload hash; single-use, expiring | No | Users (via API), Executor |
| **Action Executor** | Executes approved actions against external systems. The **only** component holding connector credentials | Connector credentials (from secrets manager) | External systems |
| **Ingestion workers** | Fetch content from connected sources; normalize; attach provenance; never interpret content as instructions | Read-only connector credentials | External sources, Sources store |
| **Agent sandbox / Provider Adapter** | Runs one provider SDK session per agent run. Translates provider events to the provider-independent interface | Provider API key only (target state: none — injected by egress proxy) | LLM provider, Tool Gateway (RPC) |
| **Audit Log** | Append-only, hash-chained record of state changes and agent decisions | No | Database (insert-only role) |

## 4. Trust boundaries

| ID | Boundary | What crosses it | Primary controls |
|---|---|---|---|
| TB1 | Internet ↔ API | User requests | OIDC, CSRF protection, input validation, rate limiting, security headers |
| TB2 | External sources ↔ Ingestion | Third-party content (emails, docs, chat) — **assumed hostile** | Provenance labels, size limits, content-type allowlist, no execution or rendering of active content, stored as data |
| TB3 | Core ↔ Agent sandbox | Context in; tool-call requests and text out | Run-scoped capability token, schema validation, policy check per call, taint tracking, budgets. Sandbox treated as potentially compromised |
| TB4 | Agent sandbox ↔ LLM provider | Tenant data leaves our infrastructure | Data minimization, provider zero/limited-retention agreements, per-tenant provider opt-in, egress allowlist |
| TB5 | Executor ↔ External systems | Side-effecting actions using org credentials | Human approval for sensitive actions, payload-hash binding, idempotency keys, per-connector least-privilege scopes |
| TB6 | Tenant ↔ Tenant | Shared infrastructure | Tenant ID bound server-side, tenant-scoped repositories, PostgreSQL Row-Level Security as a second layer, per-tenant memory and retrieval indexes |
| TB7 | Contributors / CI ↔ Repository | Code and dependencies | Branch protection, CODEOWNERS, pinned actions, lockfiles, secret scanning, SAST, dependency review |
| TB8 | Operators ↔ Production | Administrative access | SSO + MFA, just-in-time access, audited break-glass (Phase 2+) |

## 5. Agent run lifecycle

1. **Request.** An authenticated principal (or a scheduled job owned by one)
   asks for an agent run.
2. **Grant.** The Orchestrator computes a *capability grant*: the set of tools
   and resources for this run =
   `principal permissions ∩ tenant policy ∩ task template allowlist`.
   The grant is stored server-side and referenced by an opaque, short-lived,
   run-scoped token.
3. **Context assembly.** Retrieved records are wrapped with provenance
   (`source`, `author`, `fetched_at`, `content_hash`, `trust`). Untrusted
   content is delimited and labeled as data. If any untrusted item is
   included, the run is marked **tainted**.
4. **Model loop.** The adapter runs the provider session. The provider has
   *no native tools enabled*. The only tools are those in the grant, proxied
   to the Tool Gateway.
5. **Tool call.** Gateway: authenticate run token → validate schema → bind
   tenant/principal from grant (tool arguments never contain tenant or
   principal IDs) → `authorize()` → classify side effect:
   - `read` → execute, return result (labeled with provenance; results are
     themselves untrusted content and taint the run).
   - `internal_write` (e.g. propose a memory, draft a task) → stored as
     **proposed**, not authoritative, until confirmed per policy.
   - `external_action` (send message, update ticket, invite user) → always
     creates an approval request. Never auto-executed in Phase 1. Later
     phases may allow narrowly scoped auto-execution **only for untainted
     runs** and only per explicit tenant policy.
6. **Approval.** A human with permission to perform the action reviews a
   deterministic rendering of the exact payload (not a model-written summary)
   and approves or rejects. Approval is bound to `sha256(canonical payload)`,
   the approver, and an expiry; it is single-use.
7. **Execution.** The Executor re-verifies the approval and payload hash,
   re-checks authorization at execution time, executes with an idempotency key,
   and records the result.
8. **Audit.** Every step emits an audit event linked by `run_id`.

## 6. Memory model and poisoning resistance

- Every memory item has: `tenant_id`, `content`, `sources[]` (record IDs),
  `trust` (`verified` | `user_asserted` | `derived_untrusted`), `status`
  (`proposed` | `active` | `retracted`), `created_by` (principal or run),
  timestamps, and a lineage pointer to the audit event that created it.
- Agents can only **propose** memories. Proposals must cite source records the
  run actually read (verified server-side against the run's tool-call log).
- Trust of a derived memory = the *minimum* trust of its sources. Content from
  external sources is `derived_untrusted` until a human confirms it.
- Retrieval always returns trust and provenance alongside content; the UI
  displays them. High-impact workflows can restrict retrieval to `verified`.
- Retracting or deleting a source cascades to memories derived from it.
- There is no cross-tenant memory, no global memory, and no training or
  fine-tuning on tenant data.

## 7. Provider isolation

The Claude Agent SDK and Codex are agent harnesses with powerful **built-in**
tools (shell, file edit, web fetch). KeepTabs uses none of them. Each adapter
must:

- Disable every built-in tool and expose only gateway-proxied tools.
- Prevent loading of ambient configuration (project/user settings files,
  instruction files, MCP server configs, plugins) from the host.
- Run in an empty, ephemeral working directory with a scrubbed environment.
- Declare which guarantees it can provide; **refuse to start** if a required
  guarantee (e.g. "no native shell") cannot be enforced for the installed SDK
  version.
- Pass the provider conformance suite (see `docs/specs/agent-provider-interface.md`).

Defense in depth: the sandbox process runs as a non-root user with a read-only
root filesystem, no mounted secrets other than the provider key, and network
egress restricted to the provider endpoint and the Tool Gateway. Target state
is a credential-injecting egress proxy so the sandbox never holds the provider
key.

## 8. Output handling

Model output is rendered as sanitized text/markdown: no raw HTML, no remote
images (blocks exfiltration via image URLs), links displayed with their full
destination and not auto-fetched. Structured outputs are validated against a
schema before use; validation failure is an error, not a retry-until-it-passes
loop without limit.

## 9. Proposed technology choices

| Area | Choice | Rationale |
|---|---|---|
| Language | Python 3.12+ | First-class Claude Agent SDK and OpenAI SDKs; strong typing via mypy strict |
| Packaging | `uv` with committed `uv.lock` | Fast, reproducible, hash-verified installs; single tool |
| Lint/format | `ruff` (incl. `flake8-bandit` rules) | One dependency covers lint, format, and basic SAST |
| Types | `mypy --strict` | Catch boundary/typing errors at CI time |
| Tests | `pytest` | Standard; markers separate security regression tests |
| Database (Phase 1) | PostgreSQL + Row-Level Security; `pgvector` for embeddings | One datastore, tenant isolation enforced in the DB too; avoids a separate vector DB |
| Authorization | In-process policy module (pure Python) | Simple, testable; revisit OPA/Cedar if policies outgrow code |
| Web framework | Deferred to Phase 1 ADR | Not needed for Phase 0 |

## 10. Key decisions and trade-offs

| # | Decision | Trade-off accepted |
|---|---|---|
| D1 | Models are stateless reasoning engines; the app owns state, auth, memory, execution | More application code; cannot use provider-hosted memory or agent features |
| D2 | All provider built-in tools disabled; only gateway-proxied tools | Lose convenient coding-agent capabilities; must build each tool explicitly |
| D3 | Agent runs execute in a separate sandbox process/container that holds no DB access or connector credentials | Extra RPC hop and deployment complexity; worth it because the sandbox runs attacker-influenced logic |
| D4 | Tool arguments never include tenant or principal identifiers; they are bound from the server-side grant | Tools are less flexible; eliminates a whole class of IDOR/cross-tenant bugs |
| D5 | All external actions require human approval in Phase 1; future auto-execution only for untainted runs with tenant opt-in | Slower workflows; strong prompt-injection containment |
| D6 | Approvals bound to canonical payload hash and rendered deterministically | UI must render every action type; prevents "approve summary, execute something else" |
| D7 | Agents can only propose memories; trust inherits from sources | Memory grows slower and needs review UX; limits persistent poisoning |
| D8 | PostgreSQL with application-level scoping **and** RLS | RLS adds migration/testing overhead; gives defense in depth for TB6 |
| D9 | Append-only, hash-chained audit table written in the same transaction as state changes (not full event sourcing) | Weaker than an external WORM log; much simpler. Revisit with external anchoring later |
| D10 | Policy engine in code, not a policy language | Policies require code changes and review; avoids a new runtime dependency |
| D11 | Python + uv + ruff + mypy + pytest; no other dev dependencies in Phase 0 | Fewer tools, fewer supply-chain risks; some checks (e.g. deep SAST) delegated to CodeQL in CI |

## 11. Explicitly out of scope for Phase 0

Web UI, connectors, database schema, authentication implementation, provider
adapters, deployment infrastructure. These are designed above only to the
extent needed to set security invariants.
