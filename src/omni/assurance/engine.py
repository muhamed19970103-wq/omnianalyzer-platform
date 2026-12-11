"""The assurance checks the screen calls on the table it has open.

One entry point: :func:`run_assurance`. It reads the open table through a DuckDB
connection, runs every rule the view's columns make possible, and returns a list
of :class:`Finding` in Arabic, each carrying the rule that produced it, how
serious it is, and the row, column and amount a reviewer needs to look at.

The rules are the ones an auditor asks for first:

* a journal entry whose debits and credits do not balance;
* a posting dated before the document it posts;
* a negative amount in a column that should only ever hold positives;
* the same posting recorded twice;
* a gap in a running number;
* a group whose stated total is not the sum of its details;
* a movement with no document behind it.

Nothing here reaches the screen by itself: the caller passes a connection and a
:class:`View` describing the columns, and decides how to show what comes back.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from omni.assurance.benford import benford_test
from omni.assurance.holidays import (
    HOLIDAY_YEARS,
    by_day,
    coverage,
    decision_for,
    grade_for,
    official_holidays,
)
from omni.core.exceptions import OmniValueError
from omni.core.sql_ident import quote_name
from omni.format.numbers import number_text

#: Every SQL string below is built from names that passed _identifier(), which is
#: why the S608 "possible injection" warnings on those statements are suppressed
#: on the statement itself rather than silenced project-wide.
SQL_NOTE: Final = "identifiers are validated by _identifier"

#: A column or view name this module will put into SQL: a plain identifier and
#: nothing else. Anything richer is refused rather than escaped.

#: Money is compared to the cent; a half-cent difference is a rounding artefact,
#: not an unbalanced entry.
CENT: Final = Decimal("0.01")

#: A duplicate needs at least two columns to be identified by; one column alone
#: would call every repeated value a duplicate posting.
MIN_DUPLICATE_KEY_COLUMNS: Final = 2

#: How many missing numbers a gap finding spells out before it trails off.
GAP_SAMPLE: Final = 10

#: A posting this many days after its document is late enough to ask about.
LATE_POSTING_DAYS: Final = 30

#: Egypt's weekend, in Python's weekday numbering: Friday and Saturday.
FRIDAY: Final = 4
EGYPT_WEEKEND: Final = (FRIDAY, 5)

#: Days in a week, for turning a driver's weekday number into Python's.
DAYS_IN_WEEK: Final = 7

#: Amounts that are exact multiples of this are the round numbers fraud hides in.
ROUND_AMOUNT_STEP: Final = Decimal("1000")
#: The smallest base that still means "a round number" rather than "any number".
MIN_ROUND_BASE: Final = 10

#: A band just under an approval limit, as a share of that limit.
APPROVAL_BAND: Final = Decimal("0.05")

#: How many amounts the digit test reads before it stops. A distribution test needs
#: the population, not a page of it, so the cap is high but finite.
BENFORD_SAMPLE: Final = 200_000

#: The p-value the chi-square has to fall below before a band verdict is reported.
BENFORD_REJECTS_BELOW: Final = 0.05

#: A first-digit distribution this far from Benford's is worth a reviewer's look.
#: "marginal" is included: on a real ledger, marginal is where the questions start.
BENFORD_SUSPECT: Final = ("marginal", "nonconformity")

#: How many findings one rule may return, so a broken table cannot flood a screen.
MAX_FINDINGS_PER_RULE: Final = 200

#: Above this many numbers between the declared start and the highest present, the
#: gap is counted without listing every missing number.
MAX_SEQUENCE_SPAN: Final = 2_000_000

#: Hours in a day, so the workday window has a named upper bound.
HOURS_IN_DAY: Final = 24


class Severity(StrEnum):
    """How loudly a finding asks to be looked at."""

    ERROR = "خطأ"
    WARNING = "تحذير"
    NOTE = "ملاحظة"


#: Order findings by severity: errors first, notes last.
SEVERITY_ORDER: Final = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.NOTE: 2}


@dataclass(frozen=True, slots=True)
class Reference:
    """Where in the open table the reviewer has to look."""

    row: int | None = None
    column: str = ""
    amount: str = ""
    key: str = ""

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "row": self.row,
            "column": self.column,
            "amount": self.amount,
            "key": self.key,
        }


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing worth a reviewer's attention, in the words they read."""

    rule_id: str
    severity: Severity
    title_ar: str
    detail_ar: str
    reference: Reference = field(default_factory=Reference)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "rule_id": self.rule_id,
            "severity": str(self.severity),
            "title_ar": self.title_ar,
            "detail_ar": self.detail_ar,
            "reference": self.reference.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class Context:
    """What the rules need that is not in the table.

    ``today`` is passed in rather than read from the clock, so the same table and
    the same context always produce the same findings.
    """

    today: date


@dataclass(frozen=True, slots=True)
class View:
    """The open table, and which of its columns play which part.

    A rule runs only when the columns it needs are named here, so the same call
    works on a ledger, a bank statement or an expense list without the caller
    having to know which checks apply.
    """

    name: str = "src"
    row_column: str | None = None
    entry_column: str | None = None
    debit_column: str | None = None
    credit_column: str | None = None
    amount_column: str | None = None
    account_column: str | None = None
    document_column: str | None = None
    document_date_column: str | None = None
    posting_date_column: str | None = None
    sequence_column: str | None = None
    #: The number a running series is supposed to start at. A series numbered from
    #: 5 onwards is missing 1 to 4 unless the documents say they start at 5.
    sequence_start: int = 1
    #: A column holding the time of day a movement was posted, if the source has one.
    posting_time_column: str | None = None
    #: The hours a business posts in. Declared, not hidden in the rule.
    workday_start: int = 8
    workday_end: int = 18
    #: The zone those hours are stated in, for a posting timestamp that carries an
    #: offset. Without it the clock is read in the session's zone, which for a
    #: server session is UTC and not the client's business day.
    workday_tz: str | None = None
    #: How few uses make an account rare.
    rare_account_uses: int = 3
    #: The round base the round-amount check measures against, and says it measured.
    round_base: int = 1000
    group_column: str | None = None
    total_column: str | None = None
    detail_column: str | None = None
    approval_limit: Decimal | None = None

    def named(self) -> dict[str, str]:
        """Every column this view names, by role."""
        return {
            role: value
            for role, value in (
                ("row", self.row_column),
                ("entry", self.entry_column),
                ("debit", self.debit_column),
                ("credit", self.credit_column),
                ("amount", self.amount_column),
                ("account", self.account_column),
                ("document", self.document_column),
                ("document_date", self.document_date_column),
                ("posting_date", self.posting_date_column),
                ("sequence", self.sequence_column),
                ("group", self.group_column),
                ("total", self.total_column),
                ("detail", self.detail_column),
            )
            if value
        }


def _identifier(name: str) -> str:
    """A column or view name as one quoted SQL identifier.

    This used to refuse any name that was not a plain identifier, which killed
    the window on a real file whose headers are Arabic with spaces and brackets,
    and it was a second, different rule for the same question. It now goes
    through ``quote_name`` like every other caller: the name keeps its exact
    characters and the quote character is doubled, so it stays one identifier.
    """
    return quote_name(name)


def _money(value: Any) -> Decimal:
    """A database number as a decimal, refusing anything that is not a number."""
    if value is None:
        return Decimal("0")
    try:
        return Decimal(str(value)).quantize(CENT)
    except (InvalidOperation, ValueError) as error:
        raise OmniValueError(f"قيمة مالية غير صالحة في الجدول: {value!r}") from error


def _text(value: Any) -> str:
    """A cell as a reviewer reads it: an empty cell is a dash, never "None"."""
    return "—" if value is None else str(value)


def _amount_text(value: Any) -> str:
    """An amount as a reviewer writes it: thousands separated, two decimals."""
    return number_text(_money(value), "money")


def _rows(connection: Any, sql: str, params: dict[str, Any] | None = None) -> list[tuple[Any, ...]]:
    """Run a query and return its rows, naming the failure in Arabic."""
    try:
        return list(connection.execute(sql, params or {}).fetchall())
    except Exception as error:
        raise OmniValueError(
            "تعذّر تنفيذ الفحص على الجدول المفتوح. راجع أسماء الأعمدة في إعدادات الفحص. "
            f"(السبب: {error})"
        ) from error


def _rule_unbalanced(connection: Any, view: View, _context: Context) -> list[Finding]:
    """An entry whose debits and credits do not meet."""
    if not (view.entry_column and view.debit_column and view.credit_column):
        return []
    entry, debit, credit = (
        _identifier(view.entry_column),
        _identifier(view.debit_column),
        _identifier(view.credit_column),
    )
    sql = (
        f"SELECT {entry} AS k, sum(coalesce({debit}, 0)) AS d, "  # noqa: S608
        f"sum(coalesce({credit}, 0)) AS c "
        f"FROM {_identifier(view.name)} GROUP BY 1 "
        f"HAVING abs(sum(coalesce({debit}, 0)) - sum(coalesce({credit}, 0))) >= 0.01 "
        f"ORDER BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    findings = []
    for key, debits, credits in _rows(connection, sql):
        difference = _money(debits) - _money(credits)
        findings.append(
            Finding(
                rule_id="UNBALANCED_ENTRY",
                severity=Severity.ERROR,
                title_ar="قيد غير متوازن",
                detail_ar=(
                    f"القيد {key}: المدين {_amount_text(debits)} والدائن {_amount_text(credits)}، "
                    f"والفرق {_amount_text(difference)}. لازم يتساوى الطرفان."
                ),
                reference=Reference(
                    column=view.debit_column, amount=f"{difference:.2f}", key=str(key)
                ),
            )
        )
    return findings


def _rule_reversed_dates(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A posting dated before the document it posts."""
    if not (view.document_date_column and view.posting_date_column):
        return []
    document, posting = (
        _identifier(view.document_date_column),
        _identifier(view.posting_date_column),
    )
    row = _identifier(view.row_column) if view.row_column else "NULL"
    sql = (
        f"SELECT {row} AS r, {_fetchable(connection, view, view.document_date_column or '')} AS d, "  # noqa: S608
        f"{_fetchable(connection, view, view.posting_date_column or '')} AS p "
        f"FROM {_identifier(view.name)} "
        f"WHERE {document} IS NOT NULL AND {posting} IS NOT NULL AND {posting} < {document} "
        f"ORDER BY {posting} LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="REVERSED_DATE",
            severity=Severity.WARNING,
            title_ar="تاريخ تسجيل قبل تاريخ المستند",
            detail_ar=(
                f"تاريخ المستند {document_value} بعد تاريخ التسجيل {posting_value}. "
                "التسجيل قبل إنشاء المستند يحتاج تفسيرًا."
            ),
            reference=Reference(row=_row_number(row_value), column=view.posting_date_column),
        )
        for row_value, document_value, posting_value in _rows(connection, sql)
    ]


def _row_number(value: Any) -> int | None:
    """The row the query named, when it named one."""
    return None if value is None else int(value)


def _rule_negative_amounts(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A negative amount in a column that should only hold positives."""
    columns = [
        column for column in (view.amount_column, view.debit_column, view.credit_column) if column
    ]
    findings: list[Finding] = []
    for column in columns:
        row = _identifier(view.row_column) if view.row_column else "NULL"
        sql = (
            f"SELECT {row} AS r, sum({_identifier(column)}) AS v, count(*) AS n "  # noqa: S608
            f"FROM {_identifier(view.name)} WHERE {_identifier(column)} < 0 "
            f"GROUP BY 1 ORDER BY 2 LIMIT {MAX_FINDINGS_PER_RULE}"
        )
        for row_value, total, count in _rows(connection, sql):
            findings.append(
                Finding(
                    rule_id="NEGATIVE_AMOUNT",
                    severity=Severity.WARNING,
                    title_ar="مبلغ سالب في عمود موجب",
                    detail_ar=(
                        f"العمود «{column}» فيه {int(count)} صف بمجموع {_amount_text(total)}. "
                        "المبلغ السالب هنا إما خطأ إشارة أو استرداد مسجَّل في المكان الغلط."
                    ),
                    reference=Reference(
                        row=_row_number(row_value),
                        column=column,
                        amount=f"{_money(total):.2f}",
                    ),
                )
            )
    return findings


#: How a duplicate-key column reads in the finding, so the auditor knows what matched.
KEY_ROLE_LABELS: tuple[tuple[str, str], ...] = (
    ("رقم المستند", "document_column"),
    ("الحساب", "account_column"),
    ("المبلغ", "amount_column"),
    ("المبلغ", "debit_column"),
    ("التاريخ", "document_date_column"),
)


def _key_description(view: View) -> str:
    """The roles that make up the duplicate key, in the order the label uses them."""
    roles = []
    for label, attribute in KEY_ROLE_LABELS:
        if getattr(view, attribute, None) and label not in roles:
            roles.append(label)
    return " + ".join(roles)


def _rule_duplicate_entries(connection: Any, view: View, _context: Context) -> list[Finding]:
    """The same posting recorded more than once."""
    key_columns = [
        column
        for column in (
            view.document_column,
            view.account_column,
            view.amount_column or view.debit_column,
            view.document_date_column,
        )
        if column
    ]
    if len(key_columns) < MIN_DUPLICATE_KEY_COLUMNS:
        return []
    key_description = _key_description(view)
    named = ", ".join(_fetchable(connection, view, column) for column in key_columns)
    sql = (
        f"SELECT {named}, count(*) AS n FROM {_identifier(view.name)} "  # noqa: S608
        f"GROUP BY {', '.join(str(position) for position in range(1, len(key_columns) + 1))} "
        f"HAVING count(*) > 1 ORDER BY n DESC LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    findings = []
    for record in _rows(connection, sql):
        *key, count = record
        label = " / ".join(_text(value) for value in key)
        findings.append(
            Finding(
                rule_id="DUPLICATE_POSTING",
                severity=Severity.WARNING,
                title_ar="حركة مكرَّرة",
                detail_ar=(
                    f"الحركة ({label}) مسجَّلة {int(count)} مرات. "
                    f"المفتاح اللي اتطابق: {key_description}. "
                    "التكرار بيضخّم الرصيد مرتين وبيحتاج مراجعة أو إلغاء."
                ),
                reference=Reference(column=key_columns[0], key=str(key[0])),
            )
        )
    return findings


def _rule_sequence_gaps(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A gap in a running number: a document that should exist and does not.

    The series is measured from the number it is supposed to start at, not from
    the lowest number that happens to be present, so a run that begins at 5 is
    reported as missing 1 to 4 instead of looking complete.
    """
    if not view.sequence_column:
        return []
    if view.sequence_start < 0:
        raise OmniValueError(f"sequence_start must not be negative, got {view.sequence_start}")
    start = view.sequence_start
    sequence = _identifier(view.sequence_column)
    sql = (
        f"WITH numbered AS (SELECT try_cast({sequence} AS BIGINT) AS n "  # noqa: S608
        f"FROM {_identifier(view.name)} WHERE try_cast({sequence} AS BIGINT) IS NOT NULL) "
        f"SELECT min(n), max(n), count(DISTINCT n) FILTER (WHERE n >= {start}), "
        f"count(DISTINCT n) FILTER (WHERE n < {start}) FROM numbered"
    )
    rows = _rows(connection, sql)
    if not rows or rows[0][0] is None:
        return []
    lowest, highest, present, below_start = (int(value) for value in rows[0])
    if highest < start:
        return []
    # Only numbers at or after the declared start are the series being checked. A
    # count over the whole column let documents numbered below the start pay for
    # missing ones above it, and a run of 1 to 50 under a series that starts at 100
    # hid 49 missing numbers completely.
    missing = (highest - start + 1) - present
    if missing <= 0:
        return []
    spelled = ""
    absent: list[int] = []
    if highest - start + 1 <= MAX_SEQUENCE_SPAN:
        gap_sql = (
            f"WITH numbered AS (SELECT DISTINCT try_cast({sequence} AS BIGINT) AS n "  # noqa: S608
            f"FROM {_identifier(view.name)} WHERE try_cast({sequence} AS BIGINT) IS NOT NULL), "
            f"series AS (SELECT range AS n FROM range({start}, {highest} + 1)) "
            f"SELECT n FROM series WHERE n NOT IN (SELECT n FROM numbered) ORDER BY n "
            f"LIMIT {MAX_FINDINGS_PER_RULE}"
        )
        absent = [int(row[0]) for row in _rows(connection, gap_sql)]
        tail = "…" if missing > GAP_SAMPLE else ""
        spelled = f": {', '.join(str(number) for number in absent[:GAP_SAMPLE])}{tail}"
    older = (
        f" وفيه {below_start} رقم أقدم من {start} خارج المدى اللي بيتقاس." if below_start else ""
    )
    return [
        Finding(
            rule_id="SEQUENCE_GAP",
            severity=Severity.WARNING,
            title_ar="فجوة في الترقيم",
            detail_ar=(
                f"العمود «{view.sequence_column}» ترقيمه المفروض يبدأ من {start}، "
                f"وأقل رقم موجود {lowest} وأعلى رقم {highest}، "
                f"وفيه {missing} رقم ناقص{spelled}.{older}"
            ),
            reference=Reference(column=view.sequence_column, key=str(absent[0]) if absent else ""),
        )
    ]


def _rule_total_mismatch(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A stated total that is not the sum of its details."""
    if not (view.group_column and view.total_column and view.detail_column):
        return []
    group, total, detail = (
        _identifier(view.group_column),
        _identifier(view.total_column),
        _identifier(view.detail_column),
    )
    # A group whose stated total is written with more than one value is a finding of
    # its own, reported by _rule_total_conflict. Comparing one of those values here
    # would be a silent choice between them, so those groups are left to that rule.
    sql = (
        f"SELECT {group} AS g, max({total}) AS t, sum({detail}) AS s "  # noqa: S608
        f"FROM {_identifier(view.name)} GROUP BY 1 "
        f"HAVING count(DISTINCT {total}) = 1 "
        f"AND abs(max({total}) - sum({detail})) >= 0.01 "
        f"ORDER BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="TOTAL_MISMATCH",
            severity=Severity.ERROR,
            title_ar="المجموع لا يساوي التفصيل",
            detail_ar=(
                f"«{group_name}»: المجموع المعلن {_amount_text(stated)} "
                f"ومجموع التفصيل {_amount_text(summed)}، "
                f"والفرق {_amount_text(_money(stated) - _money(summed))}."
            ),
            reference=Reference(
                column=view.total_column,
                amount=f"{_money(stated) - _money(summed):.2f}",
                key=str(group_name),
            ),
        )
        for group_name, stated, summed in _rows(connection, sql)
    ]


def _rule_total_conflict(connection: Any, view: View, _context: Context) -> list[Finding]:
    """One group whose stated total is written with more than one value."""
    if not (view.group_column and view.total_column and view.detail_column):
        return []
    group, total = _identifier(view.group_column), _identifier(view.total_column)
    sql = (
        f"SELECT {group} AS g, count(DISTINCT {total}) AS kinds, "  # noqa: S608
        f"min({total}) AS low, max({total}) AS high, count(*) AS rows "
        f"FROM {_identifier(view.name)} GROUP BY 1 "
        f"HAVING count(DISTINCT {total}) > 1 ORDER BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    findings = []
    for name, kinds, low, high, rows in _rows(connection, sql):
        findings.append(
            Finding(
                rule_id="TOTAL_CONFLICT",
                severity=Severity.ERROR,
                title_ar="المجموع المعلن بأكتر من قيمة",
                detail_ar=(
                    f"«{_text(name)}»: العمود «{view.total_column}» فيه {int(kinds)} قيمة "
                    f"مختلفة للمجموع المعلن على {int(rows)} صف، من {_amount_text(low)} "
                    f"إلى {_amount_text(high)}. المجموع الواحد لازم يتكتب بقيمة واحدة، "
                    "والاختلاف نفسه هو اللي بيتحاسب، مش أي واحدة منهم."
                ),
                reference=Reference(
                    column=view.total_column,
                    amount=f"{_money(high) - _money(low):.2f}",
                    key=str(name),
                ),
            )
        )
    return findings


def _rule_missing_document(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A movement with no document behind it."""
    amount = view.amount_column or view.debit_column
    if not (view.document_column and amount):
        return []
    row = _identifier(view.row_column) if view.row_column else "NULL"
    sql = (
        f"SELECT {row} AS r, sum({_identifier(amount)}) AS v, count(*) AS n "  # noqa: S608
        f"FROM {_identifier(view.name)} "
        f"WHERE coalesce({_identifier(amount)}, 0) <> 0 "
        f"AND ({_identifier(view.document_column)} IS NULL "
        f"OR trim(CAST({_identifier(view.document_column)} AS VARCHAR)) = '') "
        f"GROUP BY 1 ORDER BY 2 DESC LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="MISSING_DOCUMENT",
            severity=Severity.ERROR,
            title_ar="حركة بلا مستند",
            detail_ar=(
                f"{int(count)} حركة بمجموع {_amount_text(total)} "
                f"من غير رقم مستند في العمود «{view.document_column}». "
                "الحركة دي مش مسنودة بمستند، ومراجع الحسابات ميقبلهاش."
            ),
            reference=Reference(
                row=_row_number(row_value),
                column=view.document_column,
                amount=f"{_money(total):.2f}",
            ),
        )
        for row_value, total, count in _rows(connection, sql)
    ]


def _rule_single_sided(connection: Any, view: View, _context: Context) -> list[Finding]:
    """An entry with a debit and no credit, or the other way round."""
    if not (view.entry_column and view.debit_column and view.credit_column):
        return []
    entry = _identifier(view.entry_column)
    debit, credit = _identifier(view.debit_column), _identifier(view.credit_column)
    sql = (
        f"SELECT {entry} AS k, sum(coalesce({debit}, 0)) AS d, sum(coalesce({credit}, 0)) AS c "  # noqa: S608
        f"FROM {_identifier(view.name)} GROUP BY 1 "
        f"HAVING (sum(coalesce({debit}, 0)) = 0 AND sum(coalesce({credit}, 0)) <> 0) "
        f"OR (sum(coalesce({credit}, 0)) = 0 AND sum(coalesce({debit}, 0)) <> 0) "
        f"ORDER BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    findings = []
    for key, debits, credits in _rows(connection, sql):
        side = "مدين فقط" if _money(credits) == 0 else "دائن فقط"
        findings.append(
            Finding(
                rule_id="SINGLE_SIDED_ENTRY",
                severity=Severity.ERROR,
                title_ar="قيد بطرف واحد",
                detail_ar=(
                    f"القيد {_text(key)} مسجَّل {side} بمبلغ "
                    f"{_amount_text(_money(debits) or _money(credits))}. "
                    "القيد لازم يكون له طرفان."
                ),
                reference=Reference(column=view.debit_column, key=str(key)),
            )
        )
    return findings


def _rule_late_posting(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A document posted long after it was issued."""
    if not (view.document_date_column and view.posting_date_column):
        return []
    row = _identifier(view.row_column) if view.row_column else "NULL"
    document = _identifier(view.document_date_column)
    posting = _identifier(view.posting_date_column)
    sql = (
        f"SELECT {row} AS r, {_fetchable(connection, view, view.document_date_column or '')} AS d, "  # noqa: S608
        f"{_fetchable(connection, view, view.posting_date_column or '')} AS p "
        f"FROM {_identifier(view.name)} "
        f"WHERE {document} IS NOT NULL AND {posting} IS NOT NULL "
        f"AND CAST({posting} AS DATE) - CAST({document} AS DATE) > {LATE_POSTING_DAYS} "
        f"ORDER BY 3 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="LATE_POSTING",
            severity=Severity.WARNING,
            title_ar="تسجيل متأخر عن تاريخ المستند",
            detail_ar=(
                f"المستند بتاريخ {document_value} واتسجّل في {posting_value}، "
                f"أكتر من {LATE_POSTING_DAYS} يوم بعده. "
                "التسجيل المتأخر بيمسح أثر الفترة اللي فاتت."
            ),
            reference=Reference(row=_row_number(row_value), column=view.posting_date_column),
        )
        for row_value, document_value, posting_value in _rows(connection, sql)
    ]


def _rule_future_date(connection: Any, view: View, context: Context) -> list[Finding]:
    """A date in the table that has not happened yet."""
    findings: list[Finding] = []
    for column in (view.posting_date_column, view.document_date_column):
        if not column:
            continue
        row = _identifier(view.row_column) if view.row_column else "NULL"
        sql = (
            f"SELECT {row} AS r, {_identifier(column)} AS v "  # noqa: S608
            f"FROM {_identifier(view.name)} "
            f"WHERE CAST({_identifier(column)} AS DATE) > $today "
            f"ORDER BY 2 LIMIT {MAX_FINDINGS_PER_RULE}"
        )
        for row_value, value in _rows(connection, sql, {"today": context.today}):
            findings.append(
                Finding(
                    rule_id="FUTURE_DATE",
                    severity=Severity.WARNING,
                    title_ar="تاريخ في المستقبل",
                    detail_ar=(
                        f"العمود «{column}» فيه تاريخ {value} بعد تاريخ النهارده "
                        f"{context.today}. تاريخ مستقبلي معناه إما غلطة إدخال أو ترحيل مسبق."
                    ),
                    reference=Reference(row=_row_number(row_value), column=column),
                )
            )
    return findings


def _rule_weekend_posting(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A posting dated on the weekend, when nobody is supposed to be posting."""
    if not view.posting_date_column:
        return []
    posting = _identifier(view.posting_date_column)
    weekend = ", ".join(str(day + 1) for day in EGYPT_WEEKEND)
    # An official holiday that falls on a weekend is reported once, as a holiday:
    # the accountant reading the finding needs to know which of the two it was.
    holidays = _holiday_dates()
    not_holiday = ""
    if holidays:
        listed = ", ".join(f"DATE '{day.isoformat()}'" for day in holidays)
        not_holiday = f"AND CAST({posting} AS DATE) NOT IN ({listed}) "
    sql = (
        f"SELECT dayofweek(CAST({posting} AS DATE)) AS w, count(*) AS n, "  # noqa: S608
        f"sum(coalesce({_identifier(view.amount_column or view.debit_column or posting)}, 0)) AS v "
        f"FROM {_identifier(view.name)} WHERE {posting} IS NOT NULL "
        f"AND dayofweek(CAST({posting} AS DATE)) IN ({weekend}) {not_holiday}"
        f"GROUP BY 1 ORDER BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    findings = []
    for duckdb_weekday, count, total in _rows(connection, sql):
        # DuckDB counts Sunday as 0; Python counts Monday as 0.
        python_weekday = (int(duckdb_weekday) - 1) % DAYS_IN_WEEK
        name = "الجمعة" if python_weekday == FRIDAY else "السبت"
        findings.append(
            Finding(
                rule_id="WEEKEND_POSTING",
                severity=Severity.NOTE,
                title_ar="تسجيل في يوم أجازة",
                detail_ar=(
                    f"{int(count)} حركة مسجَّلة يوم {name} بمجموع {_amount_text(total)}. "
                    "مش غلط في نفسه، لكنه بيستاهل سؤال عن مين كان شغال."
                ),
                reference=Reference(column=view.posting_date_column, amount=f"{_money(total):.2f}"),
            )
        )
    return findings


def _rule_round_amounts(connection: Any, view: View, _context: Context) -> list[Finding]:
    """Amounts that are exact thousands, where a real invoice rarely is."""
    column = view.amount_column or view.debit_column
    if not column:
        return []
    amount = _identifier(column)
    if view.round_base < MIN_ROUND_BASE:
        raise OmniValueError(f"round_base must be at least {MIN_ROUND_BASE}, got {view.round_base}")
    step = Decimal(view.round_base)
    sql = (
        f"SELECT count(*) AS n, sum({amount}) AS v FROM {_identifier(view.name)} "  # noqa: S608
        f"WHERE {amount} IS NOT NULL AND {amount} <> 0 "
        f"AND {amount} % {step} = 0 AND abs({amount}) >= {step}"
    )
    rows = _rows(connection, sql)
    if not rows or not rows[0][0]:
        return []
    count, total = rows[0]
    return [
        Finding(
            rule_id="ROUND_AMOUNT",
            severity=Severity.WARNING,
            title_ar="مبالغ مدوّرة بالكامل",
            detail_ar=(
                f"{int(count)} حركة بمبالغ من مضاعفات {view.round_base} بالظبط "
                f"(الأساس اللي اتقاس بيه: {view.round_base})، "
                f"بمجموع {_amount_text(total)}. المبالغ المدوّرة بتخفي تفاصيل مش موجودة."
            ),
            reference=Reference(column=column, amount=f"{_money(total):.2f}"),
        )
    ]


def _rule_threshold_clustering(connection: Any, view: View, _context: Context) -> list[Finding]:
    """Amounts bunched just under an approval limit.

    The rule runs only when the view declares an approval limit, and the band under
    it is a fixed share (``APPROVAL_BAND``). That band is not calibrated against
    real ledgers, because none were available: a real book needs its own band, so
    the finding says which band it used and that the choice is uncalibrated rather
    than presenting it as a measured threshold.
    """
    column = view.amount_column or view.debit_column
    if not (column and view.approval_limit):
        return []
    amount = _identifier(column)
    limit = view.approval_limit
    floor = limit * (Decimal(1) - APPROVAL_BAND)
    sql = (
        f"SELECT count(*) AS n, sum({amount}) AS v FROM {_identifier(view.name)} "  # noqa: S608
        f"WHERE {amount} IS NOT NULL AND {amount} < $limit AND {amount} >= $floor"
    )
    rows = _rows(connection, sql, {"limit": limit, "floor": floor})
    if not rows or not rows[0][0]:
        return []
    count, total = rows[0]
    return [
        Finding(
            rule_id="THRESHOLD_CLUSTERING",
            severity=Severity.WARNING,
            title_ar="مبالغ متكدّسة تحت حد الاعتماد",
            detail_ar=(
                f"{int(count)} حركة بين {_amount_text(floor)} و{_amount_text(limit)}، "
                f"بمجموع {_amount_text(total)}. التكدّس تحت الحد مباشرةً "
                "غالبًا تقسيم مقصود لحركة واحدة كبيرة. "
                f"عرض النطاق {APPROVAL_BAND:.0%} من الحد، ومعايرته على دفاتر حقيقية لسه "
                "متعملتش — اعتبره سؤال للمراجع مش حد محسوب."
            ),
            reference=Reference(column=column, amount=f"{_money(total):.2f}"),
        )
    ]


def _rule_empty_account(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A movement with no account on it."""
    if not view.account_column:
        return []
    account = _identifier(view.account_column)
    row = _identifier(view.row_column) if view.row_column else "NULL"
    sql = (
        f"SELECT {row} AS r, count(*) AS n FROM {_identifier(view.name)} "  # noqa: S608
        f"WHERE {account} IS NULL OR trim(CAST({account} AS VARCHAR)) = '' "
        f"GROUP BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="EMPTY_ACCOUNT",
            severity=Severity.WARNING,
            title_ar="حركة بدون حساب",
            detail_ar=(
                f"{int(count)} صف من غير حساب في العمود «{view.account_column}». "
                "الحركة من غير حساب مابتتجمّعش في أي ميزان، فبتضيع من المراجعة."
            ),
            reference=Reference(row=_row_number(row_value), column=view.account_column),
        )
        for row_value, count in _rows(connection, sql)
    ]


def _rule_duplicate_document(connection: Any, view: View, _context: Context) -> list[Finding]:
    """One document number carrying two different amounts."""
    amount_column = view.amount_column or view.debit_column
    if not (view.document_column and amount_column):
        # عرض مالوش رقم مستند أو مالوش عمود مبلغ/مدين: القاعدة مش منطبقة عليه،
        # ومفيش نتيجة تتكتب. ده مش خطأ — اللي بيسأل عن الأعمدة الناقصة هو
        # قارئ الملف (`OMNI-ASS-013`)، مش القاعدة دي.
        return []
    document = _identifier(view.document_column)
    amount = _identifier(amount_column)
    sql = (
        f"SELECT {document} AS k, count(DISTINCT {amount}) AS kinds, "  # noqa: S608
        f"count(*) AS n, sum({amount}) AS v "
        f"FROM {_identifier(view.name)} WHERE {document} IS NOT NULL "
        f"AND trim(CAST({document} AS VARCHAR)) <> '' "
        f"GROUP BY 1 HAVING count(DISTINCT {amount}) > 1 "
        f"ORDER BY 2 DESC LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="DUPLICATE_DOCUMENT",
            severity=Severity.ERROR,
            title_ar="رقم مستند واحد بأكتر من مبلغ",
            detail_ar=(
                f"المستند {_text(key)} ظاهر {int(count)} مرات بـ{int(kinds)} مبلغ مختلف، "
                f"بمجموع {_amount_text(total)}. رقم المستند لازم يوصف حركة واحدة بمبلغ واحد."
            ),
            reference=Reference(
                column=view.document_column, amount=f"{_money(total):.2f}", key=str(key)
            ),
        )
        for key, kinds, count, total in _rows(connection, sql)
    ]


def _rule_zero_amount(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A movement that moves nothing."""
    column = view.amount_column or view.debit_column
    if not column:
        return []
    amount = _identifier(column)
    row = _identifier(view.row_column) if view.row_column else "NULL"
    sql = (
        f"SELECT {row} AS r, count(*) AS n FROM {_identifier(view.name)} "  # noqa: S608
        f"WHERE {amount} IS NOT NULL AND {amount} = 0 "
        f"GROUP BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="ZERO_AMOUNT",
            severity=Severity.NOTE,
            title_ar="حركة بمبلغ صفر",
            detail_ar=(
                f"{int(count)} حركة بمبلغ صفر في العمود «{column}». "
                "الحركة الصفرية مابتحرّكش رصيد، لكنها بتشغل رقم مستند وبتلخبط الترقيم."
            ),
            reference=Reference(row=_row_number(row_value), column=column),
        )
        for row_value, count in _rows(connection, sql)
    ]


def _rule_benford(connection: Any, view: View, _context: Context) -> list[Finding]:
    """First digits that do not look like real money."""
    column = view.amount_column or view.debit_column
    if not column:
        return []
    sql = (
        f"SELECT abs({_identifier(column)}) AS v FROM {_identifier(view.name)} "  # noqa: S608
        f"WHERE {_identifier(column)} IS NOT NULL AND abs({_identifier(column)}) >= 1 "
        f"LIMIT {BENFORD_SAMPLE}"
    )
    values = [row[0] for row in _rows(connection, sql)]
    report = benford_test(values)
    if not report.usable or report.conformity not in BENFORD_SUSPECT:
        return []
    # Two signals, not one. The deviation bands are fixed widths calibrated on large
    # samples, so on a few hundred amounts a conforming column can land in a band
    # while the chi-square does not reject at 5%; the screen stays quiet then, and
    # the report keeps the note that says why.
    if report.p_value >= BENFORD_REJECTS_BELOW:
        return []
    return [
        Finding(
            rule_id="BENFORD_DEVIATION",
            severity=Severity.NOTE,
            title_ar="توزيع الأرقام الأولى بعيد عن المتوقع",
            detail_ar=(
                f"على {report.observations} مبلغ، متوسط الانحراف {report.mad:.4f} "
                f"والاحتمال {report.p_value:.4f}، وده خارج المدى المقبول. "
                "ده مؤشر للبحث مش دليل، ومحتاج عيّنة يدوية قبل أي استنتاج."
            ),
            reference=Reference(column=column),
        )
    ]


#: Every rule, in the order a reviewer wants them: errors before warnings.
def _rule_sequence_duplicate(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A number used by more than one document."""
    if not view.sequence_column:
        return []
    sequence = _identifier(view.sequence_column)
    sql = (
        f"SELECT try_cast({sequence} AS BIGINT) AS n, count(*) AS times "  # noqa: S608
        f"FROM {_identifier(view.name)} WHERE try_cast({sequence} AS BIGINT) IS NOT NULL "
        f"GROUP BY 1 HAVING count(*) > 1 ORDER BY 2 DESC, 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="SEQUENCE_DUPLICATE",
            severity=Severity.WARNING,
            title_ar="رقم مستند مكرر",
            detail_ar=(
                f"الرقم {int(number)} في العمود «{view.sequence_column}» مستخدم "
                f"{int(times)} مرات. رقم واحد لأكتر من مستند معناه إن واحد منهم "
                "مش اللي مكتوب عليه، أو إن التسلسل بيبدأ من جديد."
            ),
            reference=Reference(column=view.sequence_column, key=str(int(number))),
        )
        for number, times in _rows(connection, sql)
    ]


def _rule_out_of_order(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A number that arrives after a higher one, in the order the rows were entered."""
    if not (view.sequence_column and view.row_column):
        return []
    sequence = _identifier(view.sequence_column)
    row = _identifier(view.row_column)
    sql = (
        f"WITH numbered AS (SELECT {row} AS r, try_cast({sequence} AS BIGINT) AS n "  # noqa: S608
        f"FROM {_identifier(view.name)} WHERE try_cast({sequence} AS BIGINT) IS NOT NULL), "
        f"stepped AS (SELECT r, n, lag(n) OVER (ORDER BY r) AS previous FROM numbered) "
        f"SELECT r, n, previous FROM stepped WHERE previous IS NOT NULL AND n < previous "
        f"ORDER BY r LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    breaks = [
        (row_value, number, previous) for row_value, number, previous in _rows(connection, sql)
    ]
    if not breaks:
        return []
    first_row, first_number, first_previous = breaks[0]
    return [
        Finding(
            rule_id="OUT_OF_ORDER",
            severity=Severity.NOTE,
            title_ar="رقم خارج الترتيب",
            detail_ar=(
                f"{len(breaks)} مرة رقم المستند بيقل عن اللي قبله في ترتيب الإدخال. "
                f"أولها عند الصف {_row_number(first_row)}: الرقم {int(first_number)} "
                f"جاي بعد {int(first_previous)}. مش غلط بالضرورة، لكنه بيسأل عن ترتيب الإدخال."
            ),
            reference=Reference(
                row=_row_number(first_row), column=view.sequence_column, key=str(int(first_number))
            ),
        )
    ]


def _checked_zone(name: str | None) -> str | None:
    """A declared workday zone, refused if it is not a real zone or holds a quote."""
    if name is None:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise OmniValueError(f"workday_tz is not a known timezone: {name!r}") from error
    if "'" in name or "\\" in name:
        raise OmniValueError(f"workday_tz holds a quote: {name!r}")
    return name


def _session_zone(connection: Any) -> str | None:
    """The connection's current timezone, so a rule can put it back."""
    try:
        rows = connection.execute("SELECT current_setting('TimeZone')").fetchall()
    except Exception:
        return None
    return str(rows[0][0]) if rows else None


def _rows_in_zone(connection: Any, sql: str, zone: str | None) -> list[tuple[Any, ...]]:
    """Run a query with the session clock set to the declared zone, then restore it.

    ``CAST(timestamp AS TIME)`` cannot convert a column that carries an offset, so
    the rule failed outright on a table whose posting column is a timestamp with
    time zone, which is what a database hands over. ``hour()`` reads both types, and
    it reads them in the session's zone, so the zone is set for this query alone.
    """
    if zone is None:
        return _rows(connection, sql)
    previous = _session_zone(connection)
    try:
        connection.execute(f"SET TimeZone = '{zone}'")
        return _rows(connection, sql)
    finally:
        if previous is not None:
            connection.execute(f"SET TimeZone = '{previous}'")


def _column_type(connection: Any, table: str, column: str) -> str | None:
    """The declared type of one column, or ``None`` when the table cannot be described."""
    try:
        rows = connection.execute(f"DESCRIBE {_identifier(table)}").fetchall()
    except Exception:
        return None
    for row in rows:
        if str(row[0]).lower() == column.lower():
            return str(row[1]).upper()
    return None


def _fetchable(connection: Any, view: View, column: str) -> str:
    """A column expression whose value Python can read back.

    DuckDB cannot hand a timestamp with time zone to Python without ``pytz``, which
    the app does not ship, so such a column is read as text. The value is kept; the
    dependency is not added.
    """
    expression = _identifier(column)
    declared = _column_type(connection, view.name, column)
    if declared is not None and "TIME ZONE" in declared:
        return f"CAST({expression} AS VARCHAR)"
    return expression


def _posting_value(connection: Any, view: View) -> str:
    """The posting column as an expression the time functions accept.

    A posting column is a timestamp with time zone in a database, a time in a
    spreadsheet export, and text in a CSV. ``hour()`` reads the first two and not
    text, and ``CAST(... AS TIME)`` reads text and a time but cannot convert a
    timestamp that carries an offset, so the expression is chosen from the type.
    """
    posting = _identifier(view.posting_time_column or "")
    declared = _column_type(connection, view.name, view.posting_time_column or "")
    if declared is not None and "TIMESTAMP" in declared:
        return posting
    return f"CAST({posting} AS TIME)"


def _posting_text(connection: Any, view: View) -> str:
    """The posting clock as text, so the finding can show what it read."""
    posting = _identifier(view.posting_time_column or "")
    declared = _column_type(connection, view.name, view.posting_time_column or "")
    if declared is not None and "TIMESTAMP" in declared:
        return f"strftime({posting}, '%H:%M:%S')"
    return f"CAST(CAST({posting} AS TIME) AS VARCHAR)"


def _rule_off_hours_posting(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A movement posted outside the declared business hours."""
    if not view.posting_time_column:
        return []
    posting = _identifier(view.posting_time_column)
    if not 0 <= view.workday_start < view.workday_end <= HOURS_IN_DAY:
        raise OmniValueError(
            f"workday hours must satisfy 0 <= start < end <= 24, got "
            f"{view.workday_start} to {view.workday_end}"
        )
    clock = f"hour({_posting_value(connection, view)})"
    row = _identifier(view.row_column) if view.row_column else "NULL"
    # The posting column itself is never selected: a timestamp with time zone cannot
    # be handed back to Python without pytz, so asking for it made the whole rule
    # fail on the column type a database actually produces.
    sql = (
        f"SELECT {row} AS r, {clock} AS h, {_posting_text(connection, view)} AS t "  # noqa: S608
        f"FROM {_identifier(view.name)} "
        f"WHERE {posting} IS NOT NULL AND ("
        f"{clock} < {view.workday_start} OR {clock} >= {view.workday_end}) "
        f"ORDER BY {row} LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    late = _rows_in_zone(connection, sql, _checked_zone(view.workday_tz))
    if not late:
        return []
    first_row, _first_hour, first_time = late[0]
    return [
        Finding(
            rule_id="OFF_HOURS_POSTING",
            severity=Severity.NOTE,
            title_ar="ترحيل خارج ساعات العمل",
            detail_ar=(
                f"{len(late)} حركة مرحَّلة برّه {view.workday_start} إلى {view.workday_end}. "
                f"أولها عند الصف {_row_number(first_row)} الساعة {first_time}. "
                "ساعات العمل معامل معلن في العرض، مش ثابت مخفي."
            ),
            reference=Reference(row=_row_number(first_row), column=view.posting_time_column),
        )
    ]


def _rule_rare_account(connection: Any, view: View, _context: Context) -> list[Finding]:
    """An account that almost nothing touches."""
    if not view.account_column:
        return []
    if view.rare_account_uses < 1:
        raise OmniValueError(f"rare_account_uses must be at least 1, got {view.rare_account_uses}")
    account = _identifier(view.account_column)
    # A table with fewer movements than the threshold proves nothing: every account
    # in it is below the line by construction.
    counted = _rows(connection, f"SELECT count(*) FROM {_identifier(view.name)}")  # noqa: S608
    if not counted or int(counted[0][0]) < view.rare_account_uses:
        return []
    sql = (
        f"SELECT {account} AS a, count(*) AS n FROM {_identifier(view.name)} "  # noqa: S608
        f"WHERE {account} IS NOT NULL GROUP BY 1 "
        f"HAVING count(*) < {view.rare_account_uses} ORDER BY 2, 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    return [
        Finding(
            rule_id="RARE_ACCOUNT",
            severity=Severity.NOTE,
            title_ar="حساب نادر الاستخدام",
            detail_ar=(
                f"الحساب «{_text(name)}» مستخدم {int(times)} مرة بس "
                f"(الحد المعلن {view.rare_account_uses}). "
                "الحسابات اللي بتظهر مرة أو مرتين بتستحق سؤال قبل ما تتقفل."
            ),
            reference=Reference(column=view.account_column, key=str(name)),
        )
        for name, times in _rows(connection, sql)
    ]


def _holiday_dates() -> list[date]:
    """Every official holiday day this package has a stored source for."""
    return sorted(holiday.day for year in HOLIDAY_YEARS for holiday in official_holidays(year))


def _rule_holiday_posting(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A movement posted on an official holiday, named as the state named it."""
    if not view.posting_date_column:
        return []
    holidays = _holiday_dates()
    if not holidays:
        return []
    posting = _identifier(view.posting_date_column)
    listed = ", ".join(f"DATE '{day.isoformat()}'" for day in holidays)
    sql = (
        f"SELECT CAST({posting} AS DATE) AS d, count(*) AS n, "  # noqa: S608
        f"sum(coalesce({_identifier(view.amount_column or view.debit_column or posting)}, 0)) AS v "
        f"FROM {_identifier(view.name)} "
        f"WHERE {posting} IS NOT NULL AND CAST({posting} AS DATE) IN ({listed}) "
        f"GROUP BY 1 ORDER BY 1 LIMIT {MAX_FINDINGS_PER_RULE}"
    )
    findings = []
    for day, count, total in _rows(connection, sql):
        named = by_day(day.year).get(day)
        name = named.name_ar if named else ""
        decision = decision_for(day)
        citation = (
            f"{decision.citation_ar} — {decision.url}"
            if decision
            else f"{named.source_url if named else ''}"
        )
        findings.append(
            Finding(
                rule_id="HOLIDAY_POSTING",
                severity=Severity.NOTE,
                title_ar="تسجيل في عطلة رسمية",
                detail_ar=(
                    f"{int(count)} حركة مسجَّلة يوم {day.isoformat()} ({name}) "
                    f"بمجموع {_amount_text(total)}. عطلة رسمية معلنة، مش عطلة أسبوعية. "
                    f"درجة المصدر: {grade_for(day)}. {citation}"
                ),
                reference=Reference(
                    column=view.posting_date_column,
                    amount=f"{_money(total):.2f}",
                    key=day.isoformat(),
                ),
            )
        )
    return findings


def _rule_holiday_coverage(connection: Any, view: View, _context: Context) -> list[Finding]:
    """A year in the data with no stored holiday list: the check did not run on it."""
    if not view.posting_date_column:
        return []
    posting = _identifier(view.posting_date_column)
    sql = (
        f"SELECT DISTINCT year(CAST({posting} AS DATE)) AS y "  # noqa: S608
        f"FROM {_identifier(view.name)} WHERE {posting} IS NOT NULL ORDER BY 1"
    )
    findings = []
    for (year_value,) in _rows(connection, sql):
        if int(year_value) in HOLIDAY_YEARS:
            continue
        findings.append(
            Finding(
                rule_id="HOLIDAY_COVERAGE",
                severity=Severity.NOTE,
                title_ar="سنة بلا قائمة أعياد مخزّنة",
                detail_ar=(
                    f"سنة {int(year_value)} موجودة في البيانات، ومفيش عندنا قائمة أعياد رسمية "
                    "منشورة ومخزّنة ليها، ففحص العطلات الرسمية ماشتغلش عليها. "
                    f"الحالة: {coverage(int(year_value))} — مش «مفيش عطلات»."
                ),
                reference=Reference(column=view.posting_date_column, key=str(int(year_value))),
            )
        )
    return findings


RULES: Final[tuple[tuple[str, Callable[[Any, View, Context], list[Finding]]], ...]] = (
    ("UNBALANCED_ENTRY", _rule_unbalanced),
    ("SINGLE_SIDED_ENTRY", _rule_single_sided),
    ("TOTAL_MISMATCH", _rule_total_mismatch),
    ("TOTAL_CONFLICT", _rule_total_conflict),
    ("MISSING_DOCUMENT", _rule_missing_document),
    ("REVERSED_DATE", _rule_reversed_dates),
    ("LATE_POSTING", _rule_late_posting),
    ("FUTURE_DATE", _rule_future_date),
    ("NEGATIVE_AMOUNT", _rule_negative_amounts),
    ("DUPLICATE_POSTING", _rule_duplicate_entries),
    ("ROUND_AMOUNT", _rule_round_amounts),
    ("THRESHOLD_CLUSTERING", _rule_threshold_clustering),
    ("EMPTY_ACCOUNT", _rule_empty_account),
    ("DUPLICATE_DOCUMENT", _rule_duplicate_document),
    ("SEQUENCE_GAP", _rule_sequence_gaps),
    ("WEEKEND_POSTING", _rule_weekend_posting),
    ("HOLIDAY_POSTING", _rule_holiday_posting),
    ("HOLIDAY_COVERAGE", _rule_holiday_coverage),
    ("ZERO_AMOUNT", _rule_zero_amount),
    ("SEQUENCE_DUPLICATE", _rule_sequence_duplicate),
    ("OUT_OF_ORDER", _rule_out_of_order),
    ("OFF_HOURS_POSTING", _rule_off_hours_posting),
    ("RARE_ACCOUNT", _rule_rare_account),
    ("BENFORD_DEVIATION", _rule_benford),
)


def run_assurance(
    connection: Any,
    view: View,
    *,
    rules: Iterable[str] | None = None,
    today: date | None = None,
) -> list[Finding]:
    """Run the checks on the open table and return what a reviewer must see.

    ``connection`` is a DuckDB connection with the table already registered under
    ``view.name``. ``view`` says which columns mean what; a rule whose columns are
    not named is skipped rather than guessed at. Pass ``rules`` to run a subset,
    for a screen that wants one family at a time, and ``today`` to pin the date a
    future-date check compares against.

    The result is ordered errors first, then warnings, then notes, and within a
    severity by the order the rules are declared.
    """
    _identifier(view.name)
    context = Context(today=today or datetime.now(UTC).date())
    wanted = {name.upper() for name in rules} if rules is not None else None
    findings: list[Finding] = []
    for rule_id, rule in RULES:
        if wanted is not None and rule_id not in wanted:
            continue
        findings.extend(rule(connection, view, context))
    findings.sort(key=lambda finding: (SEVERITY_ORDER[finding.severity], finding.rule_id))
    return findings


def summarise(findings: Sequence[Finding]) -> dict[str, int]:
    """How many findings of each severity, for a badge on the screen."""
    counts = {str(severity): 0 for severity in Severity}
    for finding in findings:
        counts[str(finding.severity)] += 1
    return counts
