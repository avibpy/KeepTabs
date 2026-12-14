"""Regression tests for repository-level security controls.

These guard configuration that would otherwise be easy to weaken silently in an
unrelated PR: lint/type strictness, review ownership, agent configuration that
executes on contributors' machines, and the disclosure policy.
"""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())

# Files that make AI coding tools load MCP servers, hooks, or permission rules
# automatically for anyone who opens the repository. A malicious PR adding one of
# these is a supply-chain attack on contributors (threat model ST-15).
AGENT_AUTOCONFIG_FILES = (
    ".mcp.json",
    ".claude/settings.json",
    ".claude/hooks",
    ".codex/config.toml",
    ".cursor/mcp.json",
    ".vscode/mcp.json",
    ".gemini/settings.json",
)

# Paths whose changes must request review from a code owner.
SECURITY_SENSITIVE_PATHS = (
    "/.github/",
    "/tests/security/",
    "/tests/conftest.py",
    "/docs/security/",
    "/docs/architecture.md",
    "/docs/threat-model.md",
    "/docs/specs/",
    "/pyproject.toml",
    "/uv.lock",
    "/SECURITY.md",
    "/GOVERNANCE.md",
    "/AGENTS.md",
    "/CLAUDE.md",
    "/LICENSE",
)


def test_license_is_apache_2() -> None:
    text = (ROOT / "LICENSE").read_text()
    assert "Apache License" in text
    assert "Version 2.0, January 2004" in text
    assert PYPROJECT["project"]["license"] == "Apache-2.0"


def test_security_policy_points_to_private_reporting() -> None:
    text = (ROOT / "SECURITY.md").read_text()
    assert "/security/advisories/new" in text
    assert "Do not open a public issue" in text


@pytest.mark.parametrize("path", AGENT_AUTOCONFIG_FILES)
def test_no_agent_autoconfig_committed(path: str) -> None:
    assert not (ROOT / path).exists(), (
        f"{path} would auto-configure contributors' AI agents; requires an ADR and owner approval"
    )


@pytest.mark.parametrize("path", SECURITY_SENSITIVE_PATHS)
def test_codeowners_cover_security_sensitive_paths(path: str) -> None:
    rules = {}
    for line in (ROOT / ".github" / "CODEOWNERS").read_text().splitlines():
        parts = line.split("#", 1)[0].split()
        if parts:
            rules[parts[0]] = parts[1:]
    assert rules.get(path), f"CODEOWNERS has no explicit owner for {path}"
    assert all(owner.startswith("@") for owner in rules[path])


def test_ruff_security_rules_enabled_and_not_ignored() -> None:
    lint = PYPROJECT["tool"]["ruff"]["lint"]
    assert "S" in lint["select"]
    assert "S" not in lint.get("ignore", [])
    # The only permitted security-rule exemption: `assert` in tests.
    for pattern, codes in lint.get("per-file-ignores", {}).items():
        security_codes = [c for c in codes if c.startswith("S")]
        assert security_codes in ([], ["S101"]), f"{pattern}: security rules ignored: {codes}"
        if security_codes:
            assert pattern.startswith("tests/"), f"S101 may only be ignored in tests, not {pattern}"


def test_type_checking_is_strict() -> None:
    mypy = PYPROJECT["tool"]["mypy"]
    assert mypy["strict"] is True
    assert "overrides" not in mypy, "per-module mypy overrides weaken strict mode; requires review"


def test_pytest_is_strict() -> None:
    pytest_cfg = PYPROJECT["tool"]["pytest"]["ini_options"]
    assert pytest_cfg["xfail_strict"] is True
    assert "--strict-markers" in pytest_cfg["addopts"]


def test_dev_and_audit_tools_are_exact_pins() -> None:
    for group, requirements in PYPROJECT["dependency-groups"].items():
        for requirement in requirements:
            assert re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9][A-Za-z0-9.]*", requirement), (
                f"{group}: {requirement!r} is not pinned to an exact version"
            )
    assert (ROOT / "uv.lock").is_file()
