"""الأدوار في الواجهة تنظيم عمل، مش حد أمني.

اللي شغّال على الجهاز بيقدر يفتح ملف البيانات بنفسه، فأي نص في الواجهة بيقول
إن الدور بيمنع حد حاجة بيوعد بوعد مش حقيقي. القاعدة مكتوبة في
`docs/security.md` (بند 5ب)، والاختبار ده بيمنعها من الزحف.
"""

from __future__ import annotations

import ast
import pathlib

UI = pathlib.Path(__file__).resolve().parent.parent / "src" / "omni" / "ui"
SECURITY = pathlib.Path(__file__).resolve().parent.parent / "docs" / "security.md"

#: كل لفظ بيدّعي إن الدور أو الصلاحية حد أمني. «صلاحيات» لوحدها مش منهم:
#: تقدر تكون تنظيم عمل، واللي بيمنع الادعاء هو الجملة اللي حواليها.
CLAIMS = (
    "حد أمني",
    "حماية أمنية",
    "صلاحيات أمنية",
    "غير مصرّح له",
    "غير مخوّل له",
    "يمنع الوصول",
    "حماية البيانات من المستخدم",
)


def test_the_rule_is_written_down_where_the_ui_can_find_it() -> None:
    text = SECURITY.read_text(encoding="utf-8")
    assert "تنظيم عمل" in text
    assert "test_ui_roles_wording" in text


def test_no_ui_text_claims_a_role_is_a_security_boundary() -> None:
    offenders: list[str] = []
    for path in UI.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for claim in CLAIMS:
            if claim in text:
                offenders.append(f"{path.relative_to(UI.parent.parent)}: {claim}")
    assert not offenders, offenders


def test_any_user_facing_text_about_roles_says_work_organisation() -> None:
    """نص المستخدم (اللي بين علامات تنصيص) لو قال «الأدوار» لازم يقول تنظيم عمل."""
    mentions: list[str] = []
    for path in UI.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and "الأدوار" in node.value
                and "تنظيم عمل" not in node.value
            ):
                mentions.append(f"{path.name}: {node.value.strip()[:60]}")
    assert not mentions, mentions
