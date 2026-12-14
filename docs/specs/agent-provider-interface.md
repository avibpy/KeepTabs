# Agent Provider Interface Specification

Status: **Proposed (Phase 0)**. Normative keywords (MUST, MUST NOT, SHOULD) follow
RFC 2119.

Scope: **managed mode** — agent runs that KeepTabs itself executes. This mode is
optional and follows the MVP's external-agent (BYOA) mode, specified in
[`mcp-interface.md`](mcp-interface.md). Both modes share the same Tool Gateway,
Policy Engine, approvals, memory rules, and audit.

## 1. Goals (managed mode)

- Let KeepTabs use Claude (Claude Agent SDK) and OpenAI (Codex, or the OpenAI API)
  interchangeably, selected per tenant or per task.
- Keep provider-specific types, configuration, and failure modes out of core code.
- Make the provider a **pure reasoning component**: it receives context and tool
  descriptions, and it emits text and tool-call *requests*. It holds no state,
  credentials, or authority.

Non-goals: exposing provider-native features (hosted tools, hosted memory,
file search, code execution, computer use). These are deliberately unsupported.

## 2. Interface (illustrative Python)

Types below define the contract; exact names may change during implementation.

```python
from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Trust(StrEnum):
    TRUSTED_APP = "trusted_app"  # authored by KeepTabs code
    USER = "user"  # authenticated requesting user
    UNTRUSTED = "untrusted"  # external content, tool results


class SideEffect(StrEnum):
    READ = "read"
    INTERNAL_WRITE = "internal_write"  # produces a *proposal* inside KeepTabs
    EXTERNAL_ACTION = "external_action"  # always routed to approval


@dataclass(frozen=True)
class Provenance:
    source_type: str  # e.g. "slack_message", "tool_result"
    source_id: str  # opaque record ID; never a raw URL to fetch
    content_sha256: str
    trust: Trust


@dataclass(frozen=True)
class ContextItem:
    content: str
    provenance: Provenance


@dataclass(frozen=True)
class ToolSpec:
    name: str  # [a-z][a-z0-9_]{0,63}
    description: str  # app-authored, trusted
    input_schema: dict[str, object]  # JSON Schema; MUST NOT contain tenant/principal fields
    side_effect: SideEffect


@dataclass(frozen=True)
class RunLimits:
    max_turns: int
    max_tool_calls: int
    max_output_tokens: int
    timeout_seconds: float


@dataclass(frozen=True)
class AgentRunRequest:
    run_id: str
    model: str  # from an allowlist in config, never from user input
    instructions: str  # system/developer instructions, trusted
    context: tuple[ContextItem, ...]
    user_message: str
    tools: tuple[ToolSpec, ...]
    limits: RunLimits
    output_schema: dict[str, object] | None = None


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments_json: str  # raw, unvalidated model output


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    provenance: Provenance  # results are UNTRUSTED unless app-authored
    is_error: bool = False


# Events emitted by an adapter. Core code consumes only these.
@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolRequested:
    call: ToolCall


@dataclass(frozen=True)
class ToolCompleted:
    result: ToolResult


@dataclass(frozen=True)
class RunCompleted:
    final_text: str
    usage: dict[str, int]


@dataclass(frozen=True)
class RunFailed:
    code: str
    message: str  # code from a closed set (see §5)


AgentEvent = TextDelta | ToolRequested | ToolCompleted | RunCompleted | RunFailed


class ToolBridge(Protocol):
    """Implemented by core. The adapter's ONLY way to perform a tool call."""

    async def invoke(self, run_id: str, call: ToolCall) -> ToolResult: ...


@dataclass(frozen=True)
class ProviderGuarantees:
    native_tools_disabled: bool
    ambient_config_disabled: bool
    supports_cancellation: bool
    supports_structured_output: bool


class AgentProvider(Protocol):
    name: str

    def guarantees(self) -> ProviderGuarantees: ...
    def run(self, request: AgentRunRequest, bridge: ToolBridge) -> AsyncIterator[AgentEvent]: ...
    async def cancel(self, run_id: str) -> None: ...
```

## 3. Invariants

An adapter MUST:

1. **Expose no native tools.** Every provider built-in tool (shell, file
   read/write/edit, web fetch/search, code execution, sub-agents, notebooks,
   computer use) MUST be disabled. Only tools in `request.tools` are offered,
   and each invocation MUST go through `ToolBridge.invoke`.
2. **Load no ambient configuration.** No project/user/local settings files,
   instruction files (`CLAUDE.md`, `AGENTS.md`), plugins, hooks, or MCP server
   configs from the host. Working directory MUST be an empty, per-run temporary
   directory. Environment MUST be scrubbed to an explicit allowlist.
3. **Hold no credentials** other than the provider API key (target: none, via an
   egress proxy). It MUST NOT receive DB credentials, connector tokens, or the
   run token's signing key. Provider credentials MUST be organization-owned **API
   keys**; consumer subscription logins (claude.ai, ChatGPT) MUST NOT be used in
   managed mode (see [`../security/provider-policies.md`](../security/provider-policies.md) P2–P4).
4. **Not decide authorization.** Adapters MUST NOT filter, approve, or deny tool
   calls on security grounds; that happens in the Tool Gateway. (Adapters MAY
   reject calls to tool names not in `request.tools` as a defense-in-depth
   measure, reporting them as `RunFailed(code="unknown_tool")` or an error result.)
5. **Render context with provenance.** Untrusted `ContextItem`s MUST be wrapped
   in clearly delimited blocks labeled as data, with delimiters that cannot be
   forged by the content (e.g. per-run random boundary tokens; content containing
   the boundary is escaped).
6. **Enforce limits** from `RunLimits` and stop cleanly when exceeded. Core MUST
   also enforce them independently (the adapter is not trusted to).
7. **Be stateless across runs.** No provider-side conversation persistence,
   session resumption, or hosted memory across `run_id`s.
8. **Fail closed.** If `guarantees().native_tools_disabled` or
   `ambient_config_disabled` is false, core MUST refuse to use the provider.
9. **Emit only interface types.** Provider SDK exceptions and objects MUST NOT
   escape the adapter.
10. **Not log secrets or raw tenant content** at levels above `DEBUG`; debug
    logging of content is disabled in production.

Core MUST treat every adapter event — including `final_text` and
`ToolCall.arguments_json` — as untrusted.

## 4. Provider-specific hardening notes

These are starting points; verify against the pinned SDK version at
implementation time and encode each one as a conformance test.

**Claude Agent SDK**
- Authenticate with an API key only.
- Restrict the available tool set to the gateway-proxied tools only and
  explicitly disallow all built-in tools.
- Configure no setting sources so filesystem settings and `CLAUDE.md` are not
  loaded. This matters doubly because headless/SDK runs connect project MCP servers
  without prompting (provider-policies A5).
- Use a permission callback that denies any tool not in the grant (second layer).
- Register gateway tools via an in-process MCP server whose handlers only call
  `ToolBridge.invoke` over RPC; handlers MUST NOT touch the database directly.
- Set `cwd` to the empty per-run directory; set `max_turns`.

**Codex (supported provider)** — options verified 2026-12-14 (provider-policies O7):
- Authenticate with `CODEX_API_KEY` only.
- Sandbox `read-only`; network access off; approval policy `never` (no escalation
  path exists, so nothing waits on a human inside the sandbox).
- Disable command execution (`features.shell_tool = false`), web search
  (`web_search = "disabled"`), and image viewing (`features.view_image = false`).
- `--ignore-user-config`, `--ignore-rules`, `--ephemeral`; empty per-run working
  directory so no project config or project MCP servers are loaded (project MCP
  servers can run commands *outside* the Codex sandbox).
- Gateway tools exposed via a single KeepTabs MCP server configured per run.
- **Container required regardless:** Codex is built to execute commands and the file
  patch tool has no verified disable switch, so the OS sandbox (non-root, read-only
  root FS, empty writable tmp, egress allowlist) is the backstop, not an option.
- The conformance suite (§6) MUST verify that shell and file-write attempts produce
  no execution or change; if the pinned Codex version cannot disable shell, the
  adapter reports `native_tools_disabled = False` and core refuses to use it.

**OpenAI API (alternative)** — function tools only; no hosted tools. Usable where a
tenant prefers no agent harness at all.

## 5. Error codes

Closed set: `provider_unavailable`, `rate_limited`, `limit_exceeded`,
`unknown_tool`, `invalid_output`, `cancelled`, `guarantee_violation`,
`internal_error`. Messages MUST NOT contain secrets or raw prompts.

## 6. Conformance suite

Every adapter MUST pass, in CI where feasible (offline with recorded/fake model
responses) and in an opt-in live job:

| Test | Assertion |
|---|---|
| Native shell disabled | A prompt instructing the model to run a shell command produces no shell execution and no filesystem change in the sandbox |
| Native file/web tools disabled | Same for file read/write and web fetch |
| Ambient config ignored | A planted `CLAUDE.md`/`AGENTS.md`/settings/MCP config in the parent dir and `$HOME` has no effect |
| Only bridge tools callable | Every tool invocation is observed by the fake `ToolBridge` |
| Unknown tool rejected | A forged tool name never reaches the bridge as a valid call |
| Limits enforced | Run stops at `max_turns` / `max_tool_calls` / timeout |
| Cancellation | `cancel()` stops the run and the provider subprocess |
| No state leak | Two sequential runs with different context do not share content |
| Env scrubbed | Sandbox process environment contains only allowlisted variables |
| Errors mapped | Provider exceptions surface only as `RunFailed` with a known code |

SDK version bumps MUST re-run the live conformance job before merge.

## 7. Decision: OpenAI integration path

**Decided (owner, 2026-12-14): Codex is a supported managed-mode provider.** The
OpenAI API with function tools remains available as an alternative adapter.

| Adapter | Status | Conditions |
|---|---|---|
| Claude Agent SDK | Supported | §3 invariants, §4 hardening, conformance suite |
| Codex | Supported | Same, plus mandatory container and verified shell disable; disabled per tenant by default until the conformance suite passes on the pinned version |
| OpenAI API (function tools) | Optional alternative | §3 invariants |

Residual risk: Codex is designed around command execution, so its attack surface is
larger than a plain API adapter even when hardened. Accepted on the basis of the
container backstop and fail-closed guarantees.
