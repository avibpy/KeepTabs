# Record Organization — local verification

Scope: owner-authorized Slice 3, isolated localhost with synthetic data only.
Slices 1 and 2 are accepted in that scope and remain separate commits/PR heads.
No dependency, image, workflow, repository setting or service was added/upgraded.
The [Java High exception](slice1-focused-review.md) remains unchanged: expires
**2026-12-31**, or a patched upstream image sooner; no public or confidential-data
use. [Permanent deletion limitations](data-lifecycle.md) remain binding.

## Behavior

Six types: task, commitment, decision, question, blocker, note. Capture defaults to
note/open/normal without tags/deadline. Priorities: urgent/high/normal/low.
Open, in-progress and waiting can move to each other, done or cancelled. Done and
cancelled can only remain unchanged or reopen. Creation accepts any valid initial
status. Archive is separate and read-only. Every edit still requires its expected
version and appends an immutable full snapshot with an atomic metadata audit.

Tags and deadlines are version contents, never audit payloads. Tags normalize
NFC/casefold and have bounded counts/lengths. Offset-aware instants normalize UTC;
naive/date-only/unknown offsets reject. Deadline filters use [inclusive start,
exclusive end). Dashboard counts use DB time and exclude closed/archived records.
Search is literal title/description substring matching with ASCII case folding
under C collation. No Unicode equivalence, ranking, stemming, vectors or caches.

Routes add private `/api/records/counts` and `/api/records/tags`; listing accepts
validated type/status/priority/tag/deadline/search criteria. Tenant and principal
are never arguments. Source channel, actor, time and trust are server-established
per version; no claimed citation, URL fetch, identity override or MCP capability.
Future gateway work must call the same service under separately reviewed current
credential/scope/channel enforcement. Non-browser authorities still fail closed.

## Implemented controls and evidence

- Authorization resolves current sessions before querying and at final delivery.
  Forced RLS and explicit principal/tenant constraints precede every filter,
  pagination, aggregate and tag suggestion. Scope heads lock in UUID order before
  joining current versions; one UUID-array bind avoids the parameter-count ceiling.
- Existing immutable history, compare-and-swap, atomic audit, private purge and
  exact Origin/CSRF checks remain. New field values and transitions validate in the
  shared service, with database constraints/trigger checks behind them. Audit
  contains changed field names, never tag/text/deadline values.
- `test_organization.py`: every status pair; six types; defaults/source binding;
  canonical tags/deadlines; literal search; interleaved/tied-time private pagination;
  count/tag/filter/error isolation; current revocation/final authority; generic
  validation; audit failure rollback; concurrent classification; purge; large ID set.
- `test_inbox_concurrency.py`: strengthens the existing lock-observed read/history/
  list versus purge tests with counts and tags. Original Phase 0 and prior slice
  security checks are preserved.
- `web/tests/organization.spec.ts`: optional capture, organization, all filters,
  counts, history/reopen, inert tags, desktop/mobile and rejected/failed/delayed view
  recovery without losing the draft. HTTP fault injection tests UI recovery;
  PostgreSQL isolation tests use the actual database/runtime role.
- Fresh migrations 0001–0004 and a populated 0003→0004 smoke preserve legacy text,
  version IDs and times; legacy organization defaults are explicit. Subsequent
  organization/history/source/audit/purge work. Both temporary databases removed.

Focused independent AI review uses the same restricted tool-free static fallback
as earlier slices, not independent human review or an OS sandbox. Raw results and
input hashes are under `reviews/slice3-*`. [Initial review](reviews/slice3-initial.txt), [follow-up](reviews/slice3-followup.txt)
and their input manifests bind the reviewed source. Initial F1 (tag pattern ordering) and
F2 (stale filter results) are corrected with regressions. F3–F6 control mismatch,
row refresh, timestamp typing and expanded-bind issues are corrected. F7's ASCII
search limit and F8's bounded suggestions/native precision are documented.

Follow-up conditions are evidenced by the committed [populated upgrade script](reviews/slice3-upgrade-script.txt),
[output](reviews/slice3-upgrade-result.txt) and [checks](reviews/slice3-upgrade-evidence.json),
plus the [authenticated query logging probe](reviews/slice3-log-script.txt),
[output](reviews/slice3-log-result.txt) and [observed logging configuration](reviews/slice3-log-evidence.json).
The actual local server has access logging disabled and does not trust proxy
headers; no reverse proxy
is configured, PostgreSQL statement logging is off and error parameters are disabled;
private sentinel queries/tags did not appear in either log. Broader deployments
must reverify every logging hop. The two minor UI follow-ups are also corrected:
conflict recovery remains visible across filters and valid supplementary-Unicode
tags fit the client inputs. Two deliberate control weakenings produced the expected
regression failures and were restored before final verification.

Local logs and screenshots: `.context/slice3-organization.log`,
`slice3-review-regressions.log`, `slice3-browser-final.log`,
`slice3-fresh-migration.log`, `slice3-upgrade.log`, `slice3-desktop.png`,
`slice3-mobile.png`. Final full-check/source hashes will bind the accepted candidate.
No remote CI or repository enforcement verification is claimed by these runs.

## Remaining limits

Whole-private-scope read locks favor correctness over write concurrency; large
workspace load/quotas are unverified. Overview/suggestion failure currently makes
the view unavailable. Current auth/freshness and local-only operating limits stay
unchanged. No notifications, sharing, agents, connectors, public deployment or MCP.

Final static verdict: **PASS WITH CONDITIONS, no source blocker**
([raw verification](reviews/slice3-final.txt)). Its remaining evidence conditions
are closed locally: the completed final full check, reviewed-source hashes and
browser output are bound in `slice3-source-evidence.json`; the refreshed logging
probe captures a positive-control PostgreSQL warning, reads settings as the
runtime role, and binds the inspected process's stdout/stderr to the application
log; the populated upgrade script now explicitly checks audit field names,
operation sequence and zero content versions after purge. A final consistency
assertion also excludes archived records from the overdue filter.

Final local results: **417 tests / 416 security**, **eight strict-TLS browser cases**,
strict types/lint/format/build, zero known Python/npm dependency findings,
zizmor and full-history secret scan. No required test was skipped or weakened.
The sole ordinary package smoke test is intentionally outside the security marker.
The local source/PR branches have not been pushed or merged.
