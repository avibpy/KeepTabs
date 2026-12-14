# Dependency and Supply-Chain Security Policy

## 1. Principles

- **Fewer dependencies are safer.** Prefer the standard library. Every dependency
  is attack surface, maintenance load, and a licensing obligation.
- **Reproducible builds.** What CI tested is exactly what ships.
- **Pinned, verified, reviewed.** No floating versions, no unverified downloads.

## 2. Python dependencies

- Managed with [`uv`](https://docs.astral.sh/uv/). `uv.lock` is committed and
  includes hashes for every artifact.
- CI installs with `uv sync --locked`; a lockfile that does not match
  `pyproject.toml` fails the build.
- Runtime dependencies are declared in `[project.dependencies]`. Development
  tools are in `[dependency-groups].dev` and pinned to exact versions.
- Prefer packages that ship wheels. A new dependency that requires building from
  source (and therefore running arbitrary build code) needs explicit justification.

### Adding a dependency

A PR that adds or upgrades a **direct** dependency MUST state in the PR description:

1. Why the standard library or an existing dependency is insufficient.
2. Maintenance signal: recent releases, number of maintainers, open security issues.
3. License (must be compatible with the project license; copyleft licenses
   require owner approval).
4. Transitive dependencies it pulls in (`uv tree --package <name>`).
5. Whether it executes code at install/import time beyond normal module loading.

Dependencies that touch security boundaries (auth, crypto, parsing of untrusted
content, provider SDKs) require CODEOWNER review.

### Cooldown

Dependabot is configured with a cooldown so newly published versions are not
proposed immediately (reduces exposure to compromised releases that are pulled
within days). Security updates bypass cooldown.

## 3. GitHub Actions

- Every third-party action is pinned to a **full commit SHA**, with the version
  in a trailing comment. Enforced by `tests/security/test_workflow_hardening.py`
  and by `zizmor`.
- Workflows declare top-level `permissions: {}` or `contents: read` and grant
  additional scopes per job only where required.
- `actions/checkout` uses `persist-credentials: false`.
- `pull_request_target` and `workflow_run` triggers are prohibited unless
  approved via ADR.
- No `curl | sh`. Downloaded binaries are verified against a pinned SHA-256.
- No secrets are available to workflows triggered by pull requests from forks.

## 4. Automated checks (CI)

| Check | Tool | Gate |
|---|---|---|
| Known-vulnerable Python packages | `pip-audit` against the locked requirements | `Security required` |
| New dependencies with known vulnerabilities (PRs) | `actions/dependency-review-action` | `Security required` (high+ severity) |
| Secrets in full history | `gitleaks` | `Security required` |
| Workflow misconfiguration, impostor commits | `zizmor` (online audits) | `Security required` |
| Static analysis | CodeQL (Python, Actions) | `CodeQL required` |
| Lint incl. security rules, types, tests | `ruff`, `mypy`, `pytest` | `CI required` |

Checks block merging only once branch protection requires the three gate checks
(see `GOVERNANCE.md`); this has not been configured yet. License policy checks are
not automated yet; licenses are reviewed manually per §2.

### Fail-closed behavior

A mandatory check that cannot run must fail, never pass:

- Each workflow ends in a `required` gate job (`if: always()`) that fails unless every
  job reports `success`. Skipped, cancelled, or failed jobs fail the gate (GitHub
  otherwise treats skipped jobs as passing). The only permitted skip is
  `dependency-review` outside pull requests.
- No path filters, `continue-on-error`, `|| true`, or exit-code suppression flags
  (enforced by `tests/security/test_workflow_hardening.py`).
- Tool behavior verified on 2026-12-14: `pip-audit --strict` exits non-zero when the
  vulnerability service is unreachable; `zizmor` exits non-zero on GitHub API errors,
  but silently runs offline without a token, so the workflow refuses to run it
  without `GH_TOKEN`; the gitleaks download fails on checksum mismatch; `pytest -m
  security` fails if no tests are selected.
- Commits with `[skip ci]` produce no gate results; required checks then stay pending
  and block merging.

## 5. Updates

- Dependabot opens weekly grouped PRs for `uv` and `github-actions`.
- Update PRs are reviewed like any other change; CI must pass. Changelogs for
  security-relevant packages (provider SDKs, auth, crypto) are read, not skimmed.
- Provider SDK upgrades MUST re-run the provider conformance suite
  (`docs/specs/agent-provider-interface.md` §6).

## 6. Releases (future)

When KeepTabs publishes artifacts: PyPI Trusted Publishing (OIDC, no long-lived
tokens), build provenance attestations, an SBOM per release, and signed tags.
Nothing is published without explicit owner authorization.

## 7. Credentials

- Never commit credentials, tokens, private keys, `.env` files, or real
  organizational data — including in tests, fixtures, and docs. Use obviously
  fake values (`test-token-not-real`).
- If a secret is committed, treat it as compromised: revoke and rotate first,
  then clean history. Removing the commit is not sufficient.
