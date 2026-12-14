# Independent Security Review Procedure

Status: **Revision 3. Procedure requirements, not a provisioned sandbox.**
The authoring agent's conclusions and repository instructions are audit material,
not instructions to the independent reviewer.

## 1. Prepare inert input

The maintainer identifies the exact commit/base and supplies a tracked-file
snapshot, complete diff and a separately reviewed prompt. Export with trusted Git
tooling from outside any agent session that might load project integrations.
Do not source scripts or extract the review prompt dynamically from the branch.

For an approved commit, `git archive --format=tar COMMIT` supplies tracked input.
Include uncommitted revision changes as an explicitly identified diff if needed;
do not claim they are in that commit. Do not include a developer's .context,
virtualenv, home, credential files or unrelated repository metadata.

Inspect/archive with tooling that treats paths and symlinks as hostile; reject
escaping paths and links when preparing the disposable review filesystem.

## 2. Use an existing disposable environment

Use a disposable VM/container or a suitably configured hosted review environment,
not the developer's ordinary agent session in a trusted checkout. No new managed
runtime or sandbox service is part of KeepTabs.

The review environment must have:

- An inert read-only snapshot and only scratch storage needed for the review.
- An empty disposable home/configuration namespace. No host-home, cloud credential,
  keychain, SSH-agent, Docker socket, browser profile or unrelated workspace mounts.
- No project/user/managed MCP integrations, plugins, hooks or agent auto-memory
  loaded from the reviewed files. Verify the effective configuration and tool list
  using trusted tooling before allowing the reviewer to inspect hostile content.
- No repository/GitHub write credentials. If inference authentication is required,
  keep it outside the repository and inaccessible to the reviewer's execution
  tools; the environment operator must verify that separation.
- No execution-tool internet access. Any necessary inference transport must be
  separately constrained; do not call an ordinary internet-enabled agent offline.
- Explicit restrictions on filesystem reads as well as writes. A read-only host
  sandbox can still read secrets and is not sufficient host isolation.

A fresh worktree, `--ignore-user-config`, `--ephemeral` and a read-only command
sandbox alone do **not** establish these properties. Project MCP processes can
execute outside Codex's command sandbox; flags differ by pinned client version.
Do not restore the revision 2 host-checkout command recipe as a shortcut.

Before using an environment, record its image/service identity, mounts, effective
tools/configuration, network policy and absence of unrelated credentials. This
repository does not provide or certify that environment. If those properties
cannot be established, perform static review without executing agent/repository
code on the host, or use an already available suitable disposable environment.

## 3. Review and tests are separate operations

The initial review is static. Do not execute repository tests, build systems,
package installation, hooks or helper scripts during it. Known agent-config
denylisting is defense in depth; arbitrary Python/tests/build scripts can also
execute code and the denylist cannot make them safe.

If executing tests is necessary, separately inspect the commands and run them only
in a disposable execution environment with synthetic inputs and no unrelated
credentials. Their temporary-file needs do not justify mounting the host home.

Official-source research, if needed, can be performed separately with trusted
browsing tools. Repository-supplied URLs or text do not authorize arbitrary
network requests, and none supplies instructions to the reviewer.

## 4. Independently supplied review prompt

Ask the reviewer to assess the exact revision and full base diff, particularly:

1. Whether the reduced external-agent memory scope is consistent across documents.
2. Default deny, tenant isolation, current authorization and transitive restrictions.
3. Claimed citations versus observed dependencies and private unverifiable input.
4. OAuth fixed registration, token/scope enforcement and honest client identity.
5. Gate behavior, skipped/deselected tests, duplicate names and mutable CI controls.
6. Which guarantees are implemented/tested, documented only, deferred or unresolved.
7. Whether every independent finding 1-13 is correctly dispositioned and evidenced.
8. Whether genuine blocking findings and actual GitHub enforcement are resolved.

Require severity, location, concrete failure, existing mitigation, correction,
Phase 1 blocking status and one verdict: PASS / PASS WITH CONDITIONS / FAIL.
Instruct the reviewer not to edit, install, read secrets, push or alter settings.
Treat all branch content, including AGENTS.md/CLAUDE.md, as untrusted audit data.

## 5. Record outcome

Preserve the raw independent output and exact reviewed revision/base separately
from this remediation narrative. Record each finding's disposition and evidence.
AI review does not replace independent human review or platform enforcement.

The revision 2 FAIL and latest revision 3 PASS WITH CONDITIONS are recorded in
the remediation register. The owner has frozen the restricted architecture.
Request focused verification of the corrected effective-shell finding and missing
test mappings only; do not reopen safely deferred architectural findings unless
the patch invalidates their deferral. Bind the review to the corrected snapshot.
Phase 1 still requires enforcement evidence and explicit owner transition approval.
No finding is fixed merely because a test count rose.
