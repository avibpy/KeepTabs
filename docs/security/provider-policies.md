# Provider Authentication and Usage Policies

Verified: **2026-12-14** from official sources. Policies change; re-verify before
each release and whenever an integration mode changes. Quotes are abbreviated.
Items marked **UNVERIFIED** could not be confirmed from an official page and must
not be relied on.

Note: OpenAI Codex documentation URLs under `developers.openai.com/codex/` currently
redirect to `learn.chatgpt.com/docs/`; citations below use the redirect targets.

## Conclusions for KeepTabs

| # | Conclusion | Basis |
|---|---|---|
| P1 | **BYOA is permitted:** a user may connect their own, unmodified Claude Code or Codex (on their own subscription) to the KeepTabs remote MCP server. | A1, A2, O4, O5 |
| P2 | **KeepTabs must never collect, store, proxy, or intermediate** a user's claude.ai or ChatGPT credentials or session tokens. | A1, O2, O3 |
| P3 | **KeepTabs must never launch, schedule, or drive** a user's subscription-backed agent on their behalf (e.g. a KeepTabs daemon running `claude -p` or `codex exec` with the user's login). The user invokes their agent; KeepTabs is passive. | A3, O3 |
| P4 | **Managed mode uses API keys only** (organization-owned Anthropic and OpenAI API keys), governed by commercial terms. | A1, O1, O6 |
| P5 | OpenAI's "Sign in with ChatGPT" program for open-source/locally hosted apps is a possible future path for plan-based usage; it requires following OpenAI's program terms and is **not assumed** in this design. | O2 |
| P6 | Client-side permission prompts are **not** a KeepTabs security control: Claude Code's default mode may auto-approve, and headless runs connect project MCP servers without asking. | A4, A5 |

## Anthropic

- **A1 — Third-party products may not use claude.ai login.**
  <https://code.claude.com/docs/en/agent-sdk/overview>: "Unless previously approved,
  Anthropic does not allow third party developers to offer claude.ai login or rate
  limits for their products, including agents built on the Claude Agent SDK."
  <https://code.claude.com/docs/en/legal-and-compliance>: third-party developers may
  not "route requests through Free, Pro, Max, or Ultra plan credentials on behalf of
  their users… may not collect, store, or intermediate Claude.ai credentials or
  session tokens." The same page says this does not "prevent an end user from
  signing in to the unmodified Claude Code binary with their own Claude subscription."
- **A2 — Remote MCP servers are a supported Claude Code feature.**
  <https://code.claude.com/docs/en/mcp>: `claude mcp add --transport http <name> <url>`;
  OAuth (with Dynamic Client Registration and Client ID Metadata Documents) and
  custom headers supported. <https://code.claude.com/docs/en/security>: Anthropic
  "does not security-audit or manage any MCP server."
- **A3 — Automated use of consumer accounts is restricted.**
  <https://www.anthropic.com/legal/consumer-terms> (effective 2025-10-08): no access
  "through automated or non-human means" except via an API key or where explicitly
  permitted; no sharing account login. Anthropic explicitly permits
  `claude setup-token` / `CLAUDE_CODE_OAUTH_TOKEN` for the user's own CI and scripts
  (<https://code.claude.com/docs/en/authentication>). Plan limits "assume ordinary,
  individual usage".
- **A4 — Permission defaults.** <https://code.claude.com/docs/en/security>: auto mode is
  the built-in starting permission mode (a classifier decides rather than a prompt).
  A server can request a per-call prompt with
  `_meta["anthropic/requiresUserInteraction"]: true` (a client hint, not enforcement).
- **A5 — Headless runs.** <https://code.claude.com/docs/en/permissions>: in `claude -p`
  and Agent SDK runs, project MCP servers are connected without asking. Relevant to
  the managed-mode adapter (must load no setting sources and use an empty cwd).
- MCP OAuth token storage location in Claude Code: **UNVERIFIED** (docs say "stored
  securely"; login credentials use the macOS Keychain or a 0600 file on Linux).

## OpenAI

- **O1 — Codex auth methods.** <https://learn.chatgpt.com/docs/auth>: sign in with
  ChatGPT (subscription) or with an API key (usage-based). "API keys are still the
  recommended default for automation."
- **O2 — Third-party use of ChatGPT plans.**
  <https://developers.openai.com/siwc/token-sharing-open-source>: plan usage for
  open-source and locally hosted apps is described there; paid or remotely hosted
  apps must apply. <https://help.openai.com/en/articles/20001542>: "Do not share…
  access or refresh tokens, or local files containing sign-in credentials."
- **O3 — No account sharing.** <https://openai.com/policies/terms-of-use/> (effective
  2026-01-01): "You may not share your account credentials or make your account
  available to anyone else."
- **O4 — Codex as an MCP client.** <https://learn.chatgpt.com/docs/extend/mcp?surface=cli>:
  stdio and Streamable HTTP; OAuth including CIMD and DCR (`codex mcp login`);
  `bearer_token_env_var`; `mcp_oauth_credentials_store = auto | file | keyring`;
  `default_tools_approval_mode`. Defaults for credential store and approval mode:
  **UNVERIFIED**.
- **O5 — Codex project config.** Project-defined MCP servers load only in trusted
  projects and "can run commands outside the sandbox"
  (<https://learn.chatgpt.com/docs/agent-approvals-security>).
- **O6 — Codex SDK auth.** <https://learn.chatgpt.com/docs/non-interactive-mode>:
  `CODEX_API_KEY` works with `codex exec` and the TypeScript SDK (which spawns the
  CLI). Whether the SDK supports ChatGPT login: **UNVERIFIED**.
- **O7 — Codex hardening options** (<https://learn.chatgpt.com/docs/agent-approvals-security>,
  `/docs/non-interactive-mode`, `/docs/config-file/config-reference`):
  sandbox `read-only | workspace-write | danger-full-access` ("Codex can read files
  and run commands within the read-only sandbox"); `codex exec` defaults to
  read-only; network off by default; approval policy `on-request | never | granular`;
  `features.shell_tool` (disables command execution); `web_search = "disabled"`;
  `features.view_image`; `--ignore-user-config`, `--ignore-rules`, `--ephemeral`.
  An apply_patch toggle: **UNVERIFIED**.

## Model Context Protocol

Latest revision: **2026-07-28** (<https://modelcontextprotocol.io/specification/latest>).

- **M1 — Authorization** (`/specification/2026-07-28/basic/authorization`): OAuth 2.1
  required; RFC 9728 Protected Resource Metadata required; RFC 8707 `resource`
  parameter in authorization and token requests; servers "MUST validate that access
  tokens were issued specifically for them"; servers "MUST NOT accept or transit any
  other tokens". Client ID Metadata Documents SHOULD; Dynamic Client Registration MAY
  and is deprecated.
- **M2 — Confused deputy** (`/basic/security_best_practices`): "MCP proxy servers MUST
  implement per-client consent."
- **M3 — Sessions** (`/basic/transports/streamable-http`): protocol-level sessions
  removed in 2026-07-28; servers must not treat possession of a state handle as
  authentication. Earlier revisions (2025-11-25): "MCP Servers MUST NOT use sessions
  for authentication."
- **M4 — Origin validation:** servers "MUST validate the `Origin` header… respond
  with HTTP 403"; local servers SHOULD bind only to localhost.
