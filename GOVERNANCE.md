# Governance

## Maintainers

| Maintainer | Role |
|---|---|
| @avibpy | Founder, sole maintainer, security owner |

KeepTabs currently has **one maintainer**. Independent human review of the
maintainer's own changes is therefore not yet possible. This document states how
that is handled honestly, and what changes when a second maintainer joins.

## Phase A — sole maintainer (current)

### Branch protection for `main` (recommended; not yet applied)

These settings are *proposals*. Nothing has been changed in GitHub; the owner
applies them after review.

| Setting | Value | Why |
|---|---|---|
| Require a pull request before merging | On | All changes go through CI and leave a review record |
| Required approvals | **0** | GitHub does not let authors approve their own PRs; requiring ≥1 would permanently block the sole maintainer |
| Require review from Code Owners | **Off** | Same reason; turned on in Phase B |
| Required status checks | `CI required`, `Security required`, `CodeQL required` | The gate jobs fail closed when any job fails, is skipped, or is cancelled |
| Require branches to be up to date | On | Checks run against the merged result |
| Block force pushes and deletion of `main` | On | Protects history and the audit trail of changes |
| Require linear history | On | Simple, reviewable history |
| Do not allow bypassing the above settings | On (include administrators) | Required checks must apply to the maintainer too |

If a required check is broken by something outside the repository (e.g. a GitHub
service outage), the maintainer may temporarily relax protection as repository
admin, but must open an issue first stating why, merge only the blocked change, and
restore protection immediately. Never relax protection to merge a change whose own
checks fail.

Outside contributors have no write access, so their PRs can only be merged by the
maintainer, who reviews them. CODEOWNERS still requests the maintainer's review
automatically.

Also recommended: enable private vulnerability reporting, secret scanning with push
protection, Dependabot alerts, and code scanning default settings off (the CodeQL
workflow is used instead).

### Compensating controls for self-merged changes

For PRs by the maintainer that touch security-sensitive paths (listed in
`.github/CODEOWNERS`), before merging:

1. Complete the PR template's security checklist.
2. Run an **independent AI security review** using
   [`docs/security/independent-review.md`](docs/security/independent-review.md), with a
   different provider from the one that helped write the change where practical, and
   record the outcome in the PR.
3. Wait for all three gate checks to pass; never merge on pending or skipped checks.
4. Do not merge security-sensitive changes on the same day they were written unless
   they fix an actively exploited issue.

These are self-enforced. They reduce, but do not replace, independent review. This
residual risk is recorded as accepted in
[`docs/security/phase0-security-review.md`](docs/security/phase0-security-review.md) §12.

## Phase B — two or more maintainers

Triggered when a second person is granted maintainer (write) access. Within one week:

1. Add the new maintainer to `.github/CODEOWNERS` for security-sensitive paths
   (`/.github/`, `/tests/security/`, `/tests/conftest.py`, `/docs/security/`,
   `/docs/specs/`, `/pyproject.toml`, `/uv.lock`, governance files).
2. Change branch protection:
   - Required approvals: **1**.
   - Require review from Code Owners: **On**.
   - Dismiss stale approvals when new commits are pushed: **On**.
   - Require approval of the most recent reviewable push: **On** (prevents an author
     from pushing after approval).
   - Require conversation resolution: **On**.
3. Remove the "independent AI review" requirement as a *substitute* for human review
   (it may remain as an additional check).
4. Record the change as an ADR.

Emergency fixes in Phase B: a maintainer may merge with one approval from any other
maintainer; there is no admin bypass.

## Decision making

- Architecture and security-relevant decisions are recorded as ADRs (`docs/adr/`).
- Until Phase B the maintainer decides; after Phase B, security-sensitive ADRs need
  agreement from at least two maintainers.

## Releases and publishing

No packages, images, or releases are published, and no repository settings are
changed, without an explicit decision by the maintainer.
