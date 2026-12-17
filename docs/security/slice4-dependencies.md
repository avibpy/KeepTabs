# Slice 4 dependency review

2026-12-17. Scope: MCP resource server, no provider SDK or client runtime.
Selection: **mcp==2.3.0**, MIT, the maintained
[official Python SDK](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0).
It implements Streamable HTTP/protocol negotiation and resource-server bearer
authentication; implementing these protocols ourselves would add security risk.
The reviewed wheel SHA-256 is
`dd0c44c089d16453e8ae31a3877a0054d7a2314caaa81f5e0541b9b1734b2377`.
`uv.lock` remains the artifact authority; installation prohibits source builds.

The [inventory](slice4-python-inventory.json) records exact transitive versions,
licenses, upstream URLs, Python requirements and artifact hashes. New runtime
transitives are mcp-types 2.3.0 (MIT, protocol models), httpx2/httpcore2 2.18.1
(BSD-3-Clause, SDK HTTP transport), truststore 0.10.5 (MIT, TLS roots), PyJWT
2.15.1 (MIT, SDK auth support), python-multipart 0.0.35 (Apache-2.0, SDK optional
AS parsing dependency), sse-starlette 4.0.1 (BSD-3-Clause, HTTP transport),
jsonschema 4.26.0, jsonschema-specifications 2025.9.1, referencing 0.37.0,
rpds-py 2026.9.1 and attrs 26.1.0 (MIT, schema validation). Conditional
httpx2-jsfetch 1.0 (BSD-3-Clause, WASM) and pywin32 312 (PSF, Windows) are locked
but not installed on this Mac/Linux. No CLI extras. Existing packages are not
upgraded. The extra HTTP stack is required by SDK 2.x; Authlib 1.9.11 automatically selects HTTPX2 when it is installed. HTTPX2 is
therefore explicitly pinned as a direct runtime dependency, and browser OIDC
uses a reviewed `BoundedOAuthTransport` adapter for its token exchange. Existing
HTTPX 0.29 JWKS transport stays bounded. Real OIDC validation tests and real TLS
HTTPX2 wire-limit/compression tests cover this interaction. No auth validation
or response bound was relaxed.

All packages execute import-time code; rpds-py is native Rust. Existing crypto
dependencies remain native code. Hashes and permissive licenses constrain
artifacts/distribution but do not prove safety. Preserve upstream notices.
Published upstream metadata/source and SDK authentication, request-size,
session and transport code were reviewed; no complete upstream source audit is
claimed. No container image or frontend package changes are required.

The proposed complete hashed lock graph passed `pip-audit --strict
--require-hashes --disable-pip` with **zero known vulnerabilities**. This is
advisory coverage as of the review, not proof of absence of vulnerabilities.
The [upstream advisories](https://github.com/modelcontextprotocol/python-sdk/security/advisories)
were separately checked: GHSA-rwrf-2pqf-9j8j, GHSA-84m7-p3x7-pcfv,
GHSA-w4fh-qvv9-3v23, GHSA-5h93-6whr-6q8j and GHSA-qx49-fqc8-xw99 were
fixed in 2.2.0; GHSA-fmmv-w9g8-j3gc in 2.1.0. The older 1.x task,
WebSocket, session-principal and localhost advisories are outside their affected
ranges. KeepTabs additionally uses stateless HTTP, explicit audience validation,
strict Host/Origin and byte limits; it does not expose tasks, WebSocket, OAuth
AS, subscriptions or outbound MCP clients. Existing Java CVE exception and its
December 31 expiry/deployment restrictions remain unchanged.

## Pinned interoperability clients (not application dependencies)

Existing macOS arm64 Claude Code **2.1.351** and Codex **0.164.0** were used;
no client was installed, updated, bundled or redistributed by this change. Exact
binary hashes and observed protocols are in
[client evidence](reviews/slice4-client-evidence.json). Claude Code is governed by
[Anthropic's client terms](https://code.claude.com/docs/en/legal-and-compliance);
Codex upstream is [Apache-2.0](https://github.com/openai/codex/blob/main/LICENSE).
The product neither launches these binaries nor reads their provider credentials.
Review covered actual native OAuth/PKCE/resource/callback/scopes, tool behavior
and credential separation. No complete native-binary source/SCA audit or safety
claim for unrelated client tools/plugins is made. These exact clients require
fresh interoperability review when updated. Upstream maintenance does not make
external agents trusted.

Configuration references: [Claude MCP](https://code.claude.com/docs/en/mcp),
[Codex MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) and
[Codex configuration](https://learn.chatgpt.com/docs/config-file/config-reference).
The reference AS explicitly supplies basic `auth_time`/subject mappers, separate
resource-client and exact-URL audience mappers, and the bounded offline scope.
A single Keycloak audience mapper chooses client audience OR custom audience;
using two mappers preserves both checks. This was verified against the
[26.8.3 implementation](https://github.com/keycloak/keycloak/blob/26.8.3/services/src/main/java/org/keycloak/protocol/oidc/mappers/AudienceProtocolMapper.java).
