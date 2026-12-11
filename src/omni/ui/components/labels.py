"""The component library's own words, asked of the catalog and never typed here.

Every label a component draws comes from :mod:`omni.branding.catalog` under the
``components.*`` keys. Nothing in the library spells a word, so the whole
library is translated by editing ``strings/ar.json`` and ``strings/en.json``.
"""

from __future__ import annotations

from omni.branding import catalog as strings
from omni.branding.counts import count_of

__all__ = ["rows_word", "text"]


def text(key: str, **params: object) -> str:
    """One of the library's words, in the language in force."""
    return strings.t(key, **params)


def rows_word(count: int) -> str:
    """عدد الصفوف بكلمته: «صف واحد» · «صفّان» · «5 صفوف» · «50 صفًا».

    آخر السطر لازم ينتهي باسم مش برقم، والرقم لاتيني: «50» العربي-الهندي على 11
    بكسل بيتقري صفر. الصيغة واحدة في الفوتر وفي أي سطر بيقول عدد صفوف، عشان
    الرقم ما يتكتبش مرتين بقاعدتين.
    """
    return count_of(count, "components.table.rows", latin=True)
