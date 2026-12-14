"""Regression tests for CI supply-chain hardening (docs/security/supply-chain.md §3).

These use plain-text checks rather than a YAML parser to avoid a dependency.
zizmor performs deeper analysis in CI; these tests guard the core invariants locally.
"""

import re
from pathlib import Path

import pytest

WORKFLOW_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOWS = sorted(WORKFLOW_DIR.glob("*.yml")) + sorted(WORKFLOW_DIR.glob("*.yaml"))

USES = re.compile(r"^\s*(?:-\s*)?uses:\s*(?P<ref>\S+)", re.MULTILINE)
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
FORBIDDEN_TRIGGERS = ("pull_request_target", "workflow_run")


def _ids(paths: list[Path]) -> list[str]:
    return [p.name for p in paths]


def test_workflows_exist() -> None:
    assert WORKFLOWS, f"no workflows found in {WORKFLOW_DIR}"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_actions_pinned_to_commit_sha(workflow: Path) -> None:
    text = workflow.read_text()
    for match in USES.finditer(text):
        ref = match.group("ref")
        if ref.startswith("./"):
            continue
        assert PINNED.match(ref), f"{workflow.name}: action not pinned to a full SHA: {ref}"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_top_level_permissions_declared(workflow: Path) -> None:
    text = workflow.read_text()
    assert re.search(r"^permissions:", text, re.MULTILINE), (
        f"{workflow.name}: missing top-level 'permissions:' block"
    )
    assert "write-all" not in text, f"{workflow.name}: 'write-all' permissions are forbidden"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_no_dangerous_triggers(workflow: Path) -> None:
    text = workflow.read_text()
    for trigger in FORBIDDEN_TRIGGERS:
        assert not re.search(rf"^\s*{trigger}\s*:", text, re.MULTILINE), (
            f"{workflow.name}: '{trigger}' requires an ADR"
        )


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_checkout_does_not_persist_credentials(workflow: Path) -> None:
    text = workflow.read_text()
    checkouts = len(re.findall(r"uses:\s*actions/checkout@", text))
    disabled = len(re.findall(r"persist-credentials:\s*false", text))
    assert checkouts == disabled, (
        f"{workflow.name}: every actions/checkout step must set persist-credentials: false"
    )
