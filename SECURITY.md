# Security Policy

KeepTabs is a pre-implementation memory/coordination layer for untrusted external
AI agents. Its planned MVP does not run agents or execute external actions.
We appreciate responsible disclosure of repository and proposed-design issues.

## Supported versions

KeepTabs is pre-release. Only the `main` branch receives security fixes.

## Reporting a vulnerability

**Do not open a public issue, discussion, or pull request for security problems.**

Report privately through GitHub's private vulnerability reporting:
**Security → Advisories → Report a vulnerability** on this repository
(<https://github.com/avibpy/KeepTabs/security/advisories/new>).

Please include:

- A description of the issue and its impact.
- Steps to reproduce or a proof of concept (prompt-injection payloads welcome).
- Affected component, commit, or version.
- Any suggested mitigation.

Do not include real organizational data, personal data, or live credentials in
your report.

## What to expect

| Stage | Target |
|---|---|
| Acknowledgement | 3 business days |
| Initial assessment and severity | 10 business days |
| Fix or mitigation plan for High/Critical | 30 days |
| Public advisory | After a fix is available, coordinated with the reporter |

We credit reporters in the advisory unless they prefer to remain anonymous.

## Scope

In scope:

- Authorization bypass, privilege escalation, cross-tenant data access.
- Prompt injection (direct or indirect) that causes an action, data disclosure,
  or memory change **without** the required server-side authorization.
- Persistent memory poisoning that bypasses provenance or trust controls.
- Private-submission publication or source-restriction inheritance bypass.
- MCP interface issues: token audience or passthrough flaws, scope bypass, consent
  confusion, an external agent obtaining data beyond its connection's scopes or the
  user's source permissions.
- Access to derived information (memories, summaries) from sources the user cannot see.
- Secret exposure, supply-chain weaknesses in this repository or its CI.
- Traditional web vulnerabilities (XSS, CSRF, SSRF, injection, IDOR).

Managed runtimes, consequential approvals/dispatch and connectors are deferred,
not supported product surfaces. Design reports about their future prerequisites
are welcome, but no implemented control or test is claimed for them.

Out of scope:

- A model producing incorrect, offensive, or policy-violating *text* that does
  not cross an authorization boundary or trigger an unapproved action
  (please still report reproducible cases as regular issues).
- Vulnerabilities in third-party services (LLM providers, GitHub) — report to them.
- Denial of service via volumetric traffic.
- Findings requiring a compromised user device or already-privileged operator.

## Safe harbor

We will not pursue legal action against good-faith research that follows this
policy: avoid privacy violations, data destruction, and service disruption; only
test against your own accounts and deployments; and give us reasonable time to
remediate before disclosure.

## Security design

See [`docs/architecture.md`](docs/architecture.md),
[`docs/threat-model.md`](docs/threat-model.md), and
[`docs/security/`](docs/security/).
