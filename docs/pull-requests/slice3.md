## Summary

Adds optional record types, explicit status transitions, priority, canonical tags, UTC deadlines, private filters/search, dashboard counts and server-established per-version source metadata. Capture still requires only a title. Reuses the shared authorization/record service and preserves immutable versions, audit, purge and concurrency.

Base: `keeptabs/slice-2`; head: `keeptabs/slice-3` at `5cfb16b`. This third PR depends on Slices 1 and 2; review only the Slice 3 delta.

## Verification

417 local tests (416 security), eight strict-TLS browser cases, fresh and populated migrations, positive-control private-query logging checks, two deliberate control-mutation failures, strict lint/types/build/audits and secret scans passed. Independent static review findings were resolved; evidence conditions are recorded in docs/security/slice3-verification.md. This is not remote CI or independent human review.

## Security checklist

- [x] Deny-by-default authorization and current server-bound tenant/principal before every search, page, count or tag query; forced RLS preserved.
- [x] Private inert content, strict schemas, safe parameterized queries, Origin/CSRF and current identity checks.
- [x] Immutable versions, optimistic concurrency and atomic metadata-only audit; source provenance server-established, no executable attestation claim.
- [x] No provider credentials, managed execution, external actions, notifications, sharing, connectors, ingestion or MCP implementation.
- [x] Security regressions strengthened and preserved; future MCP/derived-data checklist items remain N/A and unimplemented.
- [x] No dependencies, images, services, workflows or repository settings changed.

## Operating restrictions

Owner accepted only isolated local development with synthetic data. Preserve CVE-2026-91403 exception through 2026-12-31 or a patched upstream image sooner; no public/confidential deployment. SQL purge does not guarantee WAL/backup/snapshot/media erasure. Search case-folding is ASCII only and large workspace contention remains unverified.

Prepared locally only. No push, remote PR or merge authorized/performed.
