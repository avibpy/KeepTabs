Independent static AI follow-up review, 2026-12-18. Claude Code 2.1.352, tools/MCP disabled. Verbatim response; subsequent event-order/recovery test strengthening and documentation disposition are recorded in the alpha-readiness report. No independent execution or human approval claimed.

# Slice 5 focused follow-up review: PASS WITH CONDITIONS

This is a static review of the supplied text only. Nothing was executed, and the green results you reported are not relied on. I reviewed only the F1–F4 resolutions.

**Local synthetic daily use is not blocked.** It remains time-boxed by the unchanged Java exception, which expires 2026-12-31, 13 days from today. The prior owner gates still stand: human review, remote CI and enforcement, owner publication authorization, and final full-suite and native measurements.

## F1: Resolved

- **Code:** For `propose_record` and `propose_update`, `Gateway.execute` now returns the receipt straight after `ProposalService.submit`.
  - `RecordService.transaction` still reauthorizes at entry and again after the work, before commit (`service.py` `transaction`, after the `yield`).
  - Rollback and atomicity are unchanged.
  - The receipt contains only the caller's new proposal ID and constant labels. No target content is disclosed, so skipping the delivery recheck reveals nothing.
  - No `mcp.read_delivered` event is written for proposals any more.
  - Read paths still lock and recheck each observed version and call `audit_mcp_read`.
- **Test:** `test_alpha_receipt.py` tells the two designs apart. The old second transaction would have made introspection calls 3 and 4, and both would now be denied. The test also asserts the event list is exactly `["proposal.submitted"]`, which rules out any delivery event.
- **Docs:** `workflows.md` and the troubleshooting "Uncertain submission" row now say an error does not prove nothing was stored. Losing a committed receipt over the network, or a failure at COMMIT, stays honestly at-least-once.
- **Residuals (non-blocking):**
  - The "expiry" in the test is a monkeypatched `AccessDenied` on the third call, not a real AS expiry. The test name and claims should say it is synthetic.
  - `calls == 2` depends on how `MCPAuthority.prepare()` and `require()` count introspections. That code was not supplied, so I inferred this mapping rather than verifying it.
  - The `proposal.submitted` audit is not visible in the supplied Python; presumably a trigger or DB function writes it. Only the test supports it.

## F2: Resolved

The outer `with ThreadPoolExecutor(max_workers=1)` is the real guarantee, and it does not depend on Runner internals:

1. On Python 3.12, `Runner.close` → `shutdown_default_executor(THREAD_JOIN_TIMEOUT)` warns and returns.
2. `loop.close()` then calls `shutdown(wait=False)`.
3. The context exit then calls `resolver.shutdown(wait=True)` on the `keeptabs-auth` worker. The slot's `done_callback` fires only after DNS actually returns.

What this means in practice:
- Each slot holds at most one exchange worker, one resolver thread and one lingering `_do_shutdown` thread.
- There is no thread growth after 300 s.
- The request thread never joins.
- HTTPX/anyio name resolution goes through `loop.getaddrinfo`, which runs in the loop's default executor, so the resolver executor really is owned.

The test is valid in principle:
- Patching `asyncio.constants.THREAD_JOIN_TIMEOUT` works because Runner looks it up at call time.
- The warning text matches CPython's own typo ("did not finishing joining").
- `catch_warnings` is process-global on 3.12, so the warning raised on the worker thread is captured.
- The worker is joined inside `pytest.warns`.

Residual test defects (Low, non-blocking):
1. **Ordering is not proven.**
   - The `AuthenticationBusy` assertion runs about 0.3 s in, after a fixed `sleep(0.15)`.
   - On a loaded machine, Runner may not have abandoned its join yet, so a regression could still pass. `pytest.warns` proves the warning happened, not that it happened *before* the busy check.
   - Fix: wait on an event set from a patched `showwarning`/`shutdown_default_executor`, then assert busy.
2. **Recovery after release is not asserted.**
   - The claim "unavailable *until* released" is only half tested.
   - Fix: after `release.set()`, wait for the slot to free and assert `budget.run(lambda: "ok", 1) == "ok"` before shutdown.
3. **Only default-executor blocking is owned.** Any future dependency that blocks through anyio `to_thread` or another pool would escape this ownership. That does not apply to the current HTTPX path; it is worth a one-line code comment.

The docs on thread counts, the risk of a permanent hang and exit delay, and the absence of syscall-cancellation claims are accurate.

## F3: Resolved

The troubleshooting row now says the five-second limit applies to each AS exchange, that a call can make several exchanges, and that this is not an end-to-end SLA. No cache or fallback was added.

One Low residual: the doc does not mention that `AuthenticationBusy` surfaces as an MCP 401, which may trigger native re-login while the AS is merely slow. Suggest adding "AS slow/busy" as a possible cause to the "MCP 401" row.

## F4: Resolved

The docs now state:
- only the newest 20 pending proposals are shown;
- you must clear them to reach older ones, and there is no pagination;
- accepted proposals count toward the 1,000 bound;
- long-term cleanup is limited.

This matches the code: `LIMIT 20` with `accepted_record_id IS NULL`, and the count uses `NOT purged`, so accepted proposals are included.

One Low residual on the docs:
- Accepted proposals are excluded from the pending list, so the user cannot see them there to purge.
- Hitting the bound returns `DENIED`, which looks the same as an auth failure.
- Fix: document the actual remedy, which is one of:
  - purging by the record's `source.proposal_id`, if the UI exposes it;
  - purging the record, which cascades to its proposals;
  - creating a new connection.
- Also add a troubleshooting line for "proposal denied after many submissions."
- At 1,000 per connection this is not reachable in personal alpha use.

## Other checks

- The workflow test logs in and provisions the workspace before `enable-mcp`, which is consistent with enable-mcp refusing to auto-provision.
- The test covers duplicate receipts, double-accept returning 409, stale update conflicts, version-scoped handoff and revocation.

## Conditions summary

- **Required before broader readiness:**
  - the prior owner gates;
  - the final full-suite result reported faithfully.
- **Recommended, non-blocking:**
  - F2 test fixes 1 and 2;
  - the F3 doc line on 401 from a slow or busy AS;
  - the F4 doc remedy for quota exhaustion;
  - marking the F1 test expiry as synthetic.
