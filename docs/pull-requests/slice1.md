## Summary

Adds trusted-local-TLS OIDC login/logout, revocable server sessions and private workspace provisioning with separate PostgreSQL migration/runtime roles and forced RLS. Includes the focused independent implementation review and Critical/High CVE triage.

Base: `main`. Head: `keeptabs/slice-1` at `115feae`. First PR in the stack; target main.

## Testing

270 tests (269 security), two real trusted-TLS browser cases, real PostgreSQL isolation, OIDC/CSRF/revocation negatives and the full local check. See docs/security/slice1-focused-review.md and slice1-verification.md.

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

Exact reviewed versions, digests, licenses and transitives: docs/security/slice1-dependencies.md and slice1-reviewed-images.json.

Not pushed, opened remotely or merged. Owner authorization is still required for pushing.
