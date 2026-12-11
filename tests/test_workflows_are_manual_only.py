"""الوركفلوهات الثقيلة يدوية؛ استثناءان: فحص PR محدود على أوبنتو، وfuzz ليلي على جدول.

الريبو عام، فماكينات GitHub القياسية عليه مجانية ومش بتاكل الرصيد المضمّن.
برضه الزناد التلقائي محصور: `push` ممنوع في كل الملفات، و`pull_request` مسموح
في ملف فحص الـPR بس، بجوب واحد على أوبنتو وبمدة محدودة.
"""

from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def _triggers(path: Path) -> set[str]:
    """The events a workflow listens to, read the way GitHub reads them."""
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    # YAML 1.1 reads the bare key ``on`` as the boolean True.
    block = document.get("on", document.get(True))
    if isinstance(block, str):
        return {block}
    if isinstance(block, list):
        return set(block)
    return set(block or {})


#: The one workflow allowed to run on its own clock, and the reason, in the words
#: the decision was made in: the fuzz corpus is 1,021 tests in 64 seconds, which
#: is not practical on every pull request, and the repository is public, so the
#: minutes are free. Every other file still waits to be asked.
#: Workflows allowed to listen to a pull request without being asked. They are
#: scanners, not test runs: they start no suite, cost nothing on a public
#: repository, and dependency review can only see a change on the pull request
#: that carries it (user decision 2026-12-11). The clock stays a single one.
PULL_REQUEST_SCANNERS = {
    "security.yml": (
        "CodeQL and dependency review: scanners, not test runs, and dependency "
        "review can only see the change on the pull request that carries it "
        "(user decision 2026-12-11)"
    )
}

AUTOMATIC = {
    "nightly.yml": (
        "fuzz: 1,021 tests in 64 seconds, not practical on every pull request; "
        "the repository is public, so the minutes are free"
    )
}


def test_every_workflow_is_started_by_a_person() -> None:
    """No push trigger; a bounded Ubuntu PR check, and one nightly fuzz on a clock."""
    automatic: dict[str, set[str]] = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        triggers = _triggers(path)
        allowed = {"workflow_dispatch"}
        if path.name == "pr-checks.yml":
            allowed.add("pull_request")
            jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
            assert set(jobs) == {"ubuntu"}
            job = jobs["ubuntu"]
            assert job["runs-on"] == "ubuntu-latest"
            assert job["timeout-minutes"] <= 30
        if path.name in PULL_REQUEST_SCANNERS:
            assert len(PULL_REQUEST_SCANNERS[path.name]) > 20, (
                f"{path.name} listens to a pull request without a reason"
            )
            allowed.add("pull_request")
        if path.name in AUTOMATIC:
            # A clock, and nothing else: no push, and no pull_request.
            assert len(AUTOMATIC[path.name]) > 20, f"{path.name} is exempted without a reason"
            allowed.add("schedule")
        unwanted = triggers - allowed
        if unwanted:
            automatic[path.name] = unwanted

    assert not automatic, f"these run without being asked: {automatic}"
    names = {path.name for path in WORKFLOWS.glob("*.yml")}
    assert set(AUTOMATIC) <= names, "an exemption names a workflow that is not in the tree"
    assert set(PULL_REQUEST_SCANNERS) <= names, (
        "a pull-request scanner names a workflow that is not in the tree"
    )


def test_each_workflow_still_has_its_jobs() -> None:
    """الإيقاف كان على الزناد بس: كل جوب وكل خطوة زي ما هي."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert document.get("jobs"), f"{path.name} lost its jobs"
