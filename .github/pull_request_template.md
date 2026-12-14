## Summary

<!-- What does this change do and why? Link the issue or ADR. -->

## Type of change

- [ ] Bug fix
- [ ] Feature
- [ ] Refactor / chore
- [ ] Documentation
- [ ] Security fix (do not describe exploit details for unpatched issues — see SECURITY.md)
- [ ] Dependency change

## Testing

<!-- How was this verified? Paste commands and results. -->

## Security checklist

Answer every item. "N/A" is fine when true.

- [ ] Authorization is enforced in application code (not by prompts or model output), deny-by-default.
- [ ] Tenant and principal are bound server-side; no new tool or endpoint accepts them as input.
- [ ] External content, tool results, and model output are treated as untrusted data.
- [ ] New or changed agent tools: narrow and typed, correct side-effect class, `external_action` routed to approval.
- [ ] State changes emit audit events with provenance.
- [ ] Memory writes from agents are proposals with verified source citations.
- [ ] Derived data carries the intersection of its sources' reader sets; retrieval filters by the requesting user.
- [ ] MCP changes: no approval/admin capability, no identity arguments, static tool metadata, scopes enforced server-side.
- [ ] No handling of users' provider (claude.ai/ChatGPT) credentials; no code that launches or schedules a user's agent.
- [ ] No credentials, tokens, or real organizational data in code, tests, fixtures, logs, or docs.
- [ ] Security regression tests added or updated; none removed, skipped, or weakened.
- [ ] Threat model / architecture docs updated if a trust boundary, tool, connector, or provider changed.

## Dependency changes

<!-- Required if pyproject.toml / uv.lock / workflows changed. See docs/security/supply-chain.md §2. -->

- Package(s) and version(s):
- Why the standard library / existing deps are insufficient:
- License:
- Maintenance signal:
- Transitive additions (`uv tree --package <name>`):
