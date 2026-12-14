# KeepTabs

Literally keeps tabs on everything.

KeepTabs is an open-source, AI-assisted organizational coordination and memory
platform. It keeps a durable, attributable record of decisions, commitments, and
ownership. Bring your own agent: connect the Claude Code or Codex you already use
through an authenticated MCP interface — or, optionally, let KeepTabs run agents
itself. Either way KeepTabs, not the model, owns state, permissions, memory,
approvals, and audit.

> **Status: Phase 0 — engineering foundation.** No product functionality yet.

## Documentation

- [Architecture and trust boundaries](docs/architecture.md)
- [Threat model](docs/threat-model.md)
- [External agent (MCP) interface](docs/specs/mcp-interface.md)
- [Managed agent provider interface](docs/specs/agent-provider-interface.md)
- [Phase 0 security review](docs/security/phase0-security-review.md)
- [Provider policies](docs/security/provider-policies.md) ·
  [Supply chain](docs/security/supply-chain.md) ·
  [Security regression testing](docs/security/regression-testing.md)
- [Contributing](CONTRIBUTING.md) · [Governance](GOVERNANCE.md) ·
  [Security policy](SECURITY.md) · [Agent instructions](AGENTS.md)

## Development

```sh
uv sync --locked
scripts/check.sh
```

## License

[Apache License 2.0](LICENSE)
