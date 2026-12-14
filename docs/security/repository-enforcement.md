# Repository Enforcement — Owner Configuration and Verification

Status: **PREPARED, NOT APPLIED OR VERIFIED. Phase 0 exit remains pending.**
No push, PR, merge, publication or GitHub setting change is authorized by this
document. Apply settings and run remote tests only after explicit owner approval.
The restricted BYOA architecture is frozen.

## 1. Exact proposed GitHub configuration

In Settings -> Rules -> Rulesets, create an **Active** branch ruleset named
`KeepTabs main security`, targeting the literal `main` branch without exclusions.
Keep its bypass list empty: no owner/admin-role, team, app or deploy-key exception.
An administrator can still edit rulesets; do not claim protection against that.

| Rule / setting | Required value |
|---|---|
| Require a pull request before merging | On |
| Required approving reviews | 0 while there is one maintainer; authors cannot approve their own PRs |
| Require review from Code Owners | Off during sole-maintainer phase; owner manually reviews external PRs |
| Require status checks | On |
| Require branches to be up to date before merging | On (strict/current merged-result checks) |
| Required check `CI required` | Expected source: GitHub Actions |
| Required check `Security required` | Expected source: GitHub Actions |
| Required check `CodeQL required` | Expected source: GitHub Actions; this is analysis execution only |
| Block force pushes | On |
| Restrict deletions | On |
| Require linear history | On |
| Restrict updates | Off; PR/check requirements govern updates without creating an unmergeable empty-bypass rule |
| Require code scanning results | On, tool **CodeQL** |
| CodeQL Security alerts threshold | **High or higher** (High and Critical block) |
| CodeQL Alerts threshold | **Errors** |
| Ruleset enforcement | Active, not Evaluate or Disabled |

Select check contexts from actual emitted check runs after an authorized first
PR/run. The three gate names must be unique, and their observed source must be the
GitHub Actions app. Record the observed app ID rather than inventing one or
selecting Any source. Analysis matrix names are `Analyze (python)` and
`Analyze (actions)`; they must also remain unambiguous.

Use the committed advanced CodeQL workflow; do not additionally activate duplicate
default setup. The native CodeQL results rule is separate from the analysis gate.
If a required feature/source selector is unavailable, leave its acceptance item
unresolved; do not replace vulnerability results with analysis-job success.
A pre-existing classic protection rule must not introduce an unintended bypass;
if classic protection is retained, include administrators and disable bypass.

References: [GitHub rules](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)
and [CodeQL result thresholds](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/manage-your-configuration/set-merge-protection).

## 2. Repository security settings

Under Settings -> Security and quality -> Advanced Security, verify availability
and enable the following; do not assume public-repository defaults are sufficient.

| Feature | Required setting / evidence |
|---|---|
| Private vulnerability reporting | Enabled; the private Report a vulnerability form is available |
| Secret Protection / secret scanning alerts | Enabled; record the effective secret-scanning state and alert access |
| Push protection | Enabled explicitly, separately from scanning |
| Push-protection bypass | If delegated bypass is available, restrict approval to the owner/designated security reviewer; otherwise document the platform's bypass behavior and audit bypass alerts |
| CodeQL | Advanced setup using the committed workflow, with native results enforcement above |
| Dependabot alerts | Enabled; keep committed update configuration |

Private reporting is a public-repository feature; secret/code scanning availability
also depends on visibility and plan. Record the actual repository capabilities.
Do not claim push protection blocks every secret or that a documented bypass
option is impossible.

Sources: [private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository),
[secret scanning](https://docs.github.com/en/code-security/how-tos/secure-your-secrets/detect-secret-leaks/enable-secret-scanning),
[push protection](https://docs.github.com/en/code-security/how-tos/secure-your-secrets/prevent-future-leaks/enable-push-protection).

## 3. Configuration evidence is not behavioral evidence

Configuration evidence consists of dated effective-rule exports/screenshots,
repository visibility/plan, bypass actors, thresholds, check sources and feature
states. Inspect all applicable rules, not just a proposed settings file.

Behavioral evidence consists of actual run/PR results tied to an exact head/base
SHA, including merge-block reasons. A green run, a screenshot of a toggle, a
local test result or a successful SARIF upload alone does not prove merge blocking.
Record the two evidence classes separately.

| Acceptance item | Configuration evidence | Behavioral evidence | Current state |
|---|---|---|---|
| PR-only updates and no configured admin bypass | Effective main rules/bypass export | Authorized non-bypass attempt is rejected; do not alter main for the test | Unverified |
| Required names and expected app sources | Observed check contexts/app IDs | Current PR accepts required results only from expected source | Unverified |
| Failed/skipped/cancelled dependencies | Required gate rules | Gate rejects actual adverse run; merge blocked | Local gate cases only |
| Missing/skip-ci results | Required check rules | Authorized PR remains blocked when mandatory results are absent | Unverified |
| Current branch/base | Strict freshness rule | New head/base revision invalidates stale acceptance | Unverified |
| Force-push/deletion protection | Main rules and no bypass entries | Record rejected validation or explicitly mark destructive probe not performed; do not force-push/delete main | Unverified |
| CodeQL vulnerability results | CodeQL tool, High+ security, Errors | Successful analysis plus failing vulnerability results and blocked merge | Unverified |
| Private reporting | Enabled state | Authorized test account can reach private form; no public issue or fake advisory required | Unverified |
| Secret scanning/push protection | Effective enabled/bypass states | Isolated documented nonfunctional test specimen only; never use a live credential | Unverified |
| Final revision and focused review | Exact commit/snapshot and raw report | Corrected local checks plus focused verification accepted | Pending final record |
| Dependencies and transition | Owner accepts pinned dev dependencies and scope | Explicit owner approval of Phase 1 transition | In-principle dependency approval only |

A disposable repository may test rule semantics safely, but its results are not
evidence that KeepTabs main has the same effective configuration. Identify that
limitation rather than labelling mirror results as main enforcement.

## 4. Isolated CodeQL enforcement test — owner authorization required

Do not introduce deliberately vulnerable code into public main. Do not deploy or
execute a vulnerable application. Do not weaken production protections to test.

1. Prefer an existing suitable disposable validation repository with a clean base,
   identical workflow and proposed rules. Private use requires matching CodeQL
   plan support; if unavailable, record that constraint rather than silently
   making an unrelated public repository.
2. If the owner instead authorizes a direct KeepTabs enforcement probe, use a
   dedicated non-deploy validation branch and an **unmerged draft PR**. Keep main
   clean. Disable auto-merge and never merge the synthetic fixture.
3. Use a known static CodeQL regression specimen with an expected High/Critical
   security finding under the configured query suite. Put it outside import,
   application and pytest execution paths; all data is fake. Do not add runtime
   dependencies. Verify the fixture is detected before interpreting a green run.
4. Run analysis/upload and inspect the separate native vulnerability-result rule.
   Preserve the analysis-success result, detected query/severity, failing result
   check and merge-block reason on the same head/base revision. Prefer other
   mandatory checks green; do not suppress them to force a desired outcome.
5. Missing detection, unavailable analysis or failure of some other job is
   inconclusive for this particular rule. Do not infer enforcement from it.
6. Close the draft PR without merging. Remove the fixture only through the
   authorized validation-branch cleanup; never copy it into main or this remediation
   branch. Retain sanitized metadata/results and effective-rule evidence.

No fixture, validation branch, PR, repository or setting is created by this task.
Any later remote verification needs separate owner authorization.

## 5. Push/PR preparation and Phase 0 exit

The workspace branch remains `avibpy/keeptabs-architecture-security-review`;
the PR base is `main`. No branch rename is needed. Prepare a clean local commit
only when explicitly authorized, and record its exact SHA. If changes remain
uncommitted, report HEAD as the base and bind the reviewed working tree separately;
do not imply HEAD contains the correction.

Before any owner-authorized push/PR: inspect the complete diff against origin/main,
confirm no product code or secrets, rerun final checks for any changed inputs, and
carry forward the focused review and snapshot identity. A proposed PR description
is prepared locally under .context; it is not an opened PR.

Phase 0 completes only after the finite local/focused-review conditions,
repository enforcement evidence and final dependency acceptance are recorded,
and the owner explicitly approves the transition to Phase 1. Product security
implementation and live client acceptance remain later gates already defined in
the frozen contract.
