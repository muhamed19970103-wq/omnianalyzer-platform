"""الوركفلوهات الثقيلة يدوية؛ الاستثناء الوحيد هو فحص PR محدود على أوبنتو.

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


def test_every_workflow_is_started_by_a_person() -> None:
    """No push trigger; only the bounded Ubuntu PR check may run on pull requests."""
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
        unwanted = triggers - allowed
        if unwanted:
            automatic[path.name] = unwanted

    assert not automatic, f"these run without being asked: {automatic}"


def test_each_workflow_still_has_its_jobs() -> None:
    """الإيقاف كان على الزناد بس: كل جوب وكل خطوة زي ما هي."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert document.get("jobs"), f"{path.name} lost its jobs"
