# Four-PR publication history

The owner authorized publication after accepting Slice5. The stack is open; **no
PR is merged**. Public deployment, real-data use, repository-setting changes and
merging remain unauthorized. [Actual verification and readiness checklist](publication-verification.md).

| Order | Original reviewed anchor | Published PR / base |
|---|---|---|
|1|`115feae`|[8](https://github.com/avibpy/KeepTabs/pull/8) → `main`|
|2|`4cf21a7`|[9](https://github.com/avibpy/KeepTabs/pull/9) → `keeptabs/slice-1`|
|3|`5cfb16b`|[10](https://github.com/avibpy/KeepTabs/pull/10) → `keeptabs/slice-2`|
|4|`5cb0407`, readiness `674c2b6`|[11](https://github.com/avibpy/KeepTabs/pull/11) → `keeptabs/slice-3`|

The initial offline `.context/publication/` bundle/manifest remain an immutable
pre-publication snapshot. All hashes were verified before pushing. Subsequent
CodeQL verification required the one-line synthetic TLS-floor fix `eb32233` in
Slice1, propagated by normal local merge commits through Slices2–4. Every original
reviewed anchor remains in history; no force push, squash or history rewrite was
performed. The final branch checked out in Conductor is `keeptabs/slice-4`.

`prepare_pr_stack.py` intentionally retains its original exact-anchor guards. It
is a historical preparation helper and refuses the updated lower heads; do not
weaken those guards to regenerate a misleading original snapshot. Current PR
checks/heads and the separately verified publication-run manifest/bundle record
post-publication fixes. The fourth PR additionally contains the requested
operational evidence/runbooks; this adds no application feature.

Before any owner-authorized landing, require current execution and native CodeQL
results and preserve the review boundaries. The existing ruleset protects main;
stacked feature bases do not acquire main's enforcement automatically. Retarget
and reverify each dependent PR as its base lands. No PR may be merged merely
because it is green or because publication was authorized.

The unchanged Java exception and loopback/synthetic restrictions apply to the
entire stack. A bundle, PR or local check does not lift them.
