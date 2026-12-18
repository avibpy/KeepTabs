Independent static AI review, 2026-12-18. Existing Claude Code 2.1.352, inert supplied text, tools/MCP disabled. This is review evidence, not independent execution or human approval. Verbatim reviewer answer below; finding disposition and final verification are in the alpha-readiness report.

# Slice 5 integration review: PASS WITH CONDITIONS

This is a static review of the supplied text only. Nothing was executed, and no claim below depends on the reported green results.

I found **no blocker for local synthetic daily use**. The browser-only canonical mutation path holds up. Proposal CAS, lock ordering, atomic content-free audit and RLS also hold up. The DNS fix fails closed and frees DB locks as described. The conditions below fix places where the docs or claims overstate the guarantees, plus one small post-commit window.

**Time limit on daily use.** The Java exception expires on 2026-12-31, which is 13 days after this review date. No reviewed successor digest exists yet. Plan for local startup to refuse after that date.

---

## Findings

### F1 (Medium): `propose_*` can return an error after the proposal has already committed

- **Location:** `src/keeptabs/mcp/gateway.py`, `Gateway.execute`.
- **What happens:**
  - For `ProposeRecord`/`ProposeUpdate`, `ProposalService.submit` commits in its own transaction.
  - That transaction includes the post-work reauthorization in `RecordService.transaction`.
  - `execute` then opens a **second** final-delivery transaction with `Action.PROPOSE`. It runs a fresh introspection, `resolve_mcp(proposing)` and `audit_mcp_read` with empty arrays.
  - If that second step fails, the proposal stays committed but the client receives `DENIED` or `UNAVAILABLE`, with no receipt ID. Causes include a revocation that lands between the two transactions, AS/DNS stall or `AuthenticationBusy`, or a DB error.
- **Consequence:**
  - An agent or user reading an explicit error will reasonably resubmit, creating an unseen duplicate.
  - The docs' "preserve receipt ID" step cannot apply, because no receipt was returned.
  - The DNS/PG test only proves rollback of the *submit* transaction. It does not cover this gateway path.
  - The second transaction also writes a misleading `mcp.read_delivered` event for a proposal.
- **Existing mitigation:**
  - Intake is documented as at-least-once.
  - The "Uncertain submission / duplicates" troubleshooting row exists.
  - The browser shows pending proposals, and the duplicate is newest-first.
- **Smallest correction:** for `Action.PROPOSE`, return the receipt directly after `submit`. Its transaction already reauthorized before commit, and the receipt reveals only the caller's own new ID.
  - Minimum alternative: add a doc line in `workflows.md` and `troubleshooting.md`: "a `propose_*` error does not prove nothing was stored; check pending proposals before retrying."
- **Blocks:** broader readiness only.

### F2 (Low): The worker "retains admission until OS cleanup ends" only for up to 300 seconds

- **Location:** `src/keeptabs/mcp/deadline.py` and `tokens.Introspector.verify`.
- **What happens:**
  - HTTPX/anyio resolves names through `loop.getaddrinfo`, which runs on the *event loop's default executor* inside the `asyncio.run` started in the worker.
  - The slot is correctly released only after `asyncio.run` returns.
  - However, on Python 3.12, `asyncio.run` calls `shutdown_default_executor` with `THREAD_JOIN_TIMEOUT = 300 s`. After that it warns and returns while the resolver thread is still blocked.
- **Consequence:**
  - If an OS resolver hangs for longer than 300 s, the slot frees and a new exchange can start, leaving behind a still-blocked thread.
  - Leaked threads grow by up to about 4 per 300 s for as long as the hang lasts.
  - Each in-flight exchange also uses 2 threads, not 1.
  - Real resolvers usually give up much sooner, and the default reference issuer is the IP `127.0.0.1`, so this code path is not used by default.
- **Correction (either):**
  - Document the 300 s cap and the two threads per slot in `troubleshooting.md`.
  - Or refuse admission while the worker's loop executor still has live threads.
- **Blocks:** neither. This is documentation accuracy for broader readiness.

### F3 (Low): The deadline applies to each AS exchange, not to each request

- **Location:**
  - Wording: `docs/alpha/troubleshooting.md` ("fails closed within the caller deadline").
  - Code: the `RecordService.transaction` and `Gateway` flow.
- **What happens:**
  - One tool call performs several introspections in sequence: `BearerVerifier`, then `prepare` and a final check per transaction, then `audit_failure`.
  - Each timed-out exchange keeps its slot, so a single request can consume up to 4 × 5 s ≈ 20 s before getting `AuthenticationBusy`.
  - `AuthenticationBusy` maps to `AccessDenied`, which becomes 401 from `BearerVerifier`. That 401 may prompt native re-authentication when the AS is merely slow.
  - The fail-closed behaviour and lock release are correct. Only one exchange ever runs inside a DB transaction, and it is bounded at 5 s, which is less than the 7 s revocation `lock_timeout`.
- **Correction:** reword the doc to "each AS exchange is bounded at 5 s; a request may take up to roughly 20 s before refusing."
- **Blocks:** neither.

### F4 (Low): The pending-proposal list is capped at 20 with no pagination

- **Location:** `ProposalService.listing` (`LIMIT 20`) and `AgentPanel`.
- **What happens:**
  - The manual deduplication guidance assumes every pending payload can be reviewed and deleted.
  - Only the 20 most recent proposals are visible. Older ones still hold payloads and count toward the per-connection limit of 1000.
  - Fresh duplicates are newest-first, so normal reconciliation still works.
- **Correction:** add a doc note in `workflows.md` saying only the 20 most recent pending proposals are shown and the user should clear them to reach older ones. Pagination is out of scope.
- **Blocks:** neither.

---

## Verified, with no finding

- **Canonical boundary:**
  - MCP is limited to READ/PROPOSE in `RecordService.transaction`.
  - `accept` checks `channel` both in Python and in `accept_proposal`, and `bind_proposal_source` also requires the browser channel.
  - Restrictive RLS `WITH CHECK` keeps records and versions browser-only.
  - Runtime has only `UPDATE(id)` on proposals, and `guard_proposal_identity` blocks identity changes.
  - No MCP approval path exists, and there are exactly six tools.
- **Duplicates and conflicts:**
  - A repeated accept re-reads under `FOR UPDATE`, sees `accepted_record_id`, and returns 409.
  - Concurrent update proposals serialize on the target `FOR UPDATE`, and the loser's `_change` raises a CAS conflict. No extra version is created.
  - `idempotent_hint=False` for `propose_*`.
  - The docs describe intake as at-least-once with no content deduplication, which is honest (subject to F1).
- **Locks:**
  - Submit takes connection, then record (share).
  - Accept takes record, then proposal, and reads connections without locking.
  - Grant takes connection, then record.
  - I found no inverted cycle.
- **Identity, scope and tenant:**
  - `resolve_mcp` intersects active user, workspace, enabled policy, the non-revoked connection for the exact client, `iat ≥ consent`, token scopes, connection scopes and tenant policy on every decision.
  - The final check re-introspects live.
  - Foreign identities and missing policy deny.
  - Logout revokes only the browser session.
  - A bearer token has no effect on browser routes.
- **Audit and history:**
  - Proposal, acceptance and record audit rows are written in the same transaction and contain no content.
  - Version rows are insert-only.
  - Purging a record cascades to proposal payloads atomically.
- **DNS fix:**
  - The slot is acquired without blocking, and the queue is bounded by slots equal to `max_workers`.
  - A `done_callback` releases the slot after `asyncio.run` exits, including on cancel.
  - Late results are dropped. The worker does no DB work and there is no cache or fallback.
  - The PG test genuinely proves rollback and that revocation is not blocked while the resolver is held.
- **`client-config`:**
  - It only prints output and contains no secrets.
  - It requires a loopback origin and the fixed clients and callbacks.
  - `--proposals` only adds a requested scope. Policy and consent still gate it.
- **`readiness.py`:**
  - It checks the exact single pinned image and that the date is on or before 2026-12-31 UTC.
  - It runs on `setup`, `setup-mcp` and `run`.
  - It does not stop running containers, and the docs say so.
- **`manage enable-mcp`:**
  - With workspace context set, it fails before any write when no workspace exists, without auto-provisioning.
  - The test asserts that no policy row was created.
- **`prepare_pr_stack.py`:**
  - The three lower refs are pinned, ancestry is checked (including `5cb0407`), and hooks/fsmonitor/external diff are disabled.
  - It runs no push or PR command. It writes only a text file of owner commands.
  - Operational note: the clean-tree check requires `.context/` to be git-ignored, otherwise a second run fails.

## Remaining owner gates (unchanged)

- Human review, remote CI and enforcement, and publication authorization.
- Final full-check, browser and native measurements.
- The Java exception retires only with a reviewed image that includes the vendor CA-store correction.
