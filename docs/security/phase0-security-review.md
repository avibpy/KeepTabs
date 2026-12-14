# Phase 0 Security Review — Revision 3 Remediation

Status: **Latest revision 3 PASS WITH CONDITIONS accepted; targeted final
remediation verified locally.** The restricted BYOA architecture is frozen. Phase 0
exit and Phase 1 still require focused verification, actual repository enforcement
and owner approval. This register is not a new independent verdict or product proof.

Baseline: `207a96c41fdafc7853e0c8bd7dd024a8edae62bfae7b8b6ecfc8dee9c1150852`.
The owner directed a simpler external-agent memory/coordination layer.

## 1. Evidence vocabulary

- **Fixed — design:** the deficient contract/assurance is corrected in documents.
  No corresponding product implementation or product test exists.
- **Fixed — implemented:** repository code has changed and regression tests exercise it.
  This does not establish resistance to a PR rewriting those tests.
- **Deferred:** the capability and its support claim are removed from the MVP.
  Its original risk is retained as a prerequisite to any future implementation.
- **Unresolved:** acceptance requires evidence or action not supplied by this revision.
- **Accepted:** an explicitly bounded residual, not a waiver of an unresolved blocker.

## 2. Finding-by-finding remediation

Numbering matches the independent review of `207a96c`. Future RT-* identifiers
refer to [invariants.md](invariants.md); those tests do not exist yet.

| # | Severity / finding | Disposition | Concrete evidence and verification limits |
|---|---|---|---|
| 1 | High — client citations cannot enforce confidentiality | Fixed — design | [Architecture §4/6](../architecture.md#4-record-provenance-and-information-flow): claimed citations separate from observed dependencies; arbitrary BYOA material private; no initial wider publication. INV-03/05/06; future RT-FLOW-01/03 and RT-DISC-04. No product test. |
| 2 | High — stale/revoked source permissions persist | Fixed — design | [Architecture §5](../architecture.md#5-current-authorization-and-revocation): current authoritative source checks; atomic descendant invalidation or unavailability; final-delivery recheck; no external snapshot authorization in MVP. INV-04; future RT-REV-01…05. No product test. |
| 3 | High — source exclusions lost through derivation | Fixed — design | [Invariants INV-03](invariants.md#inv-03--transitive-information-flow-restrictions): transitive reader, sensitivity and channel restrictions across every delivery path; caches/vectors deferred. Future RT-FLOW-02/04. No product test. |
| 4 | High — browser session does not prove human approval | Deferred | Consequential actions and approval/dispatch infrastructure removed from [MVP scope](../architecture.md#1-product-and-scope). INV-06 explicitly denies a human-presence guarantee. No approval implementation or test claimed. |
| 5 | High — CIMD metadata-fetch SSRF | Fixed — design | [MCP §2](../specs/mcp-interface.md#2-transport-and-authentication): pre-registered public clients only; no arbitrary CIMD/DCR; configured auth endpoints. No fetcher or OAuth implementation exists; future RT-MCP-05. |
| 6 | High — CodeQL analysis success does not enforce clean results | **Unresolved — blocks Phase 1** | [Repository enforcement checklist](repository-enforcement.md) requires actual CodeQL vulnerability-result enforcement separately from the analysis gate. Governance corrected; no GitHub settings changed or verified. Local tests cannot resolve this. |
| 7 | Medium — fail-open workflow mutations pass tests | Closed locally; focused source verification complete | Approved inherited Bash context and allowlisted declared environment; matching script-file launcher sanitizes inherited Bash options/functions and applies permitted gate bindings. All 27 shell and 18 environment mutations plus prior adverse-result cases pass. Initial focused FAIL and final PASS WITH CONDITIONS are preserved; see the final verification record. |
| 8 | Medium — collection-time security skips pass | Fixed — implemented | `tests/conftest.py` rejects security collection skips and deselection/exclusion; `test_skip_guard.py` covers module skip/importorskip with another security module, fixtures, -m/-k, exclusion flags and empty selection. See validation below. |
| 9 | Medium — public client metadata mistaken for software identity | Fixed — design | [MCP §2/3](../specs/mcp-interface.md#3-connections-and-effective-permission) removes executable verification claims, warns about public-client/loopback impersonation, and scopes allowlists to registration. No attestation introduced. Actual client compatibility remains unverified. |
| 10 | Medium — unsafe independent-review recipe/config denylist | Closed — procedure, not environment certification | Latest review accepted the corrected procedure and exercised 31 known-path cases. Inert review and verified isolation remain required; a denylist does not make arbitrary repository code safe. No general sandbox certification is claimed. |
| 11 | Medium — approval expiry uses transaction-start time | Deferred | No approval/execution implementation. Future prerequisites below explicitly require actual-time checks after lock acquisition, rather than `now()`. No approval test claimed. |
| 12 | Medium — managed support exceeds isolation evidence | Deferred | [Provider document](../specs/agent-provider-interface.md) withdraws all supported-adapter claims and the illustrative active interface; records inventory/configuration test prerequisites. No runtime, SDK or conformance infrastructure added. |
| 13 | High — compromised adapter bypasses core budgets | Deferred | No provider keys, managed model calls or adapter in the MVP. Future consideration requires core-controlled credentials/dispatch and budget reservations. No budget guarantee or test claimed. |

## 3. Implemented repository checks

`tests/security/test_workflow_hardening.py` preserves action pinning, least
permissions, checkout credential restrictions, expected triggers and gate coverage.
It replaces text-substring gate assurance with execution of gate scripts from
workflow YAML. The final correction permits only the effective built-in Bash
profile, including inherited defaults, and uses the matching script-file launcher.
Bash/jq are required; their absence fails tests.

The gate truth table covers each dependency failing, skipping or cancelling, all
dependencies succeeding and an empty dependency map, for PR/push/schedule events.
Only dependency-review may skip on push/schedule. Conditional jobs/steps are denied
except the explicit dependency-review job and always-running gates.
Names are checked across workflows; runtime-expanded check names also need the
separate GitHub verification. Arbitrary shell semantics are not proven safe.

`tests/security/test_skip_guard.py` adds import-time skip/importorskip, fixture
skip, deselection and exclusion regressions. The guards cover collected security
tests; a targeted positional-path run is diagnostic, not a full-suite attestation.
CI commands and pytest configuration must continue collecting the full suite.

Known nested/local configuration checks cover tracked and visible untracked files.
They do not discover all possible future agent inputs or protect a host on which
a reviewer executes arbitrary repository code. Use the disposable procedure.

### Earlier revision 3 validation (before final shell correction)

Local validation on 2026-12-14: `scripts/check.sh` completed with exit code 0
under Python 3.12.14 and pytest 9.2.0:

| Check | Observed result |
|---|---|
| Locked all-group sync | Passed; 43 locked package records, no product/runtime dependencies |
| Ruff lint and format check | Passed |
| Strict mypy | Passed, 8 source/test modules |
| Security-only pytest | 103 passed; only the non-security package-import test deselected |
| Full pytest | 104 passed; no skipped, xfailed or deselected tests |
| Actual gate truth tables | 90 dependency/event cases accepted/rejected as specified across all three workflows |
| Reproduced workflow mutations | Conditional pytest steps, echo-only gate, duplicate names within/across workflows, duplicate matrix names and conditional required jobs rejected |
| Skip/deselection regressions | Collection skip/importorskip with another security module, runtime/fixture skips, markers, -m/-k and exclusion cases rejected as specified |
| Local offline zizmor | No findings; online GitHub audits not exercised |
| pip-audit, strict/hash-locked requirements | No known vulnerabilities found |
| Local redacted gitleaks history scan | No leaks found in scanned local history; does not replace the PR GitHub run |
| Working diff whitespace check | Passed |

Evidence lives in the test functions named in the register and
[regression-testing.md](regression-testing.md). These tests execute adversarial
fixtures and assert the expected rejection; passing them is not product-security
proof. No full GitHub workflow, effective rule, hosted reviewer sandbox or actual
MCP-client smoke test was exercised. Findings 1-5/9 have no product test evidence;
finding 10 has procedure/path-policy evidence only, not a sandbox certification.

### Latest accepted review and final targeted correction

The latest independent-review verdict is PASS WITH CONDITIONS, accepted by the
owner for final remediation. Its reviewed 46-file snapshot manifest was
`94162008ea98e9ddb368a601a5cb3ca0d0d0d4e184f2a6b750825c63e9e7ea70`,
above HEAD `207a96c41fdafc7853e0c8bd7dd024a8edae62bfae7b8b6ecfc8dee9c1150852`.
Findings 1/2/3/5/8/9/10 were closed at their documented design/implemented scope;
4/11/12/13 were safely deferred; 6 remained unresolved and 7 partially resolved.

The newly reproduced variant set `shell: bash -c true {0}` on a mandatory step
or in job/workflow defaults. Old behavioral tests used ordinary `bash -c` and
therefore tested different semantics. The final patch rejects those contexts,
adds real script-file invocation/errexit/pipefail checks, and keeps the 90 existing
gate-result cases. A Low mapping inconsistency for RT-MCP-05/RT-CLIENT-01 is also
corrected in invariants.md. No architectural deferral is reopened.

Initial focused verification then identified `SHELLOPTS=noexec` as a remaining
execution-context discrepancy and returned FAIL. Targeted regressions reproduced
false-success behavior for noexec and an imported shell function. The correction
now allowlists declared environment names, merges the permitted inherited gate
environment and clears inherited Bash startup/options/functions. All three
configuration scopes are covered; the initial focused result is retained locally.
This remains finding 7 remediation, not a new architectural workstream.

Focused re-verification returned PASS WITH CONDITIONS with no further source
correction required. Its remaining local evidence conditions (final results,
chronology and snapshot binding) are completed in the final verification record.
The architecture remains frozen; only actual platform enforcement and final
owner acceptance/transition authorization remain Phase 0 acceptance gates.

Pinned PyYAML/types-PyYAML development dependencies are approved in principle;
final repository-owner acceptance remains outstanding. Product controls remain
specified requirements, not implemented features. Focused review should cover
finding 7, the two corrected mappings and evidence integrity only.

Final local results, corrected snapshot binding, risks and the focused review
request are recorded in [phase0-final-verification.md](phase0-final-verification.md).
Actual GitHub configuration and behavioral evidence remain separate and pending
in [repository-enforcement.md](repository-enforcement.md).

## 4. Deferred capability prerequisites

No infrastructure is introduced to satisfy these future questions:

- Consequential approval must distinguish identity from fresh user presence, bind
  the exact content/destination/connector context, prevent replay with atomic
  claims, and define revocation and in-flight dispatch behavior.
- Expiry must use actual database time after acquiring relevant locks
  (`clock_timestamp()`, not transaction-start `now()`), including lock-wait tests.
  Define what happens after dispatch and after an unknown external outcome.
- Managed execution must establish the actual available tool/configuration surface
  for a pinned provider version. A model declining to call a tool proves nothing.
- A compromised adapter holding a provider key cannot be constrained by accounting
  that exists only in core. Reconsider whether managed execution is needed at all.
- Any future connector, vector index, cache or notification path inherits the same
  authorization/dependency rules and needs current-authorization tests.

## 5. Explicit residuals and acceptance gates

Accepted design residuals: delivered data cannot be recalled from external agents;
labels/redaction cannot eliminate injection or detect every secret; arbitrary
client input does not have verifiable complete provenance; a database administrator
can alter unanchored audit data; a sole maintainer has no independent human reviewer.

These do not accept stale access, public provenance laundering, silent test
omission or absent CodeQL merge enforcement. No new independent PASS is claimed.

Phase 1 stays blocked until focused verification of the corrected finding/mappings
is accepted, the [repository enforcement checklist](repository-enforcement.md)
has real evidence, final dev-dependency acceptance is recorded and the owner
explicitly approves the transition. Product invariant tests are required before
shipping; client/version claims require real fixed-registration smoke tests.
