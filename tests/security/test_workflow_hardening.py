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
FAIL_OPEN_PATTERNS = (
    r"^\s*paths(-ignore)?:",
    r"^\s*branches-ignore:",
    r"^\s*continue-on-error:",
    r"\|\|\s*true\b",
    r"--exit-zero",
    r"--no-exit-codes",
)
GATE_JOB = "required"


def _ids(paths: list[Path]) -> list[str]:
    return [p.name for p in paths]


def _without_comments(text: str) -> str:
    return "\n".join(
        line.split(" #", 1)[0] for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def _job_ids(text: str) -> set[str]:
    jobs = text.split("\njobs:\n", 1)[1]
    return set(re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", jobs, re.MULTILINE))


def _job_body(text: str, job: str) -> str:
    jobs = text.split("\njobs:\n", 1)[1]
    match = re.search(rf"^  {job}:\s*$(?P<body>.*?)(?=^  \S|\Z)", jobs, re.MULTILINE | re.DOTALL)
    assert match, f"job {job!r} not found"
    return match.group("body")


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
    text = _without_comments(workflow.read_text())
    for trigger in FORBIDDEN_TRIGGERS:
        # Word match catches both `trigger:` and `on: [trigger]` forms.
        assert not re.search(rf"\b{trigger}\b", text), (
            f"{workflow.name}: '{trigger}' requires an ADR"
        )


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_runs_on_every_pull_request_and_main(workflow: Path) -> None:
    text = _without_comments(workflow.read_text())
    assert re.search(r"^  pull_request:\s*$", text, re.MULTILINE), (
        f"{workflow.name}: must trigger on every pull_request (no filters)"
    )
    assert re.search(r"^  push:\s*\n    branches: \[main\]\s*$", text, re.MULTILINE), (
        f"{workflow.name}: must trigger on push to main"
    )


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_no_filters_or_masked_failures(workflow: Path) -> None:
    """Path filters skip checks; continue-on-error and `|| true` hide failures."""
    text = _without_comments(workflow.read_text())
    for pattern in FAIL_OPEN_PATTERNS:
        assert not re.search(pattern, text, re.MULTILINE), (
            f"{workflow.name}: fail-open construct matches {pattern!r}"
        )


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_required_gate_covers_every_job(workflow: Path) -> None:
    """Branch protection requires only the gate, so it must depend on every job
    and run even when they fail or are skipped (GitHub counts skipped as passing)."""
    text = workflow.read_text()
    jobs = _job_ids(text)
    assert GATE_JOB in jobs, f"{workflow.name}: missing '{GATE_JOB}' gate job"
    gate = _job_body(text, GATE_JOB)
    assert re.search(r"^    if: always\(\)\s*$", gate, re.MULTILINE), (
        f"{workflow.name}: gate must use 'if: always()'"
    )
    needs = re.search(r"^    needs: \[(?P<needs>[^\]]*)\]", gate, re.MULTILINE)
    assert needs, f"{workflow.name}: gate must declare needs as an inline list"
    declared = {n.strip() for n in needs.group("needs").split(",") if n.strip()}
    assert declared == jobs - {GATE_JOB}, (
        f"{workflow.name}: gate needs {sorted(declared)}, jobs are {sorted(jobs - {GATE_JOB})}"
    )
    assert "length > 0 and all(" in gate, f"{workflow.name}: gate must reject empty results"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=_ids(WORKFLOWS))
def test_checkout_does_not_persist_credentials(workflow: Path) -> None:
    text = workflow.read_text()
    checkouts = len(re.findall(r"uses:\s*actions/checkout@", text))
    disabled = len(re.findall(r"persist-credentials:\s*false", text))
    assert checkouts == disabled, (
        f"{workflow.name}: every actions/checkout step must set persist-credentials: false"
    )
