"""Structural workflow checks and execution tests for the actual gate scripts.

These constrain accidental weakening; PR-controlled checks cannot authenticate
themselves or establish that GitHub repository settings are enforced.
"""

import json
import os
import re
from pathlib import Path
from typing import cast

import pytest
import yaml

WORKFLOW_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOWS = sorted(WORKFLOW_DIR.glob("*.yml")) + sorted(WORKFLOW_DIR.glob("*.yaml"))
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
FORBIDDEN_TRIGGERS = ("pull_request_target", "workflow_run")
FAIL_OPEN_PATTERNS = (r"\|\|\s*true\b", r"--exit-zero", r"--no-exit-codes")
GATE_JOB = "required"
APPROVED_SHELL = "bash"
BASH_INVOCATION = ("bash", "--noprofile", "--norc", "-eo", "pipefail")
APPROVED_ENVIRONMENT_KEYS = {
    "UV_VERSION",
    "GITLEAKS_VERSION",
    "GITLEAKS_SHA256",
    "GH_TOKEN",
    "RESULTS",
    "EVENT",
}
SHELL_STARTUP_KEYS = {"BASH_ENV", "ENV", "SHELLOPTS", "BASHOPTS"}
GATE_NAMES = {
    "ci.yml": "CI required",
    "security.yml": "Security required",
    "codeql.yml": "CodeQL required",
}


def _mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return cast(dict[str, object], value)


def _sequence(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast(list[object], value)


def _decode(node: yaml.Node) -> object:
    if isinstance(node, yaml.ScalarNode):
        return node.value
    if isinstance(node, yaml.SequenceNode):
        return [_decode(child) for child in node.value]
    assert isinstance(node, yaml.MappingNode)
    result: dict[str, object] = {}
    for key_node, value_node in node.value:
        key = _decode(key_node)
        assert isinstance(key, str), "unsupported YAML mapping key"
        assert key != "<<", "unsupported YAML mapping key"
        assert key not in result, f"duplicate YAML key: {key}"
        result[key] = _decode(value_node)
    return result


def _workflow(text: str) -> dict[str, object]:
    for token in yaml.scan(text):
        assert not isinstance(token, (yaml.AliasToken, yaml.AnchorToken, yaml.TagToken)), (
            "workflow aliases, anchors and explicit tags require review"
        )
    node = yaml.compose(text, Loader=yaml.BaseLoader)
    assert node is not None, "empty workflow"
    return _mapping(_decode(node))


def _jobs(text: str) -> dict[str, object]:
    return _mapping(_workflow(text)["jobs"])


def _steps(job: object) -> list[dict[str, object]]:
    return [_mapping(step) for step in _sequence(_mapping(job)["steps"])]


def _run_defaults(configuration: dict[str, object]) -> dict[str, object]:
    defaults = _mapping(configuration.get("defaults", {}))
    assert defaults.keys() <= {"run"}, "unsupported execution defaults"
    run = _mapping(defaults.get("run", {}))
    assert run.keys() <= {"shell"}, "unsupported run defaults"
    if "shell" in run:
        assert run["shell"] == APPROVED_SHELL, "unapproved default shell"
    return run


def _effective_shell(
    workflow: dict[str, object], job: dict[str, object], step: dict[str, object]
) -> str:
    workflow_defaults = _run_defaults(workflow)
    job_defaults = _run_defaults(job)
    shell = step.get("shell", job_defaults.get("shell", workflow_defaults.get("shell")))
    assert shell == APPROVED_SHELL, "unapproved effective shell"
    return APPROVED_SHELL


def _validate_execution_context(text: str) -> None:
    workflow = _workflow(text)
    _run_defaults(workflow)
    for value in _mapping(workflow["jobs"]).values():
        job = _mapping(value)
        _run_defaults(job)
        assert job["runs-on"] == "ubuntu-latest", "unapproved runner context"
        assert "container" not in job, "unapproved job container context"
        configurations = [workflow, job, *_steps(job)]
        for configuration in configurations:
            environment = _mapping(configuration.get("env", {}))
            assert environment.keys() <= APPROVED_ENVIRONMENT_KEYS, (
                "unapproved execution environment"
            )
        for step in _steps(job):
            assert "working-directory" not in step, "unapproved working directory"
            if "run" in step:
                _effective_shell(workflow, job, step)
            else:
                assert "shell" not in step, "shell configuration on a non-run step"


def _validate_conditions(text: str, filename: str) -> None:
    jobs = _jobs(text)
    for job_id, value in jobs.items():
        job = _mapping(value)
        if job_id == GATE_JOB:
            assert job.get("if") == "always()", "gate must run unconditionally"
        elif filename == "security.yml" and job_id == "dependency-review":
            assert job.get("if") == "github.event_name == 'pull_request'"
        else:
            assert "if" not in job, f"conditional required job: {job_id}"
        assert "continue-on-error" not in job
        for step in _steps(job):
            assert "if" not in step, f"conditional required step in {job_id}"
            assert "continue-on-error" not in step
    if filename == "ci.yml":
        commands = [step.get("run") for step in _steps(jobs["test"])]
        assert commands.count("uv run pytest -m security") == 1
        assert commands.count("uv run pytest") == 1


def _validate_gate(text: str, filename: str) -> tuple[str, str, dict[str, str]]:
    _validate_execution_context(text)
    workflow = _workflow(text)
    jobs = _jobs(text)
    gate = _mapping(jobs[GATE_JOB])
    assert gate.get("name") == GATE_NAMES[filename]
    assert gate.get("if") == "always()"
    needs = _sequence(gate["needs"])
    assert len(needs) == len(set(needs))
    assert set(needs) == jobs.keys() - {GATE_JOB}, "gate must depend on every job"
    steps = _steps(gate)
    assert len(steps) == 1
    assert "uses" not in steps[0]
    environment = _mapping(steps[0]["env"])
    assert environment.get("RESULTS") == "${{ toJSON(needs) }}"
    expected_keys = {"RESULTS"}
    if filename == "security.yml":
        assert environment.get("EVENT") == "${{ github.event_name }}"
        expected_keys.add("EVENT")
    assert environment.keys() == expected_keys, "unexpected gate step environment"
    inherited: dict[str, str] = {}
    bindings = {"RESULTS": "${{ toJSON(needs) }}", "EVENT": "${{ github.event_name }}"}
    for configuration in (workflow, gate, steps[0]):
        for name, value in _mapping(configuration.get("env", {})).items():
            assert isinstance(value, str)
            assert "${{" not in value or value == bindings.get(name), (
                "unsupported gate environment expression"
            )
            inherited[name] = value
    command = steps[0].get("run")
    assert isinstance(command, str)
    return command, _effective_shell(workflow, gate, steps[0]), inherited


def _validate_names(workflows: list[str]) -> None:
    names: set[str] = set()
    for text in workflows:
        for value in _jobs(text).values():
            job = _mapping(value)
            name = job.get("name")
            assert isinstance(name, str), "every job needs an explicit check name"
            assert name, "every job needs an explicit check name"
            expanded = [name]
            if "strategy" in job:
                strategy = _mapping(job["strategy"])
                matrix = _mapping(strategy["matrix"])
                assert set(matrix) == {"language"}, "new matrix shape requires review"
                assert name == "Analyze (${{ matrix.language }})"
                languages = _sequence(matrix["language"])
                assert languages
                expanded = []
                for language in languages:
                    assert isinstance(language, str)
                    expanded.append(name.replace("${{ matrix.language }}", language))
            for expanded_name in expanded:
                assert "${{" not in expanded_name, "unsupported dynamic check name"
                assert expanded_name not in names, f"duplicate check name: {expanded_name}"
                names.add(expanded_name)


def _run_gate(
    script: Path,
    shell: str,
    environment: dict[str, str],
    results: dict[str, dict[str, str]],
    event: str,
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
) -> int:
    assert shell == APPROVED_SHELL, "unapproved gate execution shell"
    for name in tuple(os.environ):
        if name in SHELL_STARTUP_KEYS | APPROVED_ENVIRONMENT_KEYS or name.startswith("BASH_FUNC_"):
            monkeypatch.delenv(name)
    for name, value in environment.items():
        if name == "RESULTS" and value == "${{ toJSON(needs) }}":
            value = json.dumps(results)
        elif name == "EVENT" and value == "${{ github.event_name }}":
            value = event
        monkeypatch.setenv(name, value)
    return int(pytester.run(*BASH_INVOCATION, str(script)).ret)


def _assert_gate_behavior(
    text: str,
    filename: str,
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    command, shell, environment = _validate_gate(text, filename)
    script = pytester.makefile(".sh", required_gate=command)
    jobs = _jobs(text).keys() - {GATE_JOB}
    success = {job: {"result": "success"} for job in jobs}
    for event in ("pull_request", "push", "schedule"):
        assert _run_gate(script, shell, environment, success, event, pytester, monkeypatch) == 0
        assert _run_gate(script, shell, environment, {}, event, pytester, monkeypatch) != 0
        for job in jobs:
            for state in ("failure", "skipped", "cancelled"):
                results = success | {job: {"result": state}}
                permitted_skip = (
                    filename == "security.yml"
                    and job == "dependency-review"
                    and state == "skipped"
                    and event in ("push", "schedule")
                )
                result = _run_gate(
                    script, shell, environment, results, event, pytester, monkeypatch
                )
                assert (result == 0) == permitted_skip, f"{filename}: {event}, {job}={state}"


def test_workflows_exist() -> None:
    assert {workflow.name for workflow in WORKFLOWS} == set(GATE_NAMES)


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_actions_pinned_to_commit_sha(workflow: Path) -> None:
    for job in _jobs(workflow.read_text()).values():
        for step in _steps(job):
            if "uses" in step:
                reference = step["uses"]
                assert isinstance(reference, str)
                assert PINNED.fullmatch(reference), (
                    f"{workflow.name}: action must be pinned to a full SHA: {reference}"
                )


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_top_level_permissions_declared(workflow: Path) -> None:
    parsed = _workflow(workflow.read_text())
    assert parsed["permissions"] == {"contents": "read"}
    for job_id, value in _mapping(parsed["jobs"]).items():
        job = _mapping(value)
        if "permissions" in job:
            assert workflow.name == "codeql.yml"
            assert job_id == "analyze"
            assert job["permissions"] == {"contents": "read", "security-events": "write"}


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_no_dangerous_triggers(workflow: Path) -> None:
    triggers = _mapping(_workflow(workflow.read_text())["on"])
    assert not set(FORBIDDEN_TRIGGERS) & triggers.keys()


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_runs_on_every_pull_request_and_main(workflow: Path) -> None:
    triggers = _mapping(_workflow(workflow.read_text())["on"])
    assert triggers["pull_request"] in ("", {})
    assert triggers["push"] == {"branches": ["main"]}
    assert triggers.keys() <= {"pull_request", "push", "schedule"}


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_no_filters_or_masked_failures(workflow: Path) -> None:
    text = workflow.read_text()
    _validate_conditions(text, workflow.name)
    for pattern in FAIL_OPEN_PATTERNS:
        assert not re.search(pattern, text), f"{workflow.name}: masked failure: {pattern}"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_required_gate_covers_every_job(workflow: Path) -> None:
    _validate_gate(workflow.read_text(), workflow.name)


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_mandatory_steps_use_approved_execution_context(workflow: Path) -> None:
    _validate_execution_context(workflow.read_text())


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_required_gate_behavior(
    workflow: Path, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_gate_behavior(workflow.read_text(), workflow.name, pytester, monkeypatch)


def test_check_names_are_unique_across_workflows() -> None:
    _validate_names([workflow.read_text() for workflow in WORKFLOWS])


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_checkout_does_not_persist_credentials(workflow: Path) -> None:
    for job in _jobs(workflow.read_text()).values():
        for step in _steps(job):
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                assert _mapping(step["with"]).get("persist-credentials") == "false"


@pytest.mark.parametrize(
    "replacement",
    [
        "if: github.event_name == 'push'\n        run: uv run pytest",
        '"if": "false"\n        run: uv run pytest',
    ],
)
def test_mutation_conditional_security_steps_rejected(replacement: str) -> None:
    original = (WORKFLOW_DIR / "ci.yml").read_text()
    mutated = original.replace("run: uv run pytest", replacement)
    assert mutated != original
    with pytest.raises(AssertionError, match="conditional required step"):
        _validate_conditions(mutated, "ci.yml")


def test_mutation_always_successful_gate_rejected(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = (WORKFLOW_DIR / "ci.yml").read_text()
    mutated = original.replace(
        'echo "$RESULTS" | jq -e \'to_entries | length > 0 and all(.value.result == "success")\'',
        "echo 'length > 0 and all('",
    )
    assert mutated != original
    with pytest.raises(AssertionError):
        _assert_gate_behavior(mutated, "ci.yml", pytester, monkeypatch)


def test_mutation_duplicate_required_name_rejected() -> None:
    original = (WORKFLOW_DIR / "ci.yml").read_text()
    mutated = original.replace("name: Type check", "name: CI required")
    assert mutated != original
    with pytest.raises(AssertionError, match="duplicate check name"):
        _validate_names([mutated])


def test_mutation_duplicate_name_across_workflows_rejected() -> None:
    original = (WORKFLOW_DIR / "security.yml").read_text()
    mutated = original.replace("name: Security required", "name: CI required")
    with pytest.raises(AssertionError, match="duplicate check name"):
        _validate_names([(WORKFLOW_DIR / "ci.yml").read_text(), mutated])


def test_mutation_duplicate_matrix_check_rejected() -> None:
    original = (WORKFLOW_DIR / "codeql.yml").read_text()
    mutated = original.replace("language: [python, actions]", "language: [python, python]")
    assert mutated != original
    with pytest.raises(AssertionError, match="duplicate check name"):
        _validate_names([mutated])


@pytest.mark.parametrize(
    "text",
    ["jobs: {}\njobs: {}", "jobs: &jobs {}\ncopy: *jobs", "jobs: !!python/object:unsafe {}"],
)
def test_ambiguous_yaml_rejected(text: str) -> None:
    with pytest.raises(AssertionError):
        _workflow(text)


def test_mutation_conditional_job_rejected() -> None:
    text = (
        (WORKFLOW_DIR / "ci.yml")
        .read_text()
        .replace("    name: Tests", "    name: Tests\n    if: false")
    )
    with pytest.raises(AssertionError, match="conditional required job"):
        _validate_conditions(text, "ci.yml")


def _with_shell_override(text: str, job_id: str, level: str, shell: str) -> str:
    if level == "workflow":
        return text.replace("    shell: bash", f"    shell: {shell}", 1)
    match = re.search(
        rf"^  {job_id}:\n(?P<body>.*?)(?=^  [A-Za-z0-9_-]+:\n|\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert match is not None
    body = match.group("body")
    if level == "job":
        changed = f"    defaults:\n      run:\n        shell: {shell}\n" + body
    else:
        assert level == "step"
        run = re.search(r"^      - run: (.+)$|^        run: (.+)$", body, re.MULTILINE)
        assert run is not None
        if run.group(1) is not None:
            replacement = f"      - shell: {shell}\n        run: {run.group(1)}"
        else:
            replacement = f"        shell: {shell}\n{run.group(0)}"
        changed = body[: run.start()] + replacement + body[run.end() :]
    return text[: match.start("body")] + changed + text[match.end("body") :]


@pytest.mark.parametrize("level", ["workflow", "job", "step"])
@pytest.mark.parametrize(
    ("filename", "job_id"),
    [
        ("ci.yml", "lint"),
        ("ci.yml", "typecheck"),
        ("ci.yml", "test"),
        ("ci.yml", "required"),
        ("security.yml", "secrets"),
        ("security.yml", "dependency-audit"),
        ("security.yml", "workflow-audit"),
        ("security.yml", "required"),
        ("codeql.yml", "required"),
    ],
)
def test_mutation_shell_execution_bypass_rejected(filename: str, job_id: str, level: str) -> None:
    original = (WORKFLOW_DIR / filename).read_text()
    mutated = _with_shell_override(original, job_id, level, "bash -c true {0}")
    assert mutated != original
    with pytest.raises(AssertionError, match=r"unapproved.*shell"):
        _validate_gate(mutated, filename)


@pytest.mark.parametrize("level", ["workflow", "job", "step"])
def test_approved_shell_inheritance(level: str) -> None:
    text = _with_shell_override((WORKFLOW_DIR / "ci.yml").read_text(), "required", level, "bash")
    command, shell, environment = _validate_gate(text, "ci.yml")
    assert shell == "bash"
    assert command
    assert "RESULTS" in environment


@pytest.mark.parametrize("level", ["workflow", "job"])
def test_unapproved_shell_defaults_rejected_even_when_shadowed(level: str) -> None:
    text = (WORKFLOW_DIR / "ci.yml").read_text()
    text = _with_shell_override(text, "required", level, "bash -c true {0}")
    text = _with_shell_override(text, "required", "step", "bash")
    with pytest.raises(AssertionError, match="unapproved default shell"):
        _validate_gate(text, "ci.yml")


@pytest.mark.parametrize("shell", ["sh", "python", "bash -c true {0}", "${{ matrix.shell }}"])
def test_unapproved_step_shells_rejected(shell: str) -> None:
    text = _with_shell_override((WORKFLOW_DIR / "ci.yml").read_text(), "required", "step", shell)
    with pytest.raises(AssertionError, match="unapproved effective shell"):
        _validate_gate(text, "ci.yml")


@pytest.mark.parametrize(
    ("original", "replacement", "reason"),
    [
        ("defaults:\n  run:\n    shell: bash\n\n", "", "unapproved effective shell"),
        ("    shell: bash", "    shell: bash\n    working-directory: elsewhere", "run defaults"),
        ("    name: CI required", "    name: CI required\n    container: unapproved", "container"),
        ("runs-on: ubuntu-latest", "runs-on: self-hosted", "runner context"),
        (
            "        run: |",
            "        working-directory: elsewhere\n        run: |",
            "working directory",
        ),
        ("env:\n", "env:\n  BASH_ENV: ignored.sh\n", "execution environment"),
        ("env:\n", "env:\n  ENV: ignored.sh\n", "execution environment"),
    ],
)
def test_unapproved_execution_context_rejected(
    original: str, replacement: str, reason: str
) -> None:
    text = (WORKFLOW_DIR / "ci.yml").read_text()
    mutated = text.replace(original, replacement, 1)
    assert mutated != text
    with pytest.raises(AssertionError, match=reason):
        _validate_gate(mutated, "ci.yml")


@pytest.mark.parametrize(
    ("command", "expected"),
    [("false\ntrue", 1), ("false | true\ntrue", 1), ('test -f "$0"', 0)],
)
def test_gate_runner_uses_script_file_and_approved_bash_options(
    command: str,
    expected: int,
    pytester: pytest.Pytester,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = pytester.makefile(".sh", invocation=command)
    assert _run_gate(script, "bash", {}, {}, "pull_request", pytester, monkeypatch) == expected


@pytest.mark.parametrize("override", ["noexec", "startup-file", "imported-function"])
def test_gate_runner_ignores_inherited_shell_execution_overrides(
    override: str, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = pytester.makefile(".sh", must_fail="false")
    if override == "noexec":
        monkeypatch.setenv("SHELLOPTS", "noexec")
    elif override == "startup-file":
        startup = pytester.makefile(".sh", startup="exit 0")
        monkeypatch.setenv("BASH_ENV", str(startup))
    else:
        monkeypatch.setenv("BASH_FUNC_false%%", "() { return 0; }")
    assert _run_gate(script, "bash", {}, {}, "pull_request", pytester, monkeypatch) != 0


@pytest.mark.parametrize("level", ["workflow", "job", "step"])
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SHELLOPTS", "noexec"),
        ("BASHOPTS", "extdebug"),
        ("BASH_ENV", "ignored.sh"),
        ("ENV", "ignored.sh"),
        ("BASH_FUNC_jq%%", "() { return 0; }"),
        ("PATH", "/ignored"),
    ],
)
def test_mutation_execution_environment_rejected(level: str, name: str, value: str) -> None:
    original = (WORKFLOW_DIR / "ci.yml").read_text()
    encoded = json.dumps(value)
    if level == "workflow":
        mutated = original.replace("\nenv:\n", f"\nenv:\n  {name}: {encoded}\n", 1)
    elif level == "job":
        mutated = original.replace(
            "    name: CI required",
            f"    name: CI required\n    env:\n      {name}: {encoded}",
            1,
        )
    else:
        mutated = original.replace(
            "          RESULTS:", f"          {name}: {encoded}\n          RESULTS:", 1
        )
    assert mutated != original
    with pytest.raises(AssertionError, match="execution environment"):
        _validate_gate(mutated, "ci.yml")


def test_gate_runner_uses_declared_inherited_environment(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (WORKFLOW_DIR / "ci.yml").read_text()
    _, shell, environment = _validate_gate(text, "ci.yml")
    monkeypatch.setenv("UV_VERSION", "wrong-inherited-value")
    monkeypatch.setenv("EVENT", "undeclared-value")
    script = pytester.makefile(
        ".sh",
        environment=f'test "$UV_VERSION" = "{environment["UV_VERSION"]}"\n'
        'test "${EVENT-unset}" = unset',
    )
    assert _run_gate(script, shell, environment, {}, "push", pytester, monkeypatch) == 0


def test_unsupported_gate_environment_expression_rejected() -> None:
    text = (
        (WORKFLOW_DIR / "ci.yml")
        .read_text()
        .replace('UV_VERSION: "0.13.15"', 'UV_VERSION: "${{ github.ref }}"')
    )
    with pytest.raises(AssertionError, match="unsupported gate environment expression"):
        _validate_gate(text, "ci.yml")
