## Summary

Adds durable private record capture, read/edit/archive, immutable versions, metadata-only atomic audit, optimistic concurrency and authorized permanent purge. Uses the shared server-authorized record service and includes a functional inbox interface.

Base: `keeptabs/slice-1`. Head: `keeptabs/slice-2` at `4cf21a7`. Depends on Slice 1; review only the Slice 2 delta.

## Testing

330 tests (329 security), six real trusted-TLS browser cases, fresh migrations and actual app/database restart persistence. Four deliberately weakened controls made their regressions fail and were restored. See docs/security/slice2-verification.md.

## Security checklist

- [x] Application authorization defaults deny; identity/tenant are server-bound.
- [x] Untrusted text is inert and private; no agent execution or external actions.
- [x] Authoritative mutations are atomically audited without content payloads.
- [x] No provider credentials, identity override, MCP or sharing capability.
- [x] Existing security regressions and repository controls preserved.
- [x] Controls are distinguished as implemented/verified versus deferred; independent AI review recorded, not independent human review.
- [x] Derivation, source dependency invalidation and MCP checklist items: N/A; absent in this slice.
- [x] Local verification does not claim remote CI or repository enforcement verification.

## Limits and exceptions

Accepted only for isolated local development with synthetic data. CVE-2026-91403 remains a High Java finding under the documented exception ending 2026-12-31 or a patched upstream image sooner. No public deployment or real confidential data is authorized. Permanent SQL payload deletion does not guarantee erasure from WAL, backups, dead tuples or media.

## Dependencies

No dependencies, images or services added or upgraded.

Not pushed, opened remotely or merged. Owner authorization is still required for pushing.
