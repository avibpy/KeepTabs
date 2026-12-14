# Final Phase 0 Targeted Verification

Status: **Local remediation and focused source verification complete; owner/platform acceptance pending.**
This is implementation evidence for repository controls, not a new architectural
review or production-security certification. The restricted BYOA scope is frozen.

## Review identity

- Base/HEAD at start: `207a96c41fdafc7853e0c8bd7dd024a8edae62bfae7b8b6ecfc8dee9c1150852`.
- Branch: `avibpy/keeptabs-architecture-security-review`; eventual PR base: `main`.
- Last reviewed snapshot: `94162008ea98e9ddb368a601a5cb3ca0d0d0d4e184f2a6b750825c63e9e7ea70`.
- Latest review verdict: PASS WITH CONDITIONS, accepted by the owner for targeted remediation.
- Initial focused review: FAIL for the noexec environment gap; retained verbatim locally.
- Focused re-verification: PASS WITH CONDITIONS, with no further source correction required;
  its local conditions were final test results, chronology and snapshot binding, recorded here.
- Corrected verification-input SHA-256:
  `5ed2d28865099fdacab0187a7dd2501871aed852882228da827416e74110bdec`.
- Focused source-input SHA-256 (workflow checks, three workflows and two mapping documents):
  `05538f268fd76d7e870904ba55de7abcac5c28aca825e514a1c05a639ec9ec94`.

HEAD is not claimed to contain uncommitted corrections. No commit, push, PR,
merge, release or GitHub-settings change is implied by this record. An eventual
local commit must be explicitly authorized; report its SHA after creation. Its
containing commit ID belongs in the final response/PR, not a self-referential file.

The input digest covers repository files except this generated verification
record, avoiding a self-referential hash. The external manifest under
`.context/phase0-final-snapshot.json` records every file hash, including this
record, plus the complete snapshot digest. It is local evidence, not a committed
GitHub artifact. Preserve the manifest with the review/PR evidence when authorized.

## Targeted correction and evidence

| Item | Implemented change | Evidence |
|---|---|---|
| Finding 7: shell/default override | Resolve workflow/job/step defaults; approve only literal built-in `bash`; reject unapproved configured defaults even when shadowed | `test_mandatory_steps_use_approved_execution_context`, `test_approved_shell_inheritance`, shell mutation regressions |
| Execution-context parity | Execute script files using `bash --noprofile --norc -eo pipefail SCRIPT`; validate the profile before execution | `test_gate_runner_uses_script_file_and_approved_bash_options` checks file execution, errexit and pipefail |
| Other context changes | Reject unsupported runner, job container, run-directory defaults, step directories and declared BASH_ENV/ENV startup overrides | `test_unapproved_execution_context_rejected` |
| Focused-review environment finding | Allowlist declared environment names; reject SHELLOPTS/BASHOPTS/startup/function/PATH overrides at all three scopes; clear inherited Bash options/functions and apply the declared gate environment | 18 environment mutations, three inherited-option/startup/function cases and declared-environment/expression checks |
| Original gate behavior | Retain success/failure/skipped/cancelled/empty dependency tests and the narrow dependency-review skip exception | 90 existing dependency/event cases across the three workflow scripts |
| Mapping correction | RT-MCP-05 added under INV-01 and cross-mapped to INV-05; RT-CLIENT-01 mapped under INV-05 | `docs/security/invariants.md`; product acceptance tests remain planned |
| Deferred capabilities | No provider runtime, approval service, execution, ingestion, vectors/cache or product implementation added | Frozen scope unchanged; `src/` unchanged |

All three workflows now declare the approved Bash default. Mutation cases inject
`bash -c true {0}` at workflow, job and step levels across all nine jobs containing
run steps: lint, typecheck, tests, secret scanning, dependency audit, workflow audit
and all three aggregate gates. These are synthetic YAML mutations, not committed
malicious workflow configurations.

The first focused review returned FAIL for an additional `SHELLOPTS=noexec`
context discrepancy. A new regression reproduced that false success, and a second
case reproduced an inherited exported function masking `false`; both failed
before the correction. The environment allowlist and launcher sanitization close
those paths without an expanding startup-variable denylist. The original report
is preserved in `.context/phase0-focused-review-initial.txt`.

The modelled context assumes a normal GitHub-hosted Ubuntu runner and the approved
shell/profile. It does not prove arbitrary scripts/actions safe or prevent a
malicious maintainer from rewriting both workflows and tests. Review, artifact
pins and actual GitHub enforcement remain independent requirements.

## Local verification

On 2026-12-14, `scripts/check.sh` completed with exit code 0 under Python 3.12.14:

| Check | Observed result |
|---|---|
| Locked all-group sync | Passed; no dependency change in this targeted pass |
| Ruff lint / format | Passed |
| Strict mypy | Passed, 8 source/test modules |
| Security-only suite | 175 passed; only the ordinary package test deselected |
| Full suite | 176 passed; no skipped, xfailed or deselected tests |
| Focused workflow file | 108 passed |
| Dedicated mutation selection | 52 passed: 27 effective-shell, 18 execution-environment and 7 retained workflow mutations |
| Gate result behavior | 90 retained success/failure/skip/cancel/empty dependency/event cases |
| Approved launcher behavior | Script-file execution, fail-fast and pipefail all verified |
| Offline zizmor | No findings |
| Strict hash-locked pip-audit | No known vulnerabilities found |
| Redacted local gitleaks history scan | No leaks found in the scanned local history |

The earlier shell-only pass had 153 full/152 security tests; it was not accepted
as final after focused review identified the environment gap. The totals above
supersede it. Before adding startup-option controls, targeted tests reproduced
two false successes; both regressions now pass with the correction.

The dedicated mutation selection used explicit pytest node paths, not a weakening
of deselection guards. Full-suite verification remained separate and mandatory.
No remote GitHub workflow or effective repository setting is verified locally.
Local offline zizmor does not establish authenticated online-audit results.

## Files changed by this targeted pass

- `.github/workflows/ci.yml`, `security.yml`, `codeql.yml`: approved Bash defaults.
- `tests/security/test_workflow_hardening.py`: context validation, matching launcher and regressions.
- `docs/security/invariants.md`, `regression-testing.md`: mappings and implemented-control scope.
- `docs/security/phase0-security-review.md`, this file: latest review/dispositions and evidence.
- `docs/security/repository-enforcement.md`, `GOVERNANCE.md`: exact owner-only settings and evidence procedure.
- `README.md`, `AGENTS.md`, `docs/architecture.md`, `docs/adr/README.md`, `docs/adr/0001-revision-3-scope.md`,
  `docs/security/independent-review.md`, `supply-chain.md`: accepted/frozen status,
  focused-review scope and dependency approval status; no architecture redesign.

Earlier revision 3 modifications remain in the working tree. Inspect the complete
diff against origin/main before an authorized commit/push; the list above isolates
this final pass. No new or upgraded dependency is introduced by this correction.

## Focused verification request

Verify only the corrected effective-shell finding, RT-MCP-05/RT-CLIENT-01 mappings
and evidence binding. Exercise step-, job-default- and workflow-default overrides,
approved inheritance, script-file/errexit/pipefail behavior and retained adverse
gate-result cases. Check the documentation does not claim proof against mutable
workflows/tests or implemented product controls. Do not redesign the architecture
or reopen safely deferred findings unless this patch invalidates their deferral.

Use the inert/disposable procedure in independent-review.md. The local focused
review request/result, when available, is retained under `.context/`. Static
review is distinct from execution and actual GitHub enforcement.

## Finite remaining acceptance conditions

1. Focused verification of this correction and exact resulting snapshot is accepted.
2. Owner-authorized GitHub configuration and behavioral enforcement evidence in
   repository-enforcement.md is completed; finding 6 remains unresolved until then.
3. The repository owner gives final acceptance of the two already pinned dev-only
   dependencies and explicitly approves the Phase 0 -> Phase 1 transition.

PyYAML and types-PyYAML are approved in principle, not silently treated as final
repository-owner acceptance. Product invariant tests and live pinned-client
compatibility remain later implementation/release gates, not prerequisites to
writing the restricted MVP. No deliberately vulnerable code is added to main.
