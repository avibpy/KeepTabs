# Four-PR publication preparation

Publication is **not authorized**. This procedure prepares local artifacts only;
no push, remote PR, merge, tag or repository-setting change is performed.

| Order | Head | Review base | Boundary |
|---|---|---|---|
|1|`keeptabs/slice-1` (`115feae`)|`main`| Foundation, OIDC, sessions, private workspace |
|2|`keeptabs/slice-2` (`4cf21a7`)|`keeptabs/slice-1`| Durable private inbox |
|3|`keeptabs/slice-3` (`5cfb16b`)|`keeptabs/slice-2`| Record organization |
|4|`keeptabs/slice-4` (contains `5cb0407`)|`keeptabs/slice-3`| BYOA MCP plus alpha closure/setup/evidence |

Readiness follows Slice4; it does not squash/rewrite or move the lower three
accepted boundaries. The current Conductor branch name is preserved. Draft
[PR bodies](../pull-requests/) describe each slice against its own dependency.

After committing the reviewed source and fast-forwarding the local Slice4 ref:

```sh
uv run --no-sync python scripts/prepare_pr_stack.py
```

The helper requires a clean working tree, asserts lower commit identities and
ancestry, and writes `.context/publication/`: four binary diffs, four PR bodies,
manifest with exact commits/hashes, a verified full-history Git bundle, and
`owner-publication-commands.txt`. It runs no network mutation. The bundle supports
an offline checkout using the quickstart. It contains committed source only,
never `.context/` credentials or measurements' raw native traces.

Before owner-authorized publication, compare remote main with the manifest base;
if it moved, review the impact rather than silently changing accepted boundaries.
Once the owner explicitly authorizes publication, use the prepared commands in
order and require normal remote CI, security enforcement and human review for
each PR. Publication authorization does not authorize merging. Retarget dependent
PRs deliberately as their bases land; do not flatten the review boundaries.
Conductor should display the top PR's branch after any future remote PR creation.

The Java exception and local/synthetic restrictions apply to the entire stack.
No bundle, PR title or green local check lifts them.
