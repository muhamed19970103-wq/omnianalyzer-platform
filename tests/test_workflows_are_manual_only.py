"""الوركفلوهات بتشتغل لما حد يطلبها، مش مع كل دفع.

دقايق GitHub Actions على ريبو خاص بتتحاسب، ودفعة كود عادية كانت بتشغّل بناء
ويندوز كامل وسويت كاملة من غير ما حد يطلب. الاختبار ده بيمنع رجوع الزناد التلقائي
بالغلط.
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
    """مفيش `push` ولا `pull_request`: الوركفلوهات كلها يدوية."""
    automatic: dict[str, set[str]] = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        triggers = _triggers(path)
        unwanted = triggers - {"workflow_dispatch"}
        if unwanted:
            automatic[path.name] = unwanted

    assert not automatic, f"these run without being asked: {automatic}"


def test_each_workflow_still_has_its_jobs() -> None:
    """الإيقاف كان على الزناد بس: كل جوب وكل خطوة زي ما هي."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert document.get("jobs"), f"{path.name} lost its jobs"
