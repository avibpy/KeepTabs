# External Client Feasibility and Provider Boundaries

Status: **Revision 3. Technical documentation checked 2026-12-14; KeepTabs client
compatibility remains unverified.** No managed provider is supported.

## MVP policy

KeepTabs serves authenticated MCP requests from agents users already operate.
It never collects or relays claude.ai/ChatGPT credentials, launches or schedules
users' agents, invokes provider APIs, or requires a provider API key. Provider
subscriptions, local agent processes and provider billing remain outside KeepTabs.

Official feature documentation is not a blanket legal approval for every hosted
or commercial deployment. Recheck relevant current terms before release; do not
infer permission to intermediate subscriptions, resell usage or operate agents.
The revision 2 managed-provider policy conclusions are withdrawn with that scope.

## Candidate clients

| Client | Official feasibility evidence | KeepTabs status |
|---|---|---|
| Claude Code | Remote HTTP MCP, OAuth and pre-configured client IDs are documented | Candidate; fixed-registration smoke test not run |
| Codex | Streamable HTTP MCP, OAuth and configured client IDs are documented | Candidate; fixed-registration smoke test not run |

Sources:
- [Claude Code MCP](https://code.claude.com/docs/en/mcp), especially pre-configured OAuth credentials.
- [Codex MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli), especially OAuth client registration.
- [MCP authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization).

The initial [MCP contract](../specs/mcp-interface.md) only permits pre-registered
public clients and configured redirects. Automatic DCR/CIMD registration is
disabled. Do not fetch arbitrary metadata URLs. Protocol discovery and supported
version claims require actual interoperability evidence.

A public client ID or valid metadata document does not attest which application
uses it. Loopback redirects and PKCE do not remove public-client impersonation.
Do not claim that an allowlist proves software identity. Client-side permission
prompts and tool hints are not KeepTabs authorization or human-presence controls.

## Future managed execution

Deferred considerations are recorded in
[agent-provider-interface.md](../specs/agent-provider-interface.md).
No provider authentication, isolation or budget guarantee is active.
Any reconsideration needs current terms, documented provider capabilities and
pinned-version adversarial evidence; do not inherit revision 2 support claims.
