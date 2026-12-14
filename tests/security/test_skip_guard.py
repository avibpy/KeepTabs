"""Regression tests for the guard in tests/conftest.py that stops security tests
from being skipped or xfailed (docs/security/regression-testing.md §1.4)."""

from pathlib import Path

import pytest

CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


def _project(pytester: pytest.Pytester, security_test: str) -> None:
    pytester.makeconftest(CONFTEST.read_text())
    (pytester.path / "security").mkdir()
    (pytester.path / "security" / "test_case.py").write_text(security_test)


def test_runtime_skip_in_security_test_fails(pytester: pytest.Pytester) -> None:
    _project(pytester, "import pytest\n\ndef test_x():\n    pytest.skip('nope')\n")
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(failed=1)


@pytest.mark.parametrize(
    "decorator",
    ["@pytest.mark.skip", "@pytest.mark.skipif(True, reason='x')", "@pytest.mark.xfail"],
)
def test_skip_markers_in_security_test_are_rejected(
    pytester: pytest.Pytester, decorator: str
) -> None:
    _project(pytester, f"import pytest\n\n{decorator}\ndef test_x():\n    pass\n")
    result = pytester.runpytest_subprocess()
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*security tests must not use*"])


def test_security_tests_get_security_marker(pytester: pytest.Pytester) -> None:
    _project(pytester, "def test_x():\n    pass\n")
    result = pytester.runpytest_subprocess("-m", "security")
    result.assert_outcomes(passed=1)


def test_skips_outside_security_dir_are_unaffected(pytester: pytest.Pytester) -> None:
    pytester.makeconftest(CONFTEST.read_text())
    pytester.makepyfile("import pytest\n\ndef test_x():\n    pytest.skip('fine')\n")
    result = pytester.runpytest_subprocess()
    result.assert_outcomes(skipped=1)
