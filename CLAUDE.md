# CLAUDE.md

All engineering instructions live in [AGENTS.md](AGENTS.md) so every agent follows the
same rules. Read it fully before making changes.

@AGENTS.md

## Claude Code specifics

- Prefer the dedicated read/edit tools over shell equivalents for file changes.
- Do not add MCP servers, hooks, or permission allowlists to project settings
  (`.claude/settings.json`) without explicit human approval; those change what agents
  in this repository can do.
- Managed execution and provider adapters are deferred. Do not add an agent SDK
  or runtime to address future risks; see `docs/specs/agent-provider-interface.md`.
