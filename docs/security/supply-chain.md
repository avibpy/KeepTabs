# Dependency and Supply-Chain Security

## 1. Scope and principles

Current Phase 1 additions are reviewed in [slice1-dependencies.md](slice1-dependencies.md).
The owner closed Phase 0 and accepted PR #1 enforcement evidence on 2026-12-14;
historical revision 3 acceptance statements below retain their original scope.

Prefer the standard library and a small application. Revision 3 adds no runtime
or provider dependency. Pins/hashes constrain which artifact runs; they do not
prove it safe. CI tests cannot authenticate a PR that rewrites those tests.

## 2. Dependencies

Use uv and committed uv.lock. CI installs with `uv sync --locked`; add packages
through `uv add`, never direct pip installation. Pin direct dev/audit tools exactly.
New source-only packages require explicit justification for build-time code.

For every direct addition/upgrade, document necessity, maintenance/source signal,
license compatibility, transitive additions and install/import execution risk.
Security-boundary dependencies need owner review. Dependabot's cooldown reduces
exposure to very recent releases but does not establish trust; security updates
may bypass it.

### Revision 3 dev-only parser rationale

| Package | Pin | Purpose / license |
|---|---|---|
| PyYAML | 6.0.4 | Parse actual workflow structure instead of maintaining regex/custom YAML semantics; MIT |
| types-PyYAML | 6.0.12.20261206 | Strict typing for that parser; Apache-2.0 |

The standard library has no YAML parser. Both additions have no transitive
runtime requirements (`uv tree --package pyyaml` and `uv tree --package types-pyyaml`).
Wheels were installed using `uv add --no-build`; uv.lock records artifact hashes.
PyYAML has native-extension/parser attack surface and normal import-time code;
the stubs are typing metadata. Neither is a product dependency.

Metadata, versions and licenses were checked against
[PyYAML on PyPI](https://pypi.org/project/PyYAML/6.0.4/) and
[types-PyYAML on PyPI](https://pypi.org/project/types-PyYAML/6.0.12.20261206/).
PyYAML is the maintained yaml/pyyaml project; stubs come from typeshed. Recent
release metadata is a maintenance signal, not a complete maintainer or source
security audit. The locked dependency audit returned no known vulnerabilities
on 2026-12-14; absence of reported CVEs is not proof of safety. Exact maintainer
counts and a full upstream security-issue triage were not established. The owner
approved these pinned development dependencies in principle for final remediation;
final repository-owner acceptance remains pending. No dependency is added or
upgraded by the effective-shell correction.

Tests scan and compose nodes with BaseLoader; they do not construct Python
objects from YAML. Reject explicit tags, aliases, anchors, duplicate keys and merge
keys. BaseLoader preserves `on` as a string instead of YAML 1.1 boolean conversion.

## 3. Workflows

Require SHA-pinned third-party actions, minimal top-level permissions, narrowly
reviewed per-job grants and checkout without persisted credentials. Prohibit
pull_request_target/workflow_run and avoid shared credentials in untrusted PR jobs.
Downloaded tools need pinned checksums; never pipe remote scripts into a shell.

YAML structure tests cover the approved workflow set, triggers, gate dependencies,
conditions and declared/known matrix-expanded check names. Actual gate bodies run
against adverse dependency results. Only dependency-review may skip outside PRs.
No conditional required steps or masked-failure flags are permitted by policy.
The checks do not prove arbitrary shell/action behavior or resist self-modification.

## 4. Local checks versus GitHub enforcement

| Check | Local/CI artifact | Additional acceptance requirement |
|---|---|---|
| Lint, format, strict types, tests | CI required | Required current PR result under effective branch protection |
| Locked dependency audit, secret scan, online zizmor, dependency review | Security required | Actual jobs run successfully; local offline zizmor is narrower |
| CodeQL analysis/upload | CodeQL required | Does not enforce clean vulnerability results |
| CodeQL vulnerability results | Platform configuration, not custom gate | Separately enforce High+ security alerts and Errors; verify blocked merge |

No platform enforcement is verified by this revision. See
[repository-enforcement.md](repository-enforcement.md). Phase 1 remains blocked.
Missing/skip-ci checks should block merge only when the required protections are
actually active; do not claim the repository files alone provide that behavior.

`scripts/check.sh` runs the available local checks, including offline zizmor.
It reports an unavailable optional local gitleaks binary; CI must still run its
full-history redacted scan. GitHub-only dependency review, authenticated workflow
audits, CodeQL and effective rules require separate evidence.

## 5. Repository execution safety

Known nested/local agent configuration is prohibited by tests, but arbitrary
tests/build systems/scripts may also execute code. A denylist is not a sandbox.
Review inert snapshots in a disposable environment without host-home access or
project integrations, per [independent-review.md](independent-review.md).

No secrets, real organizational data or provider credentials belong in code,
fixtures, logs or docs. Use obviously fake data. If credentials are committed,
revoke/rotate before history cleanup. No remote settings, push, publishing or
release action is authorized by this policy.

Release provenance, package publishing, additional integrations and provider
SDKs remain future decisions requiring explicit authorization and review.
