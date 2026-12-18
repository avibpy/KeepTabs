# Architecture Decision Records

Significant decisions — especially those affecting trust boundaries, security
controls, data handling, providers, or dependencies — are recorded here.

Revision 3 scope is accepted and frozen in
[0001-revision-3-scope.md](0001-revision-3-scope.md), superseding inconsistent
revision 2 decisions D1–D17. The owner closed Phase 0 and authorized Phase 1 on
2026-12-14; see the [execution plan](../phase1-plan.md) for the acceptance record.
New ADRs supersede or extend the accepted baseline.

- [0002: Phase 1 browser authentication](0002-phase1-authentication.md) — Owner accepted;
  Configured OIDC, reference Keycloak, Authlib and server-side sessions; Slice 1 implemented.

## Process

1. Copy `0000-template.md` to `NNNN-short-title.md` (next number).
2. Open a PR with status `Proposed`.
3. On merge, status becomes `Accepted`. Superseded ADRs are kept and marked `Superseded by NNNN`.
