"""سجلات مراجعة الحزم وقت التشغيل: مين راجع الصيغة، ولا لسه.

البرنامج بيحسب أرقام بقواعد مكتوبة في كود أو في حزم. التسجيل في
``docs/signoff/`` هو اللي بيقول مين الخبير اللي راجع كل قاعدة. الملفات دي كانت
بتتقرا في الاختبارات بس، والشاشة ما كانتش تعرف منها حاجة؛ الوحدة دي بتقراها
بنفس محلّل البوابة، فمصدر الحقيقة واحد: لو التسجيل قال «غير مراجَع»، الشاشة
بتقول كده، ولو حد وقّعه بيمشي السطر لوحده.

تسجيل ناقص أو ملف مش موجود = «غير مراجَع»، لأن الأصل إن الرقم ما يتعتمدش على
مراجعة مش مثبتة.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from omni.core.frozen import resource_root

#: الحقول زي ما بتتكتب في التسجيل: ``- **الاسم:** القيمة``.
FIELD: Final = re.compile(r"^- \*\*(.+?):\*\*\s*(.*)$", re.M)

#: الحقل اللي بيربط التسجيل بالحزمة.
PACK_FIELD: Final = "معرّف الحزمة"
#: حالة المراجعة.
STATUS_FIELD: Final = "الحالة"
#: اسم اللي راجع.
NAME_FIELD: Final = "راجعها"
#: معرّفه في قائمة الخبراء.
ID_FIELD: Final = "معرّف المراجع"
#: تاريخ المراجعة.
DATE_FIELD: Final = "تاريخ المراجعة"

#: الحالات المسموحة، زي ما A9 بيسميها.
STATUSES: Final = frozenset({"reviewed", "unreviewed"})
#: اللي بيتكتب في خانة فاضية.
EMPTY: Final = "—"


class SignoffError(ValueError):
    """تسجيل مش مقروء أو مش على الصيغة."""


@dataclass(frozen=True, slots=True)
class Record:
    """تسجيل حزمة واحدة: حالتها، ومين وقّعها، وامتى."""

    pack_id: str
    status: str
    reviewer_name: str = ""
    reviewer_id: str = ""
    reviewed_on: str = ""
    path: Path | None = None

    @property
    def reviewed(self) -> bool:
        """True لما يكون في تسجيل، وحالته «مراجَع»."""
        return self.status == "reviewed"


def root() -> Path:
    """مجلد التسجيلات: ``docs/signoff`` في الشجرة، أو ``omni/signoff`` في wheel."""
    tree = resource_root() / "docs" / "signoff"
    if tree.is_dir():
        return tree
    return Path(__file__).resolve().parents[1] / "signoff"


def parse_record(path: Path) -> Record:
    """يقرا تسجيل واحد من ملفه، ويرفض ملفًا ناقص معرّف الحزمة أو حالته."""
    fields = dict(FIELD.findall(path.read_text(encoding="utf-8")))
    pack_id = fields.get(PACK_FIELD, "").strip()
    if not pack_id:
        raise SignoffError(f"تسجيل بلا معرّف حزمة: {path.name}")
    status = fields.get(STATUS_FIELD, "").strip()
    if status not in STATUSES:
        raise SignoffError(f"حالة غير معروفة في {path.name}: {status!r}")

    def given(field: str) -> str:
        value = fields.get(field, "").strip()
        return "" if value == EMPTY else value

    return Record(
        pack_id=pack_id,
        status=status,
        reviewer_name=given(NAME_FIELD),
        reviewer_id=given(ID_FIELD),
        reviewed_on=given(DATE_FIELD),
        path=path,
    )


def load(base: str | Path | None = None) -> dict[str, Record]:
    """كل التسجيلات، بمفتاح معرّف الحزمة."""
    folder = Path(base) if base is not None else root()
    if not folder.is_dir():
        raise SignoffError(f"مجلد التسجيلات مش موجود: {folder}")
    records: dict[str, Record] = {}
    for path in sorted(folder.glob("*.md")):
        if path.name.upper() == "README.MD":
            continue
        record = parse_record(path)
        if record.pack_id in records:
            raise SignoffError(f"تسجيلين لنفس الحزمة: {record.pack_id}")
        records[record.pack_id] = record
    return records


def status_of(pack_id: str, base: str | Path | None = None) -> str:
    """حالة حزمة: ``reviewed`` أو ``unreviewed``. تسجيل ناقص = غير مراجَع."""
    record = load(base).get(pack_id)
    return "reviewed" if record is not None and record.reviewed else "unreviewed"


def is_reviewed(pack_id: str, base: str | Path | None = None) -> bool:
    """هل الحزمة دي وقعها خبير؟ الغياب إجابة «لأ»."""
    return status_of(pack_id, base) == "reviewed"


def unreviewed(base: str | Path | None = None) -> tuple[str, ...]:
    """معرّفات كل الحزم اللي لسه ما اتراجعتش، بالترتيب."""
    return tuple(sorted(pack_id for pack_id, record in load(base).items() if not record.reviewed))
