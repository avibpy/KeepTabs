# KeepTabs

Literally keeps tabs on everything.

KeepTabs is an open-source, AI-assisted organizational coordination and memory
platform. It keeps a durable, attributable record of decisions, commitments, and
ownership, and uses LLMs (Claude or OpenAI, interchangeably) to answer questions
and propose coordination actions — while the application, not the model, owns
state, permissions, memory, and execution.

> **Status: Phase 0 — engineering foundation.** No product functionality yet.

## Documentation

- [Architecture and trust boundaries](docs/architecture.md)
- [Threat model](docs/threat-model.md)
- [Agent provider interface](docs/specs/agent-provider-interface.md)
- [Supply-chain policy](docs/security/supply-chain.md)
- [Security regression testing](docs/security/regression-testing.md)
- [Contributing](CONTRIBUTING.md) · [Security policy](SECURITY.md) · [Agent instructions](AGENTS.md)

## Development

```sh
uv sync --locked
scripts/check.sh
```
