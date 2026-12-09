"""The dependency audit finds what it says it finds, on the real file and on a bad one."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import audit_deps


def test_every_declared_dependency_has_an_upper_bound() -> None:
    """The real pyproject passes the bound check: no range is open to the future."""
    report = audit_deps.audit()
    assert report["findings"] == []
    assert report["declared_total"] >= 30
    assert report["ok"] is True


def test_the_declared_dependencies_are_installed_here() -> None:
    """A declared package that is not installed would fail a clean build, so it is reported."""
    report = audit_deps.audit()
    assert report["missing_required"] == []
    assert report["installed_total"] > report["declared_total"]


def test_an_unbounded_or_url_requirement_is_a_finding(tmp_path: Path) -> None:
    """A range with no ceiling, and a requirement that points at git, are both refused."""
    bad = tmp_path / "pyproject.toml"
    bad.write_text(
        """
[project]
name = "x"
version = "0.1.0"
dependencies = ["open-ended>=1.0", "ok>=1.0,<2", "pinned==1.2.3"]
[project.optional-dependencies]
evil = ["thing @ https://example.invalid/thing.zip"]
""",
        encoding="utf-8",
    )
    report = audit_deps.audit(pyproject=bad)
    kinds = {(finding["kind"], finding["requirement"]) for finding in report["findings"]}
    assert ("unbounded", "open-ended>=1.0") in kinds
    assert ("provenance", "thing @ https://example.invalid/thing.zip") in kinds
    assert all("ok>=" not in finding["requirement"] for finding in report["findings"])
    assert report["ok"] is False


def test_a_missing_declared_package_is_named(tmp_path: Path) -> None:
    """Declared and absent is the failure a fresh runner hits first."""
    bad = tmp_path / "pyproject.toml"
    bad.write_text(
        (
            '[project]\nname = "x"\nversion = "0.1.0"\n'
            'dependencies = ["definitely-not-installed>=1,<2"]\n'
        ),
        encoding="utf-8",
    )
    report = audit_deps.audit(pyproject=bad)
    assert report["missing_required"] == ["definitely-not-installed"]


def test_an_advisory_file_flags_an_installed_version(tmp_path: Path) -> None:
    """The feed is a file, and a version below its line is a hit."""
    advisories = tmp_path / "advisories.json"
    advisories.write_text(
        json.dumps(
            [
                {"package": "polars", "below": "99.0", "id": "TEST-1", "reason": "مثال"},
                {"package": "not-installed-anywhere", "below": "99.0", "id": "TEST-2"},
            ]
        ),
        encoding="utf-8",
    )
    report = audit_deps.audit(advisories_path=advisories)
    assert report["advisories_configured"] is True
    assert [hit["id"] for hit in report["advisories"]] == ["TEST-1"]
    assert report["ok"] is False


def test_without_a_feed_the_report_says_so_instead_of_passing_quietly() -> None:
    """No advisory feed is a named state, not a green tick."""
    report = audit_deps.audit()
    assert report["advisories_configured"] is False
    assert report["advisories"] == []


def test_the_command_exits_non_zero_on_a_finding(tmp_path: Path) -> None:
    """A script in CI is judged by its exit code."""
    bad = tmp_path / "pyproject.toml"
    bad.write_text(
        '[project]\nname = "x"\nversion = "0.1.0"\ndependencies = ["open-ended>=1.0"]\n',
        encoding="utf-8",
    )
    assert audit_deps.main(["--pyproject", str(bad)]) == 1
    assert audit_deps.main(["--pyproject", str(audit_deps.PYPROJECT)]) == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1.2.3", (1, 2, 3)), ("10.0", (10, 0)), ("0.9", (0, 9))],
)
def test_versions_compare_by_their_numbers(text: str, expected: tuple[int, ...]) -> None:
    """A version is compared as numbers, so 10 is above 9."""
    assert audit_deps._version_tuple(text) == expected
