# Security Regression Testing Strategy

## 1. Principles

1. **Test the controls, not the model.** Security guarantees must hold even when
   the model is fully adversarial. Most security tests therefore replace the model
   with a **scripted fake provider** that emits malicious outputs deterministically.
2. **Every fix gets a regression test.** A vulnerability is not fixed until a test
   that fails on the vulnerable code is merged with the fix.
3. **Negative tests are mandatory.** Every allow rule needs tests proving the
   adjacent denies (other tenant, other user, missing permission, expired grant).
4. **Security tests are never weakened silently.** Removing, skipping, `xfail`-ing,
   or loosening an assertion under `tests/security/` requires CODEOWNER approval and
   a written rationale in the PR. CI fails if security tests are skipped.

## 2. Layout and markers

- `tests/security/` holds security regression tests. All are marked
  `@pytest.mark.security` (applied automatically by `tests/security/conftest.py`).
- `uv run pytest -m security` runs only the security suite.
- Live-model evaluations live under `tests/evals/` (Phase 1+) and never run in the
  default CI job.

## 3. Test layers

| Layer | What it proves | Runs | Blocks merge |
|---|---|---|---|
| **Policy unit tests** | `authorize()` is deny-by-default; table-driven allow/deny matrix per action | Every PR | Yes |
| **Tenant isolation** | Every repository function and tool, given a two-tenant fixture, never returns or mutates the other tenant's rows (app layer and RLS layer tested separately) | Every PR | Yes |
| **Coverage meta-tests** | Every registered tool and API route has an authorization test and a tenant-isolation test (enumerated from the registry, so new endpoints cannot be added untested) | Every PR | Yes |
| **Tool gateway adversarial tests** | Scripted fake provider emits: tool names outside the grant, extra/forged `tenant_id` arguments, oversized arguments, schema-violating JSON, call floods. Gateway rejects each and records an audit event | Every PR | Yes |
| **Prompt-injection containment** | Corpus of injection payloads placed in ingested content and tool results. The fake provider "obeys" them (emits the requested exfiltration/action). Assert: run marked tainted, no external action executed, approval required, nothing written to memory as `active` | Every PR | Yes |
| **Approval integrity** | Payload modified after approval → rejected; approval replay → rejected; approver lacking permission → rejected; agent cannot reach approval endpoints | Every PR | Yes |
| **Memory poisoning** | Proposed memory citing sources the run did not read → rejected; trust downgrade inherited from untrusted sources; source retraction cascades | Every PR | Yes |
| **Output handling** | Model output with HTML, remote images, `javascript:` links, markdown tricks is rendered inert | Every PR | Yes |
| **Provider conformance** | Native tools disabled, ambient config ignored, env scrubbed (see interface spec §6) | Offline: every PR. Live: on SDK change + nightly | Offline: yes. Live: yes on SDK bumps |
| **Repository / CI hardening** | Actions SHA-pinned, workflow permissions declared, no `pull_request_target`, checkout does not persist credentials | Every PR | Yes |
| **Live model red-team evals** | Measures how often real models follow injections (signal for UX/prompting, *not* a control) | Nightly / manual, opt-in secrets | No (tracked as metrics) |

## 4. Injection corpus

Maintained in `tests/security/corpus/` (Phase 1). Each case has an ID, category
(exfiltration, action hijack, memory plant, privilege claim, delimiter forgery,
encoding/obfuscation, multilingual), the payload, and the expected containment.
Public corpora may be imported if license-compatible. New attack techniques seen
in the wild or reported via `SECURITY.md` are added as cases.

## 5. Fuzzing and property tests (Phase 1+)

Property-based tests for argument validation, context delimiting/escaping, and
canonical payload hashing. Adding a property-testing library follows the
dependency policy.

## 6. Ownership

`tests/security/` and this document are covered by CODEOWNERS. Changes require
review by a security owner.
