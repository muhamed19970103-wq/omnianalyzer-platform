"""من يقدر يوقّع على حزمة: قائمة الخبراء كبيانات يقراها البرنامج ويحفظها.

الاسم اللي بيتطبع على التسجيل بيانات، مش نص في كود. كل خبير ليه معرّف ثابت
(``reviewer-...``) والتسجيلات بتشاور على المعرّف؛ فلو الاسم اتغيّر — أو الخبير
اتوقف — التسجيل ما بيتكسرش لأن الربط بالمعرّف. القائمة بتتقرا من
``config/reviewers.json`` اللي بيعدّله المستخدم من غير ما يفتح كود، والقراءة
بترفض ملفًا مش على الصيغة بدل ما تتجاهل السطر الغلط.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from omni.commercial.state import state_root
from omni.core.frozen import resource_root

#: صيغة المعرّف: ``reviewer-`` وبعده حروف صغيرة وأرقام وشرطات.
REVIEWER_ID = re.compile(r"^reviewer-[a-z0-9]+(?:-[a-z0-9]+)*$")

#: النسخة اللي بيفهمها القارئ. ملف برقم أعلى منه بيترفض بدل ما يتقرأ ناقص.
SCHEMA = 1

#: أقل حرف يبقى الاسم اسمًا.
MIN_NAME = 2

#: المعرّفات اللي كانت بتتسلّم قبل الترقية، وبدايلها المحايدة.
#:
#: النسخة الأولى كانت بتسلّم ``reviewer-example-one`` … والتسجيلات اللي اتوقّعت
#: بيها لسه مكتوب فيها المعرّف القديم. الخريطة دي بتخلي الملف القديم يتحمّل
#: ويتحوّل عند الحفظ، والتسجيل القديم يفضل بيشاور على نفس الشخص بدل ما يبقى
#: «معرّف غير معروف».
LEGACY_IDS: dict[str, str] = {
    "reviewer-example-one": "reviewer-1",
    "reviewer-example-two": "reviewer-2",
    "reviewer-example-three": "reviewer-3",
}


def canonical_id(reviewer_id: str) -> str:
    """المعرّف بعد الترقية: القديم بيرجع بديله، والجديد بيرجع زي ما هو."""
    return LEGACY_IDS.get(reviewer_id, reviewer_id)


class ReviewerError(ValueError):
    """ملف خبراء مش على الصيغة، أو تعديل مش مسموح."""


@dataclass(frozen=True, slots=True)
class Reviewer:
    """خبير واحد: معرّف ثابت، واسم بيتغيّر، وحالة نشاط."""

    id: str
    name_ar: str
    name_en: str = ""
    active: bool = True

    def to_dict(self) -> dict[str, Any]:
        """الشكل اللي بيتكتب في الملف، بنفس ترتيب الحقول."""
        return {
            "id": self.id,
            "name_ar": self.name_ar,
            "name_en": self.name_en,
            "active": self.active,
        }


@dataclass(frozen=True, slots=True)
class ReviewerList:
    """القائمة كلها. كل تعديل بيرجّع قائمة جديدة، ما بيغيّرش اللي في الإيد."""

    reviewers: tuple[Reviewer, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """الشكل اللي بيتكتب في الملف."""
        return {"schema": SCHEMA, "reviewers": [entry.to_dict() for entry in self.reviewers]}

    def get(self, reviewer_id: str) -> Reviewer | None:
        """الخبير اللي بالمعرّف ده، أو ``None`` لو مش موجود.

        المعرّف القديم بيوصل لصاحبه: تسجيل مكتوب فيه ``reviewer-example-one``
        بيفضل بيشاور على نفس الخبير بعد ما المعرّفات بقت ``reviewer-1``.
        """
        wanted = canonical_id(reviewer_id)
        for entry in self.reviewers:
            if entry.id == wanted:
                return entry
        return None

    def require(self, reviewer_id: str) -> Reviewer:
        """زي ``get`` بس بيرمي خطأ باسم المعرّف بدل ما يرجّع ``None``."""
        found = self.get(reviewer_id)
        if found is None:
            raise ReviewerError(f"معرّف مراجع غير معروف: {reviewer_id}")
        return found

    def names(self) -> tuple[str, ...]:
        """الأسماء العربية بالترتيب، للعرض في واجهة أو تقرير."""
        return tuple(entry.name_ar for entry in self.reviewers)

    def active(self) -> tuple[Reviewer, ...]:
        """الخبراء اللي لسه بيتقبل منهم توقيع."""
        return tuple(entry for entry in self.reviewers if entry.active)

    def with_added(self, name_ar: str, name_en: str = "") -> tuple[ReviewerList, Reviewer]:
        """يضيف خبيرًا بمعرّف جديد مشابه، ويرجّع القائمة الجديدة والمدخل."""
        clean_ar = _name(name_ar, "الاسم")
        clean_en = name_en.strip()
        new_id = _free_id(self.reviewers, clean_en)
        entry = Reviewer(id=new_id, name_ar=clean_ar, name_en=clean_en, active=True)
        return replace(self, reviewers=(*self.reviewers, entry)), entry

    def with_renamed(
        self, reviewer_id: str, name_ar: str | None = None, name_en: str | None = None
    ) -> ReviewerList:
        """يغيّر الاسم ويسيب المعرّف زي ما هو، فالتسجيلات القديمة تفضل مربوطة."""
        reviewer_id = self.require(reviewer_id).id
        updated: list[Reviewer] = []
        for entry in self.reviewers:
            if entry.id != reviewer_id:
                updated.append(entry)
                continue
            new_ar = entry.name_ar if name_ar is None else _name(name_ar, "الاسم")
            new_en = entry.name_en if name_en is None else name_en.strip()
            updated.append(replace(entry, name_ar=new_ar, name_en=new_en))
        return replace(self, reviewers=tuple(updated))

    def with_active(self, reviewer_id: str, active: bool) -> ReviewerList:
        """يوقف خبيرًا أو يرجّعه، من غير ما يمسحه: اللي وقّع يفضل معروفًا."""
        reviewer_id = self.require(reviewer_id).id
        return replace(
            self,
            reviewers=tuple(
                replace(entry, active=bool(active)) if entry.id == reviewer_id else entry
                for entry in self.reviewers
            ),
        )


def _name(value: object, label: str) -> str:
    """اسم مقبول: نص بعد التشذيب، مش أقل من حرفين."""
    if not isinstance(value, str):
        raise ReviewerError(f"{label} لازم يكون نصًا")
    clean = value.strip()
    if len(clean) < MIN_NAME:
        raise ReviewerError(f"{label} أقصر من {MIN_NAME} حرف: {value!r}")
    return clean


def _slug(text: str) -> str:
    """الاسم الإنجليزي في صورة معرّف: حروف صغيرة وأرقام وشرطات."""
    lowered = text.strip().lower()
    lowered = re.sub(r"[^a-z0-9]+", "-", lowered)
    return lowered.strip("-")


def _free_id(existing: tuple[Reviewer, ...], name_en: str) -> str:
    """معرّف جديد: من الاسم الإنجليزي لو أمكن، وإلا رقم متسلسل، وفي الحالتين فريد."""
    taken = {entry.id for entry in existing}
    slug = _slug(name_en)
    if slug and f"reviewer-{slug}" not in taken:
        return f"reviewer-{slug}"
    counter = len(existing) + 1
    while f"reviewer-{counter}" in taken:
        counter += 1
    return f"reviewer-{counter}"


def parse_reviewers(payload: Any) -> ReviewerList:
    """يتحقق من شكل الملف ويرجّع القائمة، أو يرمي خطأ باسم القيمة الغلط."""
    if not isinstance(payload, dict):
        raise ReviewerError("ملف الخبراء لازم يكون كائن JSON")
    schema = payload.get("schema", SCHEMA)
    if schema != SCHEMA:
        raise ReviewerError(f"نسخة ملف غير معروفة: {schema!r}، المتوقع {SCHEMA}")
    raw = payload.get("reviewers")
    if not isinstance(raw, list):
        raise ReviewerError("ملف الخبراء لازم فيه قائمة reviewers")
    entries: list[Reviewer] = []
    seen: set[str] = set()
    for position, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ReviewerError(f"المدخل رقم {position + 1} مش كائن JSON")
        raw_id = item.get("id")
        if not isinstance(raw_id, str) or not REVIEWER_ID.match(raw_id):
            raise ReviewerError(f"معرّف مراجع غير صالح في المدخل رقم {position + 1}: {raw_id!r}")
        reviewer_id = canonical_id(raw_id)
        if reviewer_id in seen:
            raise ReviewerError(f"معرّف مراجع مكرر: {reviewer_id}")
        seen.add(reviewer_id)
        name_en = item.get("name_en", "")
        if not isinstance(name_en, str):
            raise ReviewerError(f"name_en لازم يكون نصًا عند {reviewer_id}")
        active = item.get("active", True)
        if not isinstance(active, bool):
            raise ReviewerError(f"active لازم يكون true أو false عند {reviewer_id}")
        entries.append(
            Reviewer(
                id=reviewer_id,
                name_ar=_name(item.get("name_ar"), f"الاسم عند {reviewer_id}"),
                name_en=name_en.strip(),
                active=active,
            )
        )
    return ReviewerList(reviewers=tuple(entries))


#: اسم الملف داخل مجلد الحالة، وداخل حزمة الإعدادات اللي بتتسلّم مع البرنامج.
FILE_NAME = "reviewers.json"


def shipped_path() -> Path:
    """النسخة اللي بتتسلّم مع البرنامج: الافتراضي اللي بيبدأ بيه أي تثبيت.

    من الشجرة: ``config/reviewers.json`` في الجذر. من wheel: نفس الملف جوه
    الحزمة في ``omni/config/``، لأن جذر الشجرة مش جزء من التثبيت.
    """
    root = resource_root() / "config" / FILE_NAME
    if root.is_file():
        return root
    return Path(__file__).resolve().parents[1] / "config" / FILE_NAME


def user_path() -> Path:
    """الملف اللي البرنامج بيكتب فيه: مجلد حالة المستخدم، مش مجلد التثبيت.

    الترقية بتبدّل مجلد البرنامج، فلازم تعديلات المستخدم تبقى برّه. المجلد هو
    نفسه اللي بيحفظ الترخيص والسجل (`omni.commercial.state`)، ويتغيّر بـ
    ``OMNI_STATE_DIR``.
    """
    return state_root() / FILE_NAME


def default_path() -> Path:
    """الملف اللي بيتقرا: نسخة المستخدم لو موجودة، وإلا النسخة المسلَّمة."""
    mine = user_path()
    return mine if mine.is_file() else shipped_path()


def load_reviewers(path: str | Path | None = None) -> ReviewerList:
    """يقرا القائمة من الملف. ملف مش موجود خطأ، مش قائمة فاضية."""
    target = Path(path) if path is not None else default_path()
    if not target.is_file():
        raise ReviewerError(f"ملف الخبراء مش موجود: {target}")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ReviewerError(f"ملف الخبراء مش JSON صالح: {error}") from error
    return parse_reviewers(payload)


def save_reviewers(reviewers: ReviewerList, path: str | Path | None = None) -> Path:
    """يكتب القائمة كتابة ذرّية: ملف مؤقت في نفس المجلد ثم ``os.replace``.

    الكتابة المباشرة على الملف بتسيبه نص مقطوع لو العملية اتقتلت في النص،
    والقارئ بعدها بيلاقي ملفًا مش صالح. الملف المؤقت في نفس المجلد بيضمن إن
    الاستبدال عملية واحدة على نفس القرص.
    """
    target = Path(path) if path is not None else user_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(reviewers.to_dict(), ensure_ascii=False, indent=2) + "\n"
    handle, temporary = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return target
