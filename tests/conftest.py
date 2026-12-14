"""Shared pytest configuration.

Security regression tests (tests/security/) are always marked ``security`` and may
never be skipped or xfailed. See docs/security/regression-testing.md.
"""

from collections.abc import Generator
from pathlib import Path

import pytest

SECURITY_DIR = Path(__file__).parent / "security"
FORBIDDEN_MARKERS = ("skip", "skipif", "xfail")


def _is_security_test(item: pytest.Item) -> bool:
    return SECURITY_DIR in Path(item.path).parents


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


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if _is_security_test(item) and report.skipped:
        report.outcome = "failed"
        report.longrepr = f"{item.nodeid}: security tests must not be skipped"
    return report
