# KeepTabs

A persistent coordination and memory layer for agents you already run.

KeepTabs is designed to accept private, attributable information and return
current-authorized records through a narrow authenticated MCP interface.
External Claude Code and Codex are candidate clients, not yet verified integrations.
KeepTabs does not invoke them, run models or require provider API keys.

> **Phase 0, revision 3 — no product functionality. Phase 1 remains blocked.**
> The restricted revision 3 architecture is frozen. PASS WITH CONDITIONS is
> accepted; focused remediation verification, repository enforcement and owner
> approval remain required before Phase 1.

Managed execution, consequential actions/approvals, organization-wide ingestion,
attachments, automatic URL retrieval, vectors, response caching and external
audit anchoring are deferred.

## Documentation

- [Architecture and scope](docs/architecture.md)
- [Security invariants](docs/security/invariants.md)
- [Threat model](docs/threat-model.md)
- [Proposed MCP interface and client acceptance](docs/specs/mcp-interface.md)
- [All 13 findings and remediation evidence](docs/security/phase0-security-review.md)
- [Unverified GitHub enforcement](docs/security/repository-enforcement.md)
- [Security tests](docs/security/regression-testing.md) · [Safe independent review](docs/security/independent-review.md)
- [Contributing](CONTRIBUTING.md) · [Governance](GOVERNANCE.md) · [Security reporting](SECURITY.md)

## Development

Requires [uv](https://docs.astral.sh/uv/), Bash and jq.

```sh
uv sync --locked
scripts/check.sh
```

Local checks do not establish GitHub merge protection or actual client compatibility.

## License

[Apache License 2.0](LICENSE)
