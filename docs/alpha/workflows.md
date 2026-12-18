# Three personal workflows

All content stays private and untrusted. These are user-run workflows, not scheduled
jobs. KeepTabs neither runs an agent nor calls its provider. Browser capture is
fully useful without any AI connection.

## Capture

**Browser:** sign in, enter a title (description optional), then **Add to inbox**.
Classification is optional. A saved browser record is authoritative and private.

**Existing agent:** explicitly allow proposal scope in policy, browser consent and
client configuration. Ask it, for example:

> Submit one private proposal with title “Synthetic follow-up” and description
> “Ask about the synthetic planning decision.” Use propose_record and return the
> proposal ID. Stop after submission; this awaits browser acceptance.

In the browser, open **Private proposals**, read the untrusted text, then accept
or delete it. Acceptance creates a normal private record and atomic audit event.
If another agent should retrieve it, separately grant that exact version to its
connection. Sharing a proposal receipt alone grants nothing.

Keep the receipt ID until review. Intake is **at least once**, with no automatic
content deduplication. An error or lost response does not prove nothing was stored; inspect browser pending proposals
before retrying; search_records searches canonical records, not pending proposals.
Choose one copy and delete redundant pending proposals. Accepting the same receipt
again is rejected; accepting two different duplicate receipts can create two records.
Do not mistake this manual reconciliation for server-side idempotency. The browser
shows the newest 20 pending proposals. Clear/review them to reach older ones; there
is no pagination. Retained proposal payloads (including accepted ones) count toward
the 1,000-per-connection intake bound. Long-term cleanup ergonomics remain limited.

## Daily briefing

**Browser:** open the inbox/dashboard; filter by waiting, urgent or overdue, and
inspect the relevant records. This covers the signed-in private workspace.

**Existing read-only agent:** grant only the records intended for its briefing.
A suitable user prompt is:

> Use get_summary and list_records to brief me on the private versions this
> connection is currently permitted to read. Inspect relevant records with
> get_record. Separate waiting, urgent and overdue items. Describe this as a
> briefing of the authorized selection, not proof that the entire workspace is
> covered. Do not submit proposals or mutate anything.

Counts/search/pagination all use the same authorization boundary. Ungranted records
are absent, including their existence/counts. Editing makes old version grants
stale; a zero count can mean no current grants, not an empty workspace. The agent
cannot discover the size of the hidden remainder. KeepTabs' counts are deterministic;
any prose reasoning is performed by the user's external agent.

## Reconciliation

1. Let the agent retrieve the granted record and its version.
2. Ask for `propose_update` with the record ID, that exact expected version, and a
   full replacement title **and description**. An empty description explicitly
   clears it. Existing classification remains a browser concern.
3. Review the current and proposed text in the browser. Accept one appropriate
   proposal; the canonical version and audit commit together. No MCP approval or
   unrestricted write permission exists.
4. A concurrent edit or accepted update makes other old-version proposals stale.
   Do not retry acceptance blindly or assume an automatic merge. Review the new
   record, grant the new version if needed, and request a fresh proposal.
5. Delete redundant/stale proposal payloads when no longer needed. Re-running
   reconciliation against the same accepted receipt returns a conflict and does
   not create another version. New receipts remain separate submissions.
6. Grant the resulting version to the other connection for a cross-agent handoff.
   A grant to Claude is not a grant to Codex, and a grant to v1 is not a grant to v2.

Browser sessions identify the user, not physical human presence. Source metadata
identifies the configured client/connection and submitting actor; it does not
attest which executable produced the text or its truth/provenance.

Permanent deletion removes SQL content versions and linked proposal payloads,
with metadata tombstones retained. It cannot recall backups/WAL/physical remnants,
unrelated copies or data already delivered to a client. See
[data lifecycle](../security/data-lifecycle.md).
