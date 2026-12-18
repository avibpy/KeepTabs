# KeepTabs

A persistent coordination and memory layer for agents you already run.

KeepTabs is designed to accept private, attributable information and return
current-authorized records through a narrow authenticated MCP interface.
Slice 4 verifies pinned Claude Code and Codex clients for local synthetic-data use.
KeepTabs does not invoke them, run models or require provider API keys.

> **Phase 1, Slices 1–4 implemented locally with synthetic data.**
> FastAPI + React, established OIDC, private workspace provisioning, revocable
> server-side sessions and PostgreSQL tenant isolation. Durable Inbox adds private
> capture, editing, archive, immutable history and permanent deletion. Record Organization
> adds types, status, priority, tags, deadlines, private search/filtering and dashboard counts.
> BYOA MCP adds six scoped tools, private proposals with browser acceptance, and
> explicit record-version grants per connection. No agent can approve or edit records.
> The owner closed Phase 0 and accepted PR #1 enforcement evidence and its
> documented solo-maintainer push-protection bypass limitation, subject to reviewing
> bypass alerts. The revision 3 architecture and security invariants stay binding.

Managed execution, consequential actions/approvals, organization-wide ingestion,
attachments, automatic URL retrieval, vectors, response caching and external
audit anchoring are deferred.

## Documentation

[Published PR verification and readiness checklist](docs/alpha/publication-verification.md) ·
[Recovery/upgrades](docs/alpha/backup-and-upgrades.md) ·
[Conditions for non-sensitive data (not authorized)](docs/alpha/personal-data-conditions.md)

- [Phase 1 execution plan](docs/phase1-plan.md) · [Authentication ADR](docs/adr/0002-phase1-authentication.md)
- [Architecture and scope](docs/architecture.md)
- [Security invariants](docs/security/invariants.md)
- [Threat model](docs/threat-model.md)
- [MCP interface and client acceptance](docs/specs/mcp-interface.md)
- [All 13 findings and remediation evidence](docs/security/phase0-security-review.md)
- [Historical GitHub enforcement checklist](docs/security/repository-enforcement.md)
- [Security tests](docs/security/regression-testing.md) · [Safe independent review](docs/security/independent-review.md)
- [Contributing](CONTRIBUTING.md) · [Governance](GOVERNANCE.md) · [Security reporting](SECURITY.md)

See [Personal alpha installation](docs/alpha/quickstart.md),
[standard workflows](docs/alpha/workflows.md) and
[revocation/troubleshooting](docs/alpha/troubleshooting.md).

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
[BYOA MCP setup and interoperability](docs/slice4-mcp.md),
and [exact dependency review](docs/security/slice1-dependencies.md).
Local checks do not establish remote GitHub enforcement or production readiness.

## License

[Apache License 2.0](LICENSE)
