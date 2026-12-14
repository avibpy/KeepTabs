# Contributing to KeepTabs

Thanks for your interest. KeepTabs is security-critical software; the process
below exists to keep it that way.

## Before you start

- Read `docs/architecture.md` and `docs/threat-model.md`.
- For anything beyond a small fix, open an issue first to discuss the approach.
- Changes to architecture, trust boundaries, or security controls need an ADR
  (`docs/adr/`).
- Security vulnerabilities: follow [SECURITY.md](SECURITY.md). Never open a public issue.

## Development setup

Requirements: [uv](https://docs.astral.sh/uv/) (it installs the right Python).
Gate behavior tests also require Bash and jq. Missing verification tools fail tests.

```sh
uv sync --locked
scripts/check.sh
```

## Repository layout

```
.github/            CI workflows, CODEOWNERS, templates, Dependabot
docs/
  architecture.md   Components, trust boundaries, decisions
  threat-model.md   Assets, adversaries, threats, residual risks
  adr/              Architecture decision records
  specs/            Interface specifications
  security/         Supply-chain policy, security testing strategy
scripts/            Developer scripts (check.sh)
src/keeptabs/       Application package
tests/              Tests
  security/         Security regression tests (never skipped)
AGENTS.md           Instructions for AI coding agents (and humans)
CLAUDE.md           Claude Code entry point (imports AGENTS.md)
GOVERNANCE.md       Maintainers, branch protection, review policy
SECURITY.md         Vulnerability disclosure policy
LICENSE, NOTICE     Apache-2.0
```

## Pull requests

- One logical change per PR. Keep PRs small.
- Fill in the PR template completely, including the security checklist.
- All CI checks must pass. Do not disable or weaken checks; if one is wrong,
  raise it separately.
- Changes to security-sensitive paths (see `.github/CODEOWNERS`) need CODEOWNER review.
  See [GOVERNANCE.md](GOVERNANCE.md) for how this works while there is one maintainer.
- Phase 1 remains blocked pending independent revision 3 review and verified
  repository enforcement. Follow the reduced scope and `docs/security/invariants.md`.
- Do not commit agent auto-configuration, including nested and local settings
  (`.mcp.json`, `.claude/settings.local.json`, `.codex/config.toml`, …).
  Known-path checks are defense in depth, not a safe-execution guarantee.
- Use [Conventional Commits](https://www.conventionalcommits.org/) for commit messages
  (`feat:`, `fix:`, `docs:`, `chore:`, `security:`...).

## AI-assisted contributions

AI-assisted contributions are welcome. The human submitting the PR is responsible
for every line: you must understand and be able to explain the change. AI agents
must follow [AGENTS.md](AGENTS.md).

## Tests

- Every behavior change has tests. Every security fix has a regression test that
  fails without the fix.
- Tests use synthetic data only. Never use real organizational data or credentials.
- See `docs/security/regression-testing.md` for the security test strategy.

## Dependencies

See `docs/security/supply-chain.md`. New dependencies need written justification.

## License

KeepTabs is licensed under the [Apache License 2.0](LICENSE). Unless you state
otherwise, any contribution you intentionally submit is licensed under the same
terms (Apache-2.0 §5). Only submit work you have the right to license.
