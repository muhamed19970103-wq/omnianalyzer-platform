"""The component library's own words, asked of the catalog and never typed here.

Every label a component draws comes from :mod:`omni.branding.catalog`. The
component vocabulary is new, so the keys it needs are listed once in
:data:`PROPOSED` with both languages: while a key is still absent from the
catalogs, its text is taken from this table, and the moment the key is added to
``strings/ar.json`` and ``strings/en.json`` the catalog answers instead. Nothing
else in the library spells a word, so the whole library is translated by adding
those keys.
"""

from __future__ import annotations

from typing import Final

from omni.branding import catalog as strings
from omni.viz.shaping import arabic_digits

__all__ = ["PROPOSED", "rows_word", "text"]

#: حدود صيغ العد: 2 مثنى، ومن 3 لـ10 جمع (نفس قاعدة omni.branding.counts).
_DUAL: Final[int] = 2
_FEW_MIN: Final[int] = 3
_FEW_MAX: Final[int] = 10

#: The keys this library needs, with their wording in both languages.
PROPOSED: Final[dict[str, dict[str, str]]] = {
    "components.status.ok": {"ar": "سليم", "en": "Clean"},
    "components.status.tagged": {"ar": "معلم", "en": "Tagged"},
    "components.status.diff": {"ar": "فرق", "en": "Difference"},
    "components.status.review": {"ar": "مراجع", "en": "Reviewed"},
    "components.status.error": {"ar": "خطأ", "en": "Error"},
    "components.status.warning": {"ar": "تحذير", "en": "Warning"},
    "components.status.note": {"ar": "ملاحظة", "en": "Note"},
    "components.table.range": {
        # شرطة بين رقمين بتتقري سالب على شاشة صغيرة؛ «من … إلى» مقروءة على طول.
        # وآخر السطر اسم مش رقم: «٥» العربي الهندي شكله دايرة زي الصفر، فكلمة
        # «صفوف» بعدها بتشيل اللبس من غير ما نحوّل الأرقام لاتيني.
        "ar": "عرض {first} إلى {last} من {rows}",
        "en": "Showing {first} to {last} of {rows}",
    },
    "components.table.rows.one": {"ar": "صف واحد", "en": "one row"},
    "components.table.rows.two": {"ar": "صفّان", "en": "two rows"},
    "components.table.rows.few": {"ar": "{count} صفوف", "en": "{count} rows"},
    "components.table.rows.many": {"ar": "{count} صفًا", "en": "{count} rows"},
    "components.table.rows_per_page": {
        "ar": "لكل صفحة {rows}",
        "en": "{rows} per page",
    },
    "components.table.page": {"ar": "صفحة {page}", "en": "Page {page}"},
    "components.table.empty": {"ar": "لا صفوف لعرضها", "en": "No rows to show"},
    "components.table.previous": {"ar": "الصفحة السابقة", "en": "Previous page"},
    "components.table.next": {"ar": "الصفحة التالية", "en": "Next page"},
    "components.filter.search": {"ar": "بحث سريع", "en": "Quick search"},
    "components.filter.columns": {"ar": "الأعمدة", "en": "Columns"},
    "components.filter.collapse": {"ar": "طيّ", "en": "Collapse"},
    "components.filter.more": {"ar": "المزيد", "en": "More"},
}


def text(key: str, **params: object) -> str:
    """One of the library's words, in the language in force.

    The catalog wins whenever it carries the key; until it does, the proposed
    wording above answers, so the interface never shows a blank label.
    """
    if key in strings.available_keys(strings.current_locale()):
        return strings.t(key, **params)
    if key not in PROPOSED:
        raise strings.CatalogError(f"مفتاح غير موجود: {key}")
    template = PROPOSED[key][strings.current_locale()]
    return template.format_map(params) if params else template


def rows_word(count: int) -> str:
    """عدد الصفوف بكلمته: «صف واحد» · «صفّان» · «٥ صفوف» · «٥٠ صفًا».

    آخر السطر لازم ينتهي باسم مش برقم: «٥» العربي الهندي بيتقري صفر على 11
    بكسل، والكلمة بعده بتفرّق بينهم. الصيغة واحدة في الفوتر وفي أي سطر بيقول
    عدد صفوف، عشان الرقم ما يتكتبش مرتين بقاعدتين.
    """
    total = abs(int(count))
    remainder = total % 100
    if total == 1:
        key = "components.table.rows.one"
    elif total == _DUAL:
        key = "components.table.rows.two"
    elif _FEW_MIN <= remainder <= _FEW_MAX:
        key = "components.table.rows.few"
    else:
        key = "components.table.rows.many"
    return text(key, count=arabic_digits(str(total)))
