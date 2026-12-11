"""اكتشاف مصادر مطابقة ض.ق.م الثلاثية من جداول المشروع المفتوح.

المطابقة محتاجة تلات مصادر بأدوار مختلفة: دفاتر، إقرار، فواتير. الاختيار
اليدوي لكل مشروع تلات مرات مش حل، والتخمين أسوأ: مصدر غلط بيطلع مطابقة
«نضيفة» على أرقام مش بتاعة بعض.

فالقواعد هنا مكتوبة، ومربوطة بأسماء الجداول والأعمدة، واللي مش واضح بيتساب
للاختيار اليدوي بسبب مكتوب. القاعدة اللي فوق كل حاجة: **مصدر مش متأكد منه
ما بيتحطش لوحده**، و«مطابق» على مصدر ناقص أو مصدر غلط أسوأ من «مش لاقي
الإقرار».
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Final

from omni.core.sql_ident import quote_name

__all__ = [
    "ROLES",
    "SourceChoice",
    "TableProfile",
    "VatProposal",
    "detect_sources",
    "normalise",
    "profile_table",
    "propose_sources",
    "role_of",
]

#: الأدوار التلاتة، بالترتيب اللي بيتعرض بيه.
ROLES: Final[tuple[str, ...]] = ("ledger", "return", "invoices")

#: كلمات الفترة: عمود بيتجمّع عليه الشهر أو الربع.
PERIOD_WORDS: Final[tuple[str, ...]] = (
    "period",
    "فتره",
    "شهر",
    "month",
    "تاريخ",
    "date",
    "ربع",
    "quarter",
    "سنه",
    "year",
)

#: كلمات الضريبة: عمود القيمة المضافة نفسه.
VAT_WORDS: Final[tuple[str, ...]] = ("ضريبه", "قيمه مضافه", "vat", "tax")

#: كلمات بتطلّع العمود من الترشيح: الإجمالي شامل الضريبة مش هو الضريبة،
#: والصافي مش هو الضريبة، والضريبة قبل الخصم مش هي المستحقة.
VAT_EXCLUDE: Final[tuple[str, ...]] = (
    "شامل",
    "اجمالي",
    "total",
    "incl",
    "صافي",
    "net",
    "قبل",
    "before",
)

#: اسم الجدول بيقول دوره. الكلمة الواحدة بس هي اللي بتحسم؛ جدول فيه كلمتين
#: من دورين مختلفين بيتساب للاختيار اليدوي.
ROLE_WORDS: Final[dict[str, tuple[str, ...]]] = {
    "ledger": ("دفاتر", "دفتر", "ledger", "journal", "قيود", "حسابات", "gl"),
    "return": ("اقرار", "return", "declaration"),
    "invoices": ("فاتور", "invoice", "sales", "مبيعات", "مشتريات", "purchase"),
}

#: أعمدة الفترة المسموح بها: أكتر من كده مش فترة، ده تفصيل.
MAX_PERIODS: Final[int] = 60

_DATE_TYPES: Final[tuple[str, ...]] = ("DATE", "TIMESTAMP")
_NUMBER_TYPES: Final[tuple[str, ...]] = (
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "FLOAT",
    "DOUBLE",
    "REAL",
    "DECIMAL",
    "NUMERIC",
)


def normalise(text: str) -> str:
    """شكل واحد للمقارنة: حروف صغيرة، من غير تشكيل، والهمزات والتاء مربوطة موحّدة."""
    lowered = unicodedata.normalize("NFKD", str(text)).strip().lower()
    stripped = "".join(ch for ch in lowered if not unicodedata.combining(ch))
    for source, target in (
        ("أ", "ا"),
        ("إ", "ا"),
        ("آ", "ا"),
        ("ى", "ي"),
        ("ة", "ه"),
        ("ـ", ""),
    ):
        stripped = stripped.replace(source, target)
    return stripped.replace("_", " ").replace("-", " ")


def _mentions(key: str, word: str) -> bool:
    """الكلمة موجودة ككلمة، مش جوه كلمة تانية (`gl` مش جوه `single`)."""
    if word.isascii():
        return re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", key) is not None
    return word in key


def role_of(table_name: str) -> str | None:
    """دور الجدول من اسمه، أو `None` لما الاسم ما يقولش أو يقول دورين."""
    key = normalise(table_name)
    hits = [role for role, words in ROLE_WORDS.items() if any(_mentions(key, w) for w in words)]
    return hits[0] if len(hits) == 1 else None


@dataclass(frozen=True)
class TableProfile:
    """اللي عرفناه عن جدول: الأعمدة اللي تنفع فترة، واللي تنفع ضريبة."""

    name: str
    period_columns: tuple[str, ...]
    vat_columns: tuple[str, ...]
    rows: int
    #: الأعمدة اللي في `period_columns` اللي نوعها تاريخ، مش نص فترة جاهز.
    date_columns: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        """ينفع مصدر؟ لازم صفوف، وعمود فترة، وعمود ضريبة."""
        return self.rows > 0 and bool(self.period_columns) and bool(self.vat_columns)


def _kind(kind: str) -> str:
    return str(kind).upper()


def profile_table(connection: Any, name: str) -> TableProfile:
    """اقرا شكل الجدول من DuckDB: الأنواع، وعدد القيم المختلفة في أعمدة الفترة."""
    described = connection.execute(f"DESCRIBE {quote_name(name)}").fetchall()
    rows = int(connection.execute(f"SELECT count(*) FROM {quote_name(name)}").fetchone()[0])  # noqa: S608
    periods: list[str] = []
    dates: list[str] = []
    taxes: list[str] = []
    for row in described:
        column, kind = str(row[0]), _kind(row[1])
        key = normalise(column)
        if any(_mentions(key, word) for word in PERIOD_WORDS):
            if kind.startswith(_DATE_TYPES):
                periods.append(column)
                dates.append(column)
            else:
                distinct = int(
                    connection.execute(
                        f"SELECT count(DISTINCT {quote_name(column)}) "  # noqa: S608
                        f"FROM {quote_name(name)}"
                    ).fetchone()[0]
                )
                # عمود فيه ألف قيمة مش فترة، ده رقم صف أو معرّف.
                if 1 <= distinct <= MAX_PERIODS:
                    periods.append(column)
        is_tax = any(_mentions(key, word) for word in VAT_WORDS) and not any(
            _mentions(key, word) for word in VAT_EXCLUDE
        )
        if is_tax and kind.startswith(_NUMBER_TYPES):
            taxes.append(column)
    return TableProfile(
        name=name,
        period_columns=tuple(periods),
        vat_columns=tuple(taxes),
        rows=rows,
        date_columns=tuple(dates),
    )


@dataclass(frozen=True)
class SourceChoice:
    """مصدر واحد جاهز للمطابقة: الجدول، وعمود الفترة، وعمود الضريبة."""

    role: str
    table: str
    period_column: str
    vat_column: str
    #: عمود الفترة تاريخ كامل؟ ساعتها بيتجمّع على الشهر، مش على اليوم.
    period_is_date: bool = False

    def label(self) -> str:
        """الاسم اللي بيتعرض في القائمة."""
        return f"{self.table} · {self.vat_column}"


@dataclass(frozen=True)
class VatProposal:
    """اللي الاكتشاف وصله: المختار لكل دور، وكل المرشحين، واللي ناقص وليه."""

    chosen: tuple[SourceChoice, ...]
    candidates: tuple[SourceChoice, ...]
    #: (الدور، السبب) — السبب `missing` (مفيش ولا مرشح) أو `ambiguous` (أكتر من واحد).
    problems: tuple[tuple[str, str], ...]

    @property
    def is_complete(self) -> bool:
        """التلات أدوار كلهم متحددين."""
        return len(self.chosen) == len(ROLES)

    def choice(self, role: str) -> SourceChoice | None:
        """المختار لدور واحد، أو `None`."""
        return next((item for item in self.chosen if item.role == role), None)

    def problem(self, role: str) -> str | None:
        """سبب عدم تحديد دور، أو `None` لو اتحدد."""
        return next((reason for name, reason in self.problems if name == role), None)

    def candidates_for(self, role: str) -> tuple[SourceChoice, ...]:
        """كل الجداول اللي تنفع للدور ده، علشان الاختيار اليدوي."""
        return tuple(item for item in self.candidates if item.role == role)


def propose_sources(profiles: Iterable[TableProfile]) -> VatProposal:
    """وزّع الجداول على التلات أدوار، وارفض اللي مش واضح بدل ما تخمّنه."""
    candidates: list[SourceChoice] = []
    for profile in profiles:
        if not profile.usable:
            continue
        role = role_of(profile.name)
        if role is None:
            # جدول فيه فترة وضريبة بس اسمه ما يقولش دوره: مرشح للاختيار اليدوي
            # بس، مش مصدر تلقائي.
            continue
        candidates.append(
            SourceChoice(
                role=role,
                table=profile.name,
                period_column=profile.period_columns[0],
                vat_column=profile.vat_columns[0],
                period_is_date=profile.period_columns[0] in profile.date_columns,
            )
        )
    chosen: list[SourceChoice] = []
    problems: list[tuple[str, str]] = []
    for role in ROLES:
        found = [item for item in candidates if item.role == role]
        if not found:
            problems.append((role, "missing"))
        elif len(found) > 1:
            # جدولين بنفس الدور: واحد منهم بس صح، والاختيار مش شغل الاكتشاف.
            problems.append((role, "ambiguous"))
        else:
            chosen.append(found[0])
    return VatProposal(chosen=tuple(chosen), candidates=tuple(candidates), problems=tuple(problems))


def detect_sources(connection: Any, *, exclude: Iterable[str] = ()) -> VatProposal:
    """اكتشف المصادر من كل جداول المشروع المفتوح، ما عدا المستبعدة."""
    skip = {name.lower() for name in exclude}
    names = [
        str(row[0])
        for row in connection.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema NOT IN ('information_schema', 'pg_catalog') "
            "ORDER BY table_name"
        ).fetchall()
        if str(row[0]).lower() not in skip and not str(row[0]).startswith("_")
    ]
    profiles = []
    for name in names:
        try:
            profiles.append(profile_table(connection, name))
        except Exception:  # noqa: S112 - جدول ما اتقراش ما بيوقفش الاكتشاف كله
            continue
    return propose_sources(profiles)
