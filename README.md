# KeepTabs

A persistent coordination and memory layer for agents you already run.

KeepTabs is designed to accept private, attributable information and return
current-authorized records through a narrow authenticated MCP interface.
External Claude Code and Codex are candidate clients, not yet verified integrations.
KeepTabs does not invoke them, run models or require provider API keys.

> **Phase 1, Slices 1–3 implemented locally with synthetic data.**
> FastAPI + React, established OIDC, private workspace provisioning, revocable
> server-side sessions and PostgreSQL tenant isolation. Durable Inbox adds private
> capture, editing, archive, immutable history and permanent deletion. Record Organization
> adds types, status, priority, tags, deadlines, private search/filtering and dashboard counts.
> MCP remains unimplemented.
> The owner closed Phase 0 and accepted PR #1 enforcement evidence and its
> documented solo-maintainer push-protection bypass limitation, subject to reviewing
> bypass alerts. The revision 3 architecture and security invariants stay binding.

Managed execution, consequential actions/approvals, organization-wide ingestion,
attachments, automatic URL retrieval, vectors, response caching and external
audit anchoring are deferred.

## Documentation

- [Phase 1 execution plan](docs/phase1-plan.md) · [Authentication ADR](docs/adr/0002-phase1-authentication.md)
- [Architecture and scope](docs/architecture.md)
- [Security invariants](docs/security/invariants.md)
- [Threat model](docs/threat-model.md)
- [Proposed MCP interface and client acceptance](docs/specs/mcp-interface.md)
- [All 13 findings and remediation evidence](docs/security/phase0-security-review.md)
- [Historical GitHub enforcement checklist](docs/security/repository-enforcement.md)
- [Security tests](docs/security/regression-testing.md) · [Safe independent review](docs/security/independent-review.md)
- [Contributing](CONTRIBUTING.md) · [Governance](GOVERNANCE.md) · [Security reporting](SECURITY.md)

## Development

Requires Python 3.12+, uv, Docker Compose, Node >=22.12, npm and OpenSSL.

```sh
scripts/local.sh setup       # local TLS, pinned DB/IdP, migrations, synthetic accounts
scripts/local.sh run         # HTTPS on localhost; URL/accounts under .context/local/
scripts/check.sh             # preserve Phase 0 checks plus real PostgreSQL/OIDC tests
```

See [local setup and external OIDC configuration](docs/local-development.md),
[verification evidence and known container advisories](docs/security/slice1-verification.md),
[Durable Inbox verification](docs/security/slice2-verification.md),
[Record Organization verification](docs/security/slice3-verification.md),
and [exact dependency review](docs/security/slice1-dependencies.md).
Local checks do not establish remote GitHub enforcement or production readiness.

## License

[Apache License 2.0](LICENSE)
