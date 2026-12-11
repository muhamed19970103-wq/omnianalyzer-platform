"""سجل واحد لكل كيان، ومصدر كل قيمة جنبه.

الشاشة القديمة بتحط مصدرين جنب بعض وتقارن صفوف. اللي المستخدم محتاجه في المراجعة
حاجة تانية: الشركة نفسها جاية من إكسل ومن PDF ومن قاعدة بيانات، وعايز صف واحد
يقول «دي نفس الشركة» وكل قيمة فيه معاها الملف والصفحة أو الشيت والصف اللي اتقرأت
منه. الملف ده هو الجسر: بيقرا كل عرض من الاتصال، يحوّل صفوفه لسجلات المحرك
(`EntityRecord`)، يخلي `MatchEngine` يجمّعهم، ويرجّع صف واحد لكل كيان.

الحد اللي بيحترمه: الحقل اللي المصادر بتختلف فيه **بيتعلّم**، ما بيتشالش ولا
بيتاخد أول قيمة تجي. والقرار الضعيف (`probable`) بيوصل للشاشة محتاج مراجعة.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from omni.analysis.cross_source.adapters import from_mapping, report_warnings
from omni.analysis.cross_source.engine import MatchEngine, Reconciliation
from omni.analysis.cross_source.entities import Entity
from omni.analysis.cross_source.records import EntityRecord, SourceKind, SourceStamp
from omni.branding.catalog import t
from omni.core.exceptions import OmniValueError
from omni.core.sql_ident import quote_name

#: حالة الصف: كل المصادر بتقول نفس الحاجة، أو بتختلف، أو الكيان ظهر في مصدر واحد،
#: أو التجميع نفسه محتاج مراجعة بشرية.
LINK_SAME: Final[str] = "same"
LINK_DIFFERS: Final[str] = "differs"
LINK_ONLY_ONE: Final[str] = "only_one"
LINK_NEEDS_REVIEW: Final[str] = "needs_review"

#: الحقول اللي بتتعرض في عمود لوحدها، بالترتيب اللي القارئ بيبص بيه.
FIELD_ORDER: Final[tuple[str, ...]] = ("name", "tax_id", "phone", "email", "address", "amount")

#: أقل عدد مصادر يخلي «مصدرين بيتفقوا» معنى: واحد لوحده مش اتفاق.
TWO_SOURCES: Final[int] = 2


@dataclass(frozen=True, slots=True)
class LinkedSource:
    """مصدر واحد: عرض في الاتصال، وعمود المبلغ، وعمود المفتاح لو المستخدم حدده.

    ``location_column`` هو العمود اللي بيقول مكان الصف جوه المصدر الأصلي: عمود
    «الصفحة» في PDF، أو رقم الصف في الشيت. لو مش موجود، رقم الصف في العرض هو اللي
    بيتكتب، وده أضعف من اسم الصفحة بس أصدق من سكوت.
    """

    label: str
    view: str
    amount_column: str = ""
    key_column: str = ""
    kind: SourceKind = SourceKind.DATABASE
    location_column: str = ""

    def stamp(self, location: str) -> SourceStamp:
        """مكان القراءة اللي بيتكتب في المحرك عشان القرار يفضل قابل للتتبع."""
        return SourceStamp(kind=self.kind, uri=self.view, location=location)


@dataclass(frozen=True, slots=True)
class LinkedValue:
    """قيمة واحدة في صف الكيان، ومعاها المكان اللي اتقرأت منه بالحرف."""

    field: str
    value: str
    source: str
    location: str
    sha256: str = ""
    #: تحذيرات المحوّل على الصف اللي جابت القيمة دي: حقل اتقرا بالشمارة أو
    #: عمود مش مفهوم. قبل كده كانت بتترمي، فوضع السجل كان مالوش تحذير خالص.
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, str | list[str]]:
        """تمثيل للتصدير والاختبارات، بالحقول اللي الشاشة بتعرضها."""
        return {
            "field": self.field,
            "value": self.value,
            "source": self.source,
            "location": self.location,
            "sha256": self.sha256,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True, slots=True)
class LinkedRow:
    """كيان واحد بعد التجميع: صف واحد مهما كان عدد المصادر اللي شافته."""

    entity_id: str
    state: str
    members: tuple[str, ...]
    values: tuple[LinkedValue, ...]
    conflicts: tuple[str, ...] = ()
    amounts: tuple[tuple[str, Decimal | None], ...] = ()
    difference: Decimal | None = None
    confidence: float = 1.0
    needs_review: bool = False

    def values_of(self, field: str) -> tuple[LinkedValue, ...]:
        """كل القيم اللي وصلت للحقل ده، بواحد لكل مصدر قال حاجة عنه."""
        return tuple(item for item in self.values if item.field == field)

    def agreed(self, field: str) -> bool:
        """هل كل المصادر قالت نفس القيمة في الحقل ده؟."""
        return field not in self.conflicts

    def to_dict(self) -> dict[str, object]:
        """تمثيل JSON للصف، وكل قيمة فيه ومعاها مصدرها."""
        return {
            "entity_id": self.entity_id,
            "state": self.state,
            "members": list(self.members),
            "values": [item.to_dict() for item in self.values],
            "conflicts": list(self.conflicts),
            "amounts": [
                [source, None if amount is None else str(amount)] for source, amount in self.amounts
            ],
            "difference": None if self.difference is None else str(self.difference),
            "confidence": round(self.confidence, 6),
            "needs_review": self.needs_review,
        }


@dataclass(frozen=True, slots=True)
class LinkedReconciliation:
    """نتيجة التجميع: صف لكل كيان، والمجاميع اللي الشاشة بتقولها في سطر واحد."""

    rows: tuple[LinkedRow, ...] = ()
    sources: tuple[str, ...] = ()
    records: int = 0
    reconciliation: Reconciliation | None = None

    @property
    def entities(self) -> int:
        """عدد الكيانات اللي الصفوف بتقولها."""
        return len(self.rows)

    @property
    def counts(self) -> dict[str, int]:
        """كام صف في كل حالة، بكل الحالات موجودة حتى لو صفر."""
        counts = dict.fromkeys((LINK_SAME, LINK_DIFFERS, LINK_ONLY_ONE, LINK_NEEDS_REVIEW), 0)
        for row in self.rows:
            counts[row.state] = counts.get(row.state, 0) + 1
        return counts

    def to_dict(self) -> dict[str, object]:
        """تمثيل JSON للشاشة والتصدير."""
        return {
            "sources": list(self.sources),
            "records": self.records,
            "entities": self.entities,
            "counts": self.counts,
            "rows": [row.to_dict() for row in self.rows],
        }


def _view_rows(connection: Any, view: str) -> list[dict[str, Any]]:
    """اقرأ العرض كله بأسماء أعمدته.

    اسم العرض جاي من قايمة الشاشة ومقتبس، مش نص حر من المستخدم.
    """
    cursor = connection.execute(f"SELECT * FROM {quote_name(view)}")  # noqa: S608
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def _text(value: object) -> str:
    """نص الخلية زي ما هو، من غير تحويل صامت."""
    if value is None:
        return ""
    return str(value).strip()


def _location(source: LinkedSource, row: Mapping[str, Any], index: int) -> str:
    """مكان الصف: العمود اللي بيقول الصفحة أو الصف، وإلا رقمه في العرض."""
    if source.location_column:
        marked = _text(row.get(source.location_column))
        if marked:
            return marked
    # «row 1» إنجليزي ومش مكان بيفهمه المحاسب؛ المكان بيتقال زي باقي الشاشة.
    return t("shell.cross_source.place.row", number=str(index + 2))


def _field_values(record: EntityRecord) -> list[tuple[str, str]]:
    """قيم السجل، كل واحدة باسم الحقل اللي الشاشة بتعرفه."""
    values: list[tuple[str, str]] = []
    if record.name:
        values.append(("name", record.name))
    for identifier in record.identifiers:
        values.append((identifier.kind.value, identifier.raw))
    for field, text in (
        ("phone", record.phone),
        ("email", record.email),
        ("address", record.address),
    ):
        if text:
            values.append((field, text))
    if record.amount is not None:
        values.append(("amount", str(record.amount)))
    return values


def _row_state(
    entity: Entity,
    conflicts: tuple[str, ...],
    amounts: tuple[tuple[str, Decimal | None], ...],
    source_count: int,
) -> str:
    """حالة الصف من اللي المصادر قالته، مش من ثقة المحرك لوحدها.

    العدد اللي بيتحسب هو عدد المصادر اللي شافت الكيان، مش عدد أنواعها: تلات عروض
    في نفس الاتصال كلها «قاعدة بيانات» وبرضه تلات مصادر، ولو حسبنا الأنواع كان
    صف شافته تلات مصادر هيتقال عليه «في مصدر واحد».
    """
    if entity.needs_review:
        return LINK_NEEDS_REVIEW
    if source_count < TWO_SOURCES:
        return LINK_ONLY_ONE
    known = {amount for _source, amount in amounts if amount is not None}
    if conflicts or len(known) > 1:
        return LINK_DIFFERS
    return LINK_SAME


def _difference(amounts: Sequence[tuple[str, Decimal | None]]) -> Decimal | None:
    """الفرق بين أعلى وأقل مبلغ اتقرأ، أو صفر لو كلهم متساويين، أو None لو أقل من اتنين."""
    known = [amount for _source, amount in amounts if amount is not None]
    if len(known) < TWO_SOURCES:
        return None
    return max(known) - min(known)


def link_sources(
    connection: Any,
    sources: Sequence[LinkedSource],
    *,
    engine: MatchEngine | None = None,
) -> LinkedReconciliation:
    """جمّع صفوف كل المصادر في كيان واحد لكل شركة أو حساب.

    بترجع صف لكل كيان، وكل قيمة فيه معاها الملف والمكان. المصادر بتتقرا من نفس
    الاتصال المفتوح، فمفيش ملف بيتفتح مرتين ولا نسخة تانية من البيانات.
    """
    chosen = tuple(source for source in sources if source.view)
    if not chosen:
        raise OmniValueError(
            "the linked record needs at least one source to read",
            code="OMNI-XSRC-010",
            context={"sources": len(sources)},
        )
    labels = [source.label or source.view for source in chosen]
    records: list[EntityRecord] = []
    locations: dict[str, tuple[str, str]] = {}
    row_warnings: dict[str, tuple[str, ...]] = {}
    for source in chosen:
        label = source.label or source.view
        for index, row in enumerate(_view_rows(connection, source.view)):
            place = _location(source, row, index)
            record_id = f"{source.view}#{index}"
            record, report = from_mapping(row, source=source.stamp(place), record_id=record_id)
            records.append(record)
            row_warnings[record_id] = report_warnings(report)
            locations[record_id] = (label, place)
    reconciliation = (engine or MatchEngine()).reconcile(records)
    by_id = {record.record_id: record for record in records}
    rows: list[LinkedRow] = []
    for cluster in reconciliation.clusters:
        detail = reconciliation.entity_detail(cluster[0])
        members = tuple(cluster)
        values: list[LinkedValue] = []
        seen: dict[str, list[str]] = {}
        for record_id in members:
            record = by_id[record_id]
            label, place = locations[record_id]
            for field, text in _field_values(record):
                values.append(
                    LinkedValue(
                        field=field,
                        value=text,
                        source=label,
                        location=place,
                        sha256=record.source.sha256,
                        warnings=row_warnings.get(record_id, ()),
                    )
                )
                bucket = seen.setdefault(field, [])
                if text not in bucket:
                    bucket.append(text)
        conflicts = tuple(field for field, distinct in seen.items() if len(distinct) > 1)
        amounts = tuple((locations[record_id][0], by_id[record_id].amount) for record_id in members)
        confidence = detail.confidence if detail is not None else 1.0
        needs_review = bool(detail.needs_review) if detail is not None else False
        rows.append(
            LinkedRow(
                entity_id=detail.entity_id if detail is not None else members[0],
                state=_row_state(
                    detail if detail is not None else Entity(entity_id=members[0]),
                    conflicts,
                    amounts,
                    len({locations[record_id][0] for record_id in members}),
                ),
                members=members,
                values=tuple(values),
                conflicts=conflicts,
                amounts=amounts,
                difference=_difference(amounts),
                confidence=confidence,
                needs_review=needs_review,
            )
        )
    return LinkedReconciliation(
        rows=tuple(rows),
        sources=tuple(dict.fromkeys(labels)),
        records=len(records),
        reconciliation=reconciliation,
    )
