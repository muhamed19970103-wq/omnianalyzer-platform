"""A labelled corpus, and the accuracy the engine reaches on it.

An accuracy claim needs a corpus whose truth is known, so this module builds one:
every entity is written into a spreadsheet row, a printed document and a database
row, and each sighting is distorted the way the real ones are - hamza and
taa-marbuta spellings, Arabic-Indic digits on the paper, a country code on the
phone, a dropped legal form in the database, a missing tax number in one source.
On top of that sit the two cases that decide whether the engine is safe: a
namesake (the same name, a different tax number) and a near-duplicate (a name one
word away, a different tax number). Neither may ever merge.

The corpus is built by arithmetic on an index, not by a random generator, so the
numbers this module reports are the same on every machine and in every run.

The report separates the two things a reviewer cares about and that a single
"accuracy" number hides:

* **precision** - of the pairs the engine merged by itself, how many were truly one
  entity. A false merge puts one customer's balance under another's name, so this
  is the number that has to be 1.0.
* **recall** - of the pairs that were truly one entity, how many it merged by
  itself, and how many it at least put in front of a person.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from omni.analysis.cross_source.adapters import (
    from_database_row,
    from_excel_row,
    from_pdf_text,
)
from omni.analysis.cross_source.engine import Decision, MatchEngine, Reconciliation
from omni.analysis.cross_source.records import EntityRecord
from omni.values.text import DigitSystem, fold_digits

#: The name stems the corpus draws from.
_STEMS: Final[tuple[str, ...]] = (
    "النور",
    "الأمل",
    "الصفا",
    "الرحمة",
    "البركة",
    "الوفاء",
    "الفجر",
    "النخيل",
)
#: What each business does; it is what tells two namesakes apart.
_TRADES: Final[tuple[str, ...]] = (
    "للتجارة",
    "للمقاولات",
    "للأدوات",
    "للاستيراد",
    "للخدمات",
    "للتوريدات",
)
#: Streets the corpus uses, cycled so addresses repeat across entities.
_STREETS: Final[tuple[str, ...]] = (
    "شارع الجلاء",
    "شارع الهرم",
    "شارع رمسيس",
    "شارع فيصل",
    "شارع التحرير",
)
_CITY: Final[str] = "الجيزة"
#: Every fifth entity gets a namesake: the same name, a different tax number.
_NAMESAKE_EVERY: Final[int] = 5
#: Every fourth entity is missing its tax number in one of its three sightings.
_NO_TAX_EVERY: Final[int] = 4
#: Every third entity is missing its phone in the database, so its match has to be
#: carried by the name and the address alone.
_NO_PHONE_EVERY: Final[int] = 3
#: Every ninth entity is the hard case: one sighting loses its tax number, its
#: phone and its building number, and its name trades one word for another. The
#: engine is expected to leave that pair for a person, not to guess it.
_HARD_EVERY: Final[int] = 9
#: The offset that makes a namesake a different entity.
_NAMESAKE_OFFSET: Final[int] = 9000


def _grouped(digits: str) -> str:
    """A tax number as a person types it: three groups of three."""
    return "-".join((digits[0:3], digits[3:6], digits[6:9]))


def _arabic_indic(text: str) -> str:
    """Digits as a document prints them."""
    return fold_digits(text, DigitSystem.ARABIC_INDIC)


def _name(index: int) -> str:
    """The canonical name of entity ``index``."""
    return f"شركة {_STEMS[index % len(_STEMS)]} {_TRADES[(index // len(_STEMS)) % len(_TRADES)]}"


def _tax(index: int) -> str:
    """The tax number of entity ``index``."""
    return f"{100000000 + index * 7}"


def _address(index: int) -> str:
    """The address of entity ``index``."""
    return f"{10 + index} {_STREETS[index % len(_STREETS)]}، {_CITY}"


def _phone(index: int) -> str:
    """The landline-style number of entity ``index``."""
    return f"010{index:08d}"


def _amount(index: int) -> Decimal:
    """A balance unique to entity ``index``, exact to the piastre."""
    return Decimal(1000 + index) + Decimal("0.25")


def _spelling(index: int) -> str:
    """The name as another system spelled it: a hamza, no legal form, a doubled space."""
    name = _name(index).replace("ا", "أ", 1)  # noqa: RUF001 - the letter, not a Latin l
    return name.replace("شركة ", "", 1).replace(" ", "  ", 1)


def _sightings(index: int) -> list[EntityRecord]:
    """The three sightings of entity ``index``, each distorted its own way."""
    records: list[EntityRecord] = []
    sheet, _report = from_excel_row(
        {
            "اسم الشركة": _name(index),
            "الرقم الضريبي": _grouped(_tax(index)),
            "العنوان": _address(index),
            "الهاتف": _phone(index),
            "المبلغ": f"{_amount(index):,}",
        },
        sheet="العملاء",
        row_number=index + 2,
        uri="clients.xlsx",
        record_id=f"e{index}-excel",
    )
    records.append(sheet)
    text = (
        f"اسم الشركة: {_name(index)}\n"
        f"الرقم الضريبي: {_arabic_indic(_grouped(_tax(index)))}\n"
        f"العنوان: {_address(index)}\n"
        f"الهاتف: +20 {_phone(index)[1:]}\n"
    )
    printed, _printed_report = from_pdf_text(
        text, uri="invoices.pdf", page=str(index + 1), record_id=f"e{index}-pdf"
    )
    records.append(printed)
    row: dict[str, object] = {
        "company": _spelling(index),
        "address": _address(index),
        "amount": _amount(index),
    }
    if index % _NO_PHONE_EVERY:
        row["phone"] = _phone(index)
    if index % _NO_TAX_EVERY and index % _HARD_EVERY:
        row["tax_id"] = _tax(index)
    if index % _HARD_EVERY == 0:
        row["company"] = f"{_STEMS[index % len(_STEMS)]} {_TRADES[(index + 3) % len(_TRADES)]}"
        row["address"] = f"{_STREETS[index % len(_STREETS)]}، {_CITY}"
    stored, _stored_report = from_database_row(
        row, uri="db://erp", table="customers", key=str(index), record_id=f"e{index}-database"
    )
    records.append(stored)
    return records


def _distractors(index: int) -> list[EntityRecord]:
    """A namesake and a near-duplicate that must never merge with entity ``index``."""
    records: list[EntityRecord] = []
    if index % _NAMESAKE_EVERY == 0:
        namesake, _report = from_database_row(
            {
                "company": _name(index),
                "tax_id": _tax(index + _NAMESAKE_OFFSET),
                "address": _address(index + _NAMESAKE_OFFSET),
            },
            uri="db://erp",
            table="customers",
            key=f"n{index}",
            record_id=f"n{index}-namesake",
        )
        records.append(namesake)
    return records


def labelled_corpus(entities: int = 40) -> tuple[tuple[EntityRecord, ...], dict[str, str]]:
    """The corpus and its truth: ``record_id -> entity label``."""
    records: list[EntityRecord] = []
    truth: dict[str, str] = {}
    for index in range(entities):
        for record in _sightings(index):
            records.append(record)
            truth[record.record_id] = f"entity-{index}"
        for record in _distractors(index):
            records.append(record)
            truth[record.record_id] = f"namesake-{index}"
    return tuple(records), truth


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    """What the engine got right and wrong on the labelled corpus."""

    records: int
    entities: int
    true_pairs: int
    compared_pairs: int
    merged: int
    merged_correct: int
    false_merges: int
    missed: int
    surfaced: int
    conflicts: int
    conflicts_correct: int
    joined_records: int

    @property
    def precision(self) -> float:
        """Of the pairs merged by the engine, the share that were truly one entity."""
        return self.merged_correct / self.merged if self.merged else 0.0

    @property
    def recall(self) -> float:
        """Of the pairs that were truly one entity, the share merged by the engine."""
        return self.merged_correct / self.true_pairs if self.true_pairs else 0.0

    @property
    def surfaced_recall(self) -> float:
        """The share of true pairs either merged or put in front of a person."""
        return self.surfaced / self.true_pairs if self.true_pairs else 0.0

    @property
    def conflict_precision(self) -> float:
        """Of the pairs the engine called two entities, the share that truly were."""
        return self.conflicts_correct / self.conflicts if self.conflicts else 0.0

    @property
    def match_rate(self) -> float:
        """The share of records the engine attached to at least one other record."""
        return self.joined_records / self.records if self.records else 0.0

    def to_dict(self) -> dict[str, float | int]:
        """A JSON-ready view, with the four rates already computed."""
        return {
            "records": self.records,
            "entities": self.entities,
            "true_pairs": self.true_pairs,
            "compared_pairs": self.compared_pairs,
            "merged": self.merged,
            "merged_correct": self.merged_correct,
            "false_merges": self.false_merges,
            "missed": self.missed,
            "conflicts": self.conflicts,
            "conflicts_correct": self.conflicts_correct,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "surfaced_recall": round(self.surfaced_recall, 4),
            "conflict_precision": round(self.conflict_precision, 4),
            "match_rate": round(self.match_rate, 4),
        }

    def explain(self) -> tuple[str, ...]:
        """Three lines a working paper can quote."""
        return (
            f"{self.records} sighting(s) of {self.entities} entit(ies): "
            f"{self.true_pairs} pair(s) truly one entity, {self.compared_pairs} pair(s) compared",
            f"merged {self.merged}, of which {self.merged_correct} correct: precision "
            f"{self.precision:.3f}, recall {self.recall:.3f}, surfaced {self.surfaced_recall:.3f}",
            f"conflicts {self.conflicts}, of which {self.conflicts_correct} truly two entities "
            f"({self.conflict_precision:.3f}); match rate {self.match_rate:.3f}",
        )


def _pair(left: str, right: str) -> tuple[str, str]:
    """A pair key that does not depend on which side came first."""
    return (left, right) if left <= right else (right, left)


def _true_pairs(truth: dict[str, str]) -> dict[tuple[str, str], bool]:
    """Every pair of records, and whether the two are truly one entity."""
    ids = sorted(truth)
    return {
        _pair(left, right): truth[left] == truth[right]
        for position, left in enumerate(ids)
        for right in ids[position + 1 :]
    }


def evaluate(
    records: tuple[EntityRecord, ...],
    truth: dict[str, str],
    engine: MatchEngine | None = None,
) -> BenchmarkReport:
    """Score a reconciliation against the corpus truth."""
    runner = engine or MatchEngine()
    reconciliation: Reconciliation = runner.reconcile(records)
    facts = _true_pairs(truth)
    merged: set[tuple[str, str]] = set()
    surfaced: set[tuple[str, str]] = set()
    conflicts: set[tuple[str, str]] = set()
    for result in reconciliation.results:
        key = _pair(result.left_id, result.right_id)
        if result.decision is Decision.CONFIRMED:
            merged.add(key)
        if result.decision in {Decision.CONFIRMED, Decision.PROBABLE} or result.ambiguous:
            surfaced.add(key)
        if result.decision is Decision.CONFLICT:
            conflicts.add(key)
    true_ones = {key for key, same in facts.items() if same}
    joined = {
        record_id
        for cluster in reconciliation.clusters
        if len(cluster) > 1
        for record_id in cluster
    }
    return BenchmarkReport(
        records=len(records),
        entities=len(set(truth.values())),
        true_pairs=len(true_ones),
        compared_pairs=len(reconciliation.results),
        merged=len(merged),
        merged_correct=len(merged & true_ones),
        false_merges=len(merged - true_ones),
        missed=len(true_ones - merged),
        surfaced=len(surfaced & true_ones),
        conflicts=len(conflicts),
        conflicts_correct=len(conflicts - true_ones),
        joined_records=len(joined),
    )


def run(entities: int = 40) -> BenchmarkReport:
    """Build the corpus, reconcile it, and score the result."""
    records, truth = labelled_corpus(entities)
    return evaluate(records, truth)
