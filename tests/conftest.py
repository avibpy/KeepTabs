"""Shared pytest configuration.

Security regression tests (tests/security/) are always marked ``security`` and may
never be skipped or xfailed. See docs/security/regression-testing.md.
"""

from collections.abc import Generator
from pathlib import Path

import pytest

SECURITY_DIR = Path(__file__).parent / "security"
FORBIDDEN_MARKERS = ("skip", "skipif", "xfail")


def _is_security_path(path: Path) -> bool:
    return path == SECURITY_DIR or SECURITY_DIR in path.parents


def _is_security_test(item: pytest.Item) -> bool:
    return _is_security_path(Path(item.path))


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if not _is_security_test(item):
            continue
        item.add_marker(pytest.mark.security)
        for name in FORBIDDEN_MARKERS:
            if item.get_closest_marker(name) is not None:
                raise pytest.UsageError(
                    f"{item.nodeid}: security tests must not use @pytest.mark.{name}"
                )


def pytest_configure(config: pytest.Config) -> None:
    for option in ("ignore", "ignore_glob", "deselect"):
        if config.getoption(option):
            raise pytest.UsageError(f"--{option.replace('_', '-')} can hide security tests")


def pytest_deselected(items: list[pytest.Item]) -> None:
    if any(_is_security_test(item) for item in items):
        raise pytest.UsageError("security tests must not be deselected")


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(
    collector: pytest.Collector,
) -> Generator[None, pytest.CollectReport, pytest.CollectReport]:
    report = yield
    if _is_security_path(Path(collector.path)) and report.skipped:
        report.outcome = "failed"
        report.longrepr = f"{report.nodeid}: security collection must not be skipped"
    return report


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if _is_security_test(item) and report.skipped:
        report.outcome = "failed"
        report.longrepr = f"{item.nodeid}: security tests must not be skipped"
    return report
