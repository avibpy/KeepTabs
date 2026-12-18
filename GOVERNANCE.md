# Governance

## Maintainers and current phase

| Maintainer | Role |
|---|---|
| @avibpy | Founder, sole maintainer, security owner |

There is one maintainer. Their own changes have no independent human reviewer.
AI review is useful additional evidence, not a substitute for that independence.

The owner formally closed Phase 0 and authorized Phase 1 on 2026-12-14, accepting
the repository-enforcement evidence recorded in PR #1 and the documented
push-protection bypass limitation for solo-maintainer development, subject to
reviewing bypass alerts. The restricted revision 3 architecture remains frozen;
see the [Phase 1 plan](docs/phase1-plan.md). This records owner acceptance, not a
new independent verification of platform settings. Historical review/checklist
records below and in `docs/security/` retain their original evidence scope.

## Phase A — proposed main protections

No GitHub settings were changed or verified by revision 3. The owner must explicitly
authorize application and verification of these settings. Record actual evidence
in [repository-enforcement.md](docs/security/repository-enforcement.md).

| Setting | Required proposal |
|---|---|
| Pull requests | Required, including maintainer changes |
| Approvals / code owners | 0 required approvals; mandatory Code Owner review off while sole maintainer, because authors cannot approve themselves |
| Required workflow gates | CI required, Security required, CodeQL required; expected GitHub Actions source where configurable |
| CodeQL vulnerability results | Separately require CodeQL code-scanning results: High+ security alerts and Errors block merge; analysis success alone is insufficient |
| Freshness | Require up-to-date merged-result checks |
| History | Block force pushes/deletion of main; linear history |
| Bypass | No bypass, including administrators |

The three custom gates test dependency-job execution. They do not establish clean
CodeQL findings, and they cannot authenticate workflows/tests modified by a PR.
Use a CodeQL scanning ruleset with explicit thresholds, or the actual observed
CodeQL vulnerability-results check with equivalent enforcement. Verify with
authorized synthetic cases; do not assume a particular displayed check name.

All current job/check names must be unique, including expanded matrix checks.
Tests guard declared names; actual emitted checks must also be inspected.
Pending, missing or skipped mandatory results are not acceptable merge evidence.

Outside contributors have no write access; the maintainer must review their PRs.
CODEOWNERS requests review but, with required-owner review off, does not enforce
an independent approval. Document this limitation honestly for every contributor.

Private vulnerability reporting, secret-scanning push protection, Dependabot
alerts and advanced CodeQL analysis are also recommended. Actual availability
and configuration require owner verification; this document does not enable them.

## Security-sensitive changes

For changes to paths covered by .github/CODEOWNERS:

1. Complete the PR security checklist and map relevant invariants/tests.
2. Review workflow, dependency, collection and agent-configuration changes as code.
3. Obtain an independent AI review using the disposable inert-snapshot
   [procedure](docs/security/independent-review.md), with a different provider
   where practical. Record the raw result and exact reviewed revision.
4. Wait for all required execution and vulnerability-result checks on the current
   revision. A green custom CodeQL gate is not enough.
5. Do not merge security-sensitive changes the day they are written unless fixing
   an actively exploited issue. This and AI review remain self-enforced.

A service outage is not grounds to weaken a failing change's protections. Any
temporary admin relaxation needs an issue stating the cause, explicit owner
authorization, narrowly bounded use and immediate restoration. It invalidates
any claim that protections were continuously enforced during that window.

## Phase B — a second maintainer

Within one week of granting another maintainer write access:

1. Add independent owners for governance, workflows, tests, dependencies and design.
2. Require one approval and Code Owner review; dismiss stale approvals, require
   approval of the latest reviewable push and resolve conversations.
3. Keep checks, vulnerability-result thresholds and no-bypass protections.
4. Record the transition in an ADR. AI review remains supplementary.

## Decisions and publication

Record security/architecture decisions in ADRs. The revision 3 scope is frozen;
no deferred capability is activated by its old design. The exact settings and
separate configuration/behavioral evidence checklist are in
`docs/security/repository-enforcement.md`.

No push, PR creation/merge, release, publishing or repository-settings change is
authorized merely by this document. Those require explicit human authorization.
