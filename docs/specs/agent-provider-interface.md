# Managed Provider Execution — Deferred Design Considerations

Status: **Deferred, unsupported and unimplemented in revision 3.**

KeepTabs' MVP is a memory/coordination layer for external authenticated agents.
It does not invoke Claude or Codex, require provider API keys, offer provider
adapters, or deploy agent sandboxes. The revision 2 illustrative provider
interface and "supported" adapter table are withdrawn, not implementation tasks.

If a future proposal introduces managed execution, it requires a fresh ADR and
independent review before implementation. Prefer a plain function-tool API loop
to a coding harness if managed reasoning is actually needed.

## Risks that must be resolved before reconsideration

- Self-reported adapter guarantees do not prove isolation. Test the actual tool
  inventory and force attempted calls; a model declining a prompt proves nothing.
- Disabling Codex shell commands does not establish that every native tool is
  absent. No complete disable capability or supported pinned configuration is
  asserted here. An OS sandbox limits effects; it is not tool removal.
- Claude SDK tool availability is distinct from automatic permission approval.
  Filesystem-setting controls do not suppress every managed/global configuration
  source, memory source or integration. Validate exact pinned-version behavior.
- Do not give a supposedly compromised adapter an organization provider key and
  then claim core-enforced hard budgets. Credentials and dispatch would need to
  remain under core control, with reservations before every provider request.
- Tenant/principal isolation, transitive information-flow restrictions, current
  authorization and auditability must hold independently of provider behavior.
- No provider configuration flags, permission defaults, credentials policy or
  retention terms are promised without current official-source verification.

These are future review questions, not implemented mitigations. No runtime,
proxy, conformance job or provider dependency is added to address deferred risks.
