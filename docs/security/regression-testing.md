# Security Regression Testing Strategy

Status: **Revision 3 contract plus implemented Slice 1 tests.**
[Slice 1 verification](slice1-verification.md) records real PostgreSQL/OIDC/browser
coverage; the full MVP table below remains a requirements map.
The normative requirements and complete future RT-* mapping are in
[invariants.md](invariants.md). Passing repository tests does not prove product security.

## 1. Existing repository tests

| File | Implemented scope |
|---|---|
| `tests/security/test_workflow_hardening.py` | Parse YAML without constructing executable objects; reject duplicate/merged keys, aliases and explicit tags; enforce expected triggers, pinned actions, permission grants, gate dependencies, job/step conditions and unique check names |
| Same file, execution context and `test_required_gate_behavior` | Approve only the built-in Bash shell, resolving workflow/job/step inheritance; reject custom defaults/overrides and unsupported runner/directory/container contexts; execute script files with GitHub's approved Bash options against success/failure/skip/cancel/empty results |
| Same file, mutation tests | Conditional pytest steps, echo-only gates, duplicate check names, conditional jobs and `bash -c true {0}` at step/job/workflow levels must be rejected; the existing adverse-result cases remain |
| `tests/security/test_skip_guard.py` | Runtime/fixture skips, skip/skipif/xfail markers, module skip/importorskip, security deselection, exclusion options, empty selection; ordinary non-security runtime skips remain allowed |
| `tests/security/test_repository_hygiene.py` | Known nested/local agent config policy, CODEOWNERS entries, license/disclosure links, exact tool pins and selected strict lint/type/test configuration |

Bash and jq are required for gate behavior tests. Missing tools fail; no skip
fallback is permitted. PyYAML and typing stubs are dev-only dependencies so
workflow structure is parsed, rather than approximated by a custom YAML parser.

Approved shell: literal `bash`, whether explicitly selected on a step or inherited
from approved workflow/job defaults. Every configured default is checked, even
if shadowed. Custom templates, expressions and other shells are rejected.
The launcher executes a script file using
`bash --noprofile --norc -eo pipefail SCRIPT`, matching GitHub's built-in Bash
profile. Additional tests verify script-file execution, fail-fast and pipefail.
Declared environment names are allowlisted to the current tool/version/token
and gate bindings; shell startup/options, imported functions and PATH overrides
are rejected at workflow/job/step scopes. The gate launcher merges permitted
literal workflow/job/step values and the two exact GitHub gate bindings, and
rejects other gate expressions. It clears inherited Bash startup/options,
exported functions and conflicting approved variables before applying that
environment. A regression verifies declared values win without injecting an
undeclared EVENT binding. This assumes a normal GitHub-hosted Ubuntu runner,
not a compromised runner or arbitrary shell body.

These checks guard a specified policy, not every way a shell command or workflow
could conceal work. A PR can rewrite the checks. Human review and verified GitHub
protections remain necessary. CodeQL analysis completion is not clean results.

## 2. Selection and skip policy

All collected tests under `tests/security/` receive the security marker before
selection. Runtime skips become failures, forbidden markers raise an error and
collection-time skips become collection errors. Other collected security tests
passing does not excuse an omitted module.

Deselecting any collected security test through -m/-k fails. --ignore,
--ignore-glob and --deselect are rejected to prevent silent collection exclusions.
There is no CI bypass flag. Security-only selection may deselect non-security
tests. A security-only run selecting nothing must fail.

For local diagnosis, an explicit positional file/node path can collect a smaller
set; it is **not** evidence of full-suite coverage. CI must retain exactly the
full-suite and security-suite commands with the configured tests root.
Neither guard can prove coverage if a PR rewrites collection hooks or deletes
tests; those changes require review. Do not treat test counts as security proof.

## 3. Full MVP product acceptance map

Use deterministic hostile clients/input, not model willingness to attack.
Every relevant invariant test must fail against a deliberately broken product
implementation before it counts as evidence.

| Area | Required future tests | Invariants |
|---|---|---|
| Default deny and identity | RT-POL-01; RT-MCP-01/02/03/04 | INV-01/02/05 |
| Tenant/database isolation | RT-TEN-01; RT-DB-01/02 as actual runtime roles against PostgreSQL | INV-02 |
| Dependency and channel inheritance | RT-FLOW-01…04, including omitted private dependency and excluded-source derivatives | INV-03 |
| Revocation and final delivery | RT-REV-01…05, including graph invalidation and authorization failure/outage | INV-04 |
| Hostile content and private intake | RT-DATA-01/02; RT-MEM-01 | INV-05 |
| Explicit disclosure | RT-DISC-01…04; no wider publication of unverifiable input | INV-06 |
| Atomic metadata audit | RT-AUD-01…03; RT-SEC-01 fake-secret capture | INV-07 |
| Registration restriction | RT-MCP-05: unknown client/redirect, DCR and arbitrary CIMD requests denied without fetching | INV-01/05 |
| Real-client interoperability | RT-CLIENT-01: pinned actual client/version fixed-registration matrix in MCP spec | INV-01/04/05 |

No managed-provider, webhook, vector/cache or consequential-action test is claimed.
Those capabilities require new acceptance tests if reconsidered.

## 4. Local and external verification

Run `scripts/check.sh` for local lint, format, strict types, both test selections,
offline workflow audit and locked dependency audit. It explicitly reports when
the optional local gitleaks executable is unavailable. It does not replace CI's
full-history secret scan or authenticated online workflow audit.

The [repository enforcement checklist](repository-enforcement.md) requires actual
GitHub evidence, including vulnerability-result enforcement separately from the
analysis gate. No local assertion verifies those settings.
Actual client smoke tests require a future endpoint and dedicated synthetic test
accounts. Configuration documentation alone cannot establish compatibility.

The [revision 3 register](phase0-security-review.md) records validation and remaining
blockers. Security tests and their collection/configuration are review-sensitive.
