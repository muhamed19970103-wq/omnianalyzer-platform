"""ميزان المراجعة وكشف حساب العميل: تقريرين بيتقراوا أكتر من أي تقرير تاني.

الرقم بيتحسب بره طبقة التقارير، زي كل التقارير هنا. المكان ده بياخد الأرقام
جاهزة (``Decimal``) ومعاها مصدرها، وبيتحقق منها قبل ما يطبع، وبيوقف برسالة
بتقول الصف اللي فيه المشكلة لو مش مطابقة:

* **ميزان المراجعة**: رصيد كل حساب = مدين − دائن، والمجاميع = مجموع الصفوف،
  والميزان اللي مش متوازن مبيتطبعش من غير تفسير من اللي عمله، لأن ميزان مش
  متوازن بيتطبع ساكت معناه إن حد هيبني عليه شغل غلط.
* **كشف الحساب**: كل رصيد تراكمي = اللي قبله + مدين − دائن، وآخر سطر = الرصيد
  الختامي، وأول حركة = الرصيد الافتتاحي + حركتها.

التحقق ده مش حساب: الأرقام اللي بتتطبع هي أرقام اللي عمل التقرير، والقاعدة
بس بتقارنها. والسالبة بتتطبع بين قوسين زي باقي التقارير.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from omni.reporting import engine
from omni.reporting.model import Paragraph, Report, ReportError, Section, Table
from omni.reporting.provenance import ProvenanceRef

__all__ = [
    "AccountLine",
    "CustomerStatement",
    "StatementLine",
    "customer_statement",
    "trial_balance",
]

#: الوحدة اللي أرقام التقارير دي بتتكتب بيها، واللي بتخلي القوسين يشتغلوا.
CURRENCY = "جنيه"


@dataclass(frozen=True)
class AccountLine:
    """حساب واحد في ميزان المراجعة، بأرقامه كما جت من الدفتر."""

    code: str
    name_ar: str
    name_en: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


@dataclass(frozen=True)
class StatementLine:
    """حركة واحدة في كشف الحساب، والرصيد بعدها كما حسبها اللي عمل التقرير."""

    date: str
    document: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


@dataclass(frozen=True)
class CustomerStatement:
    """كشف حساب عميل واحد: الافتتاحي، حركاته، والختامي."""

    customer_ar: str
    customer_en: str
    opening: Decimal
    closing: Decimal
    lines: tuple[StatementLine, ...]


def _sources(ref: ProvenanceRef) -> dict[str, dict[str, Any]]:
    """المصدر الواحد اللي التقرير بيقوله: ملف على القرص ببصمته."""
    return {
        ref.source_id: {
            "path": ref.path,
            "sha256": ref.sha256,
            "page": ref.page,
            "title": ref.title,
        }
    }


def _money(label_ar: str, label_en: str, value: Decimal, ref: ProvenanceRef) -> Any:
    """خانة فلوس: القيمة زي ما جت، ومصدرها معاها."""
    return engine.number(label_ar, label_en, lambda: value, unit=CURRENCY, ref=ref, places=2)


def _check_trial_balance(
    accounts: Sequence[AccountLine],
    debit_total: Decimal,
    credit_total: Decimal,
    balance_total: Decimal,
    unbalanced_ar: str,
) -> None:
    """الميزان مطابق للي بيقوله عن نفسه؟ وإلا مفيش تقرير."""
    for line in accounts:
        if line.balance != line.debit - line.credit:
            raise ReportError(
                f"{line.code} {line.name_ar}: الرصيد {line.balance} مش مدين − دائن"
                f" ({line.debit} − {line.credit})"
            )
    if sum((line.debit for line in accounts), Decimal(0)) != debit_total:
        raise ReportError("إجمالي المدين اللي اتقال مش مجموع المدين في الصفوف")
    if sum((line.credit for line in accounts), Decimal(0)) != credit_total:
        raise ReportError("إجمالي الدائن اللي اتقال مش مجموع الدائن في الصفوف")
    if sum((line.balance for line in accounts), Decimal(0)) != balance_total:
        raise ReportError("إجمالي الأرصدة اللي اتقال مش مجموع الأرصدة في الصفوف")
    if debit_total != credit_total and not unbalanced_ar:
        raise ReportError(
            f"الميزان مش متوازن: مدين {debit_total} ودائن {credit_total}."
            " لازم تفسير من اللي عمل التقرير قبل ما يتطبع"
        )


def trial_balance(
    *,
    accounts: Sequence[AccountLine],
    debit_total: Decimal,
    credit_total: Decimal,
    balance_total: Decimal,
    ref: ProvenanceRef,
    root: str | Path = ".",
    client_ar: str = "",
    client_en: str = "",
    stamp: str = "",
    as_of_ar: str = "",
    as_of_en: str = "",
    note_ar: str = "",
    note_en: str = "",
    unbalanced_ar: str = "",
    unbalanced_en: str = "",
) -> Report:
    """ميزان مراجعة جاهز للطبع: حساب لكل صف، والمجاميع تحتهم."""
    _check_trial_balance(accounts, debit_total, credit_total, balance_total, unbalanced_ar)
    rows: list[list[Any]] = [
        [
            line.code,
            line.name_ar,
            _money(f"{line.code} مدين", f"{line.code} debit", line.debit, ref),
            _money(f"{line.code} دائن", f"{line.code} credit", line.credit, ref),
            _money(f"{line.code} رصيد", f"{line.code} balance", line.balance, ref),
        ]
        for line in accounts
    ]
    rows.append(
        [
            "",
            "الإجمالي",
            _money("إجمالي المدين", "total debit", debit_total, ref),
            _money("إجمالي الدائن", "total credit", credit_total, ref),
            _money("إجمالي الأرصدة", "total balances", balance_total, ref),
        ]
    )
    blocks: list[Paragraph | Table] = []
    if note_ar or note_en:
        blocks.append(engine.paragraph(note_ar, note_en))
    # العنوان في ترويسة كل صفحة، فالقسم مش بيكرر نفس الكلمة: بيقول التاريخ،
    # والجدول بيقول اللي جواه.
    heading_ar = "أرصدة الحسابات" + (f" كما في {as_of_ar}" if as_of_ar else "")
    heading_en = "Account balances" + (f" as at {as_of_en}" if as_of_en else "")
    blocks.append(
        engine.table(
            "أرصدة الحسابات المدينة والدائنة",
            "Debit and credit balances",
            ["كود الحساب", "اسم الحساب", "مدين", "دائن", "الرصيد"],
            ["Account", "Name", "Debit", "Credit", "Balance"],
            rows,
        )
    )
    if unbalanced_ar or unbalanced_en:
        blocks.append(engine.paragraph(unbalanced_ar, unbalanced_en))
    section = engine.section(heading_ar, heading_en, blocks)
    return engine.build(
        "ميزان المراجعة",
        "Trial balance",
        profession="accountant",
        sections=[section],
        sources=_sources(ref),
        root=root,
        client_ar=client_ar,
        client_en=client_en,
        stamp=stamp,
    )


def _check_statement(customer: CustomerStatement) -> None:
    """الرصيد التراكمي مطابق للحركات؟ وإلا مفيش كشف."""
    running = customer.opening
    for line in customer.lines:
        expected = running + line.debit - line.credit
        if line.balance != expected:
            raise ReportError(
                f"{customer.customer_ar} — {line.date} {line.document}:"
                f" الرصيد {line.balance} مش {running} + {line.debit} − {line.credit}"
            )
        running = line.balance
    if running != customer.closing:
        raise ReportError(
            f"{customer.customer_ar}: الرصيد الختامي {customer.closing} مش آخر رصيد {running}"
        )


def customer_statement(
    *,
    customers: Sequence[CustomerStatement],
    ref: ProvenanceRef,
    root: str | Path = ".",
    client_ar: str = "",
    client_en: str = "",
    stamp: str = "",
) -> Report:
    """كشف حساب لكل عميل، وكل عميل بيبدأ صفحة جديدة."""
    if not customers:
        raise ReportError("كشف الحساب محتاج عميل واحد على الأقل")
    sections: list[Section] = []
    for index, customer in enumerate(customers):
        _check_statement(customer)
        rows: list[list[Any]] = [
            [
                "",
                "رصيد افتتاحي",
                "",
                "",
                _money(f"{customer.customer_ar} افتتاحي", "opening", customer.opening, ref),
            ]
        ]
        for line in customer.lines:
            label = f"{customer.customer_ar} {line.date} {line.document}"
            rows.append(
                [
                    line.date,
                    line.document,
                    _money(f"{label} مدين", "debit", line.debit, ref),
                    _money(f"{label} دائن", "credit", line.credit, ref),
                    _money(f"{label} رصيد", "balance", line.balance, ref),
                ]
            )
        rows.append(
            [
                "",
                "الرصيد الختامي",
                "",
                "",
                _money(f"{customer.customer_ar} ختامي", "closing", customer.closing, ref),
            ]
        )
        sections.append(
            engine.section(
                f"كشف حساب {customer.customer_ar}",
                f"Statement — {customer.customer_en}",
                [
                    engine.table(
                        "حركة الحساب",
                        "Account movements",
                        ["التاريخ", "المستند", "مدين", "دائن", "الرصيد"],
                        ["Date", "Document", "Debit", "Credit", "Balance"],
                        rows,
                    )
                ],
                break_before=index > 0,
            )
        )
    return engine.build(
        "كشوف حساب العملاء",
        "Customer statements",
        profession="accountant",
        sections=sections,
        sources=_sources(ref),
        root=root,
        client_ar=client_ar,
        client_en=client_en,
        stamp=stamp,
    )
