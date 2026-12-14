# 0001. Revision 3: agent memory layer, reduced MVP

- Status: Accepted scope — architecture frozen; Phase 0 exit conditions pending
- Date: 2026-12-14

## Context

The independent security review of revision 2, commit `207a96c`, returned FAIL
with 13 findings. The owner accepted that verdict and directed scope reduction.
Keeping managed harnesses and external execution would add risks and operational
work unrelated to KeepTabs' primary purpose as persistent agent memory.

## Decision

The MVP only serves authenticated external agents and accepts private untrusted
text submissions. It does not invoke models or require provider keys. Use one
application, established authentication and PostgreSQL. Treat authorization,
provenance and explicit disclosure as server-enforced invariants.

Defer managed execution/adapters, autonomous actions, consequential approvals and
dispatch, organization-wide ingestion, complex attachments, automatic fetching,
vectors, response caches and external audit anchoring. Hash chaining is also
deferred; retain an append-only metadata audit design.

Supersede revision 2 decisions D1-D17 wherever they imply those capabilities are
implemented or supported. Preserve default deny, server-bound identities,
untrusted output, tenant isolation, provenance and attributable mutation.

## Alternatives considered

Hardening multiple agent runtimes, deploying an approval/execution service or
building generalized metadata-fetch infrastructure could address future risks,
but does not advance the reduced MVP. No such infrastructure is introduced.

## Consequences

Unverifiable external provenance cannot justify wider publication. Current source
authorization and transitive restrictions remain mandatory for server-derived
records. Client compatibility is unverified until actual client smoke tests pass.
CodeQL results enforcement still requires explicit owner action and verification.
Phase 1 remains blocked; this ADR is not independent security approval.
