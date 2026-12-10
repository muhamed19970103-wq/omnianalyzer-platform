"""Turning an Arabic or English command into operation-log steps, for review only.

The assistant is a planner, not an executor. It reads one sentence, decides which
operation the person is asking for, and hands back the exact steps a pipeline
would contain, in the same shape :class:`omni.oplog.engine.Step` uses. Nothing in
this package runs a dataset operation, opens a file or reaches the network: the
only output is a plan a person reads before anything happens.

Two rules shape the grammar. A command this build does not know is refused by
name, never approximated into the nearest intent it resembles, because a plan that
looks plausible and does the wrong thing is worse than a refusal. And the plan is
deterministic: the same sentence produces identical steps, so the review a person
gives today still describes what runs tomorrow.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Final

from omni.assistant.settings import AssistantSettings, require_enabled
from omni.core.exceptions import OmniError
from omni.rules.normalize import fold, normalize_digits

__all__ = [
    "CommandNotUnderstoodError",
    "CommandPlan",
    "Intent",
    "PlannedStep",
    "plan",
    "supported_commands",
]


class Intent(StrEnum):
    """The operation a sentence asks for."""

    FILTER = "filter"
    SELECT = "select"
    HEAD = "head"
    SORT_BY = "sort_by"
    GROUP_BY = "group_by"


#: Comparison phrases, folded spelling, longest first so the two-part forms win.
_OPERATORS: Final[tuple[tuple[str, str], ...]] = (
    ("اكبر من او يساوي", "ge"),
    ("اقل من او يساوي", "le"),
    ("greater than or equal to", "ge"),
    ("less than or equal to", "le"),
    ("لا يساوي", "ne"),
    ("not equal to", "ne"),
    ("اكبر من", "gt"),
    ("greater than", "gt"),
    ("اقل من", "lt"),
    ("less than", "lt"),
    ("يساوي", "eq"),
    ("equal to", "eq"),
    ("equals", "eq"),
    (">=", "ge"),
    ("<=", "le"),
    ("!=", "ne"),
    (">", "gt"),
    ("<", "lt"),
    ("=", "eq"),
)

#: How each comparison reads back to the person reviewing the plan.
_OPERATOR_AR: Final[dict[str, str]] = {
    "ge": "أكبر من أو يساوي",
    "le": "أقل من أو يساوي",
    "ne": "لا يساوي",
    "gt": "أكبر من",
    "lt": "أقل من",
    "eq": "يساوي",
}

#: Words that may sit between the intent word and the column name.
_FILLER: Final[frozenset[str]] = frozenset(
    {
        "الصفوف",
        "الصف",
        "صفوف",
        "صف",
        "اللي",
        "التي",
        "rows",
        "row",
        "where",
        "العمود",
        "column",
        "حسب",
        "by",
        "on",
        "من",
        "في",
        "the",
        "و",
        "and",
    }
)

#: Words that name a sort direction.
_DESCENDING: Final[frozenset[str]] = frozenset({"تنازلي", "descending", "desc", "نازل"})
_ASCENDING: Final[frozenset[str]] = frozenset({"تصاعدي", "ascending", "asc", "طالع"})

_NUMBER: Final[re.Pattern[str]] = re.compile(r"-?\d+(?:\.\d+)?")
_SPLIT: Final[re.Pattern[str]] = re.compile(r"[\s،,؛;]+")
_TRIM: Final[re.Pattern[str]] = re.compile(r"^[\W_]+|[\W_]+$")
_HEAD: Final[re.Pattern[str]] = re.compile(
    r"(?:اول|first|top)\s+(?P<n>\d+)\s*(?:صفوف|صف|صفا|rows?|records?)"
)
_SELECT: Final[re.Pattern[str]] = re.compile(
    r"(?:اختار|اختر|اعرض|select|show|keep)\s+(?:الاعمده|الاعمدة|الاعمده|columns?)\s+(?P<rest>.+)"
)
_SORT: Final[re.Pattern[str]] = re.compile(r"(?:رتب|sort|order)\s+(?:حسب|by|on)\s+(?P<rest>.+)")
_GROUP: Final[re.Pattern[str]] = re.compile(
    r"(?:جمع|group)\s+(?:حسب|by|on)\s+(?P<key>[^\s،,]+)"
    r"(?:\s+(?:واجمع|و|and|sum)\s+(?:sum\s+)?(?P<measure>[^\s،,]+))?"
)
_FILTER: Final[re.Pattern[str]] = re.compile(r"(?:صفي|فلتر|filter)\s*(?P<rest>.*)", re.DOTALL)


class CommandNotUnderstoodError(OmniError):
    """Raised when no supported intent matches the sentence."""

    def __init__(self, command: str) -> None:
        """Name the sentence and list what this build does understand."""
        shapes = ", ".join(supported_commands())
        super().__init__(
            f"الأمر «{command}» مش مفهوم، ومش هيتم تخمينه. الصيغ المدعومة: {shapes}.",
            code="OMNI-ASSIST-002",
            context={"command": command, "supported": list(supported_commands())},
        )
        self.command = command


@dataclass(frozen=True, slots=True)
class PlannedStep:
    """One step of a plan, in the shape the operation log takes."""

    operation: str
    params: dict[str, Any]
    summary_ar: str

    def to_dict(self) -> dict[str, Any]:
        """The step as ``{"name": ..., "params": ...}``, ready for a pipeline."""
        return {"name": self.operation, "params": dict(self.params)}


@dataclass(frozen=True, slots=True)
class CommandPlan:
    """A plan a person reviews before anything runs."""

    command: str
    steps: tuple[PlannedStep, ...] = ()
    notes_ar: tuple[str, ...] = field(default=())

    def to_operation_log(self) -> list[dict[str, Any]]:
        """The steps as the operation log stores them."""
        return [step.to_dict() for step in self.steps]

    def render_ar(self) -> str:
        """The plan as lines a person reads before confirming."""
        lines = [f"الأمر: {self.command}", "الخطوات المقترحة (لن تُنفَّذ قبل تأكيدك):"]
        lines += [f"{index}) {step.summary_ar}" for index, step in enumerate(self.steps, 1)]
        lines += [f"ملاحظة: {note}" for note in self.notes_ar]
        return "\n".join(lines)


def supported_commands() -> tuple[str, ...]:
    """The command shapes this build understands, for the refusal message."""
    return (
        "صفّي <العمود> أكبر من <قيمة> | filter <column> greater than <value>",
        "اختار الأعمدة <أ، ب> | select columns <a, b>",
        "أول <عدد> صفوف | first <n> rows",
        "رتّب حسب <العمود> تنازلي | sort by <column> descending",
        "جمّع حسب <العمود> واجمع <عمود> | group by <key> and sum <measure>",
    )


def plan(command: str, *, settings: AssistantSettings | None = None) -> CommandPlan:
    """Turn one sentence into a plan, refusing anything this build does not know.

    The assistant is off unless ``settings`` says otherwise; ``None`` means off.
    """
    require_enabled(settings)
    text = _normalise(command)
    for builder in (_plan_head, _plan_select, _plan_sort, _plan_group, _plan_filter):
        built = builder(command, text)
        if built is not None:
            return built
    raise CommandNotUnderstoodError(command)


def _normalise(command: str) -> str:
    """Fold letters, convert Eastern Arabic digits, lower-case, collapse spaces."""
    folded = fold(normalize_digits(command)).lower()
    return " ".join(folded.split())


def _column(token: str) -> str | None:
    """A column name from one token, or ``None`` when the token is filler."""
    cleaned = _TRIM.sub("", token)
    if not cleaned or cleaned in _FILLER:
        return None
    return cleaned


def _columns(rest: str) -> tuple[str, ...]:
    """Every column name in a list such as ``a و b`` or ``a, b and c``."""
    found = [name for token in _SPLIT.split(rest) if (name := _column(token)) is not None]
    return tuple(dict.fromkeys(found))


def _value(text: str) -> tuple[int | float | None, str | None]:
    """The first number in ``text``, as an int when it is whole.

    A comparison bound is not money arithmetic: it is handed to the executor,
    which casts it to the column's own type. The exact digits stay in the
    sentence the person wrote and in the summary they review.
    """
    match = _NUMBER.search(text)
    if match is None:
        return None, None
    try:
        number = Decimal(match.group(0))
    except InvalidOperation:  # pragma: no cover - the regex admits only numbers
        return None, None
    whole = int(number) if number == number.to_integral_value() else float(number)
    return whole, match.group(0)


def _text_value(text: str) -> tuple[str | None, str | None]:
    """The first word after the comparison, for a column that holds words.

    filter status not equal to closed compares against a string, and the
    string is taken exactly as written rather than guessed from a column type
    this module cannot see.
    """
    for token in _SPLIT.split(text):
        cleaned = _TRIM.sub("", token)
        if cleaned:
            return cleaned, cleaned
    return None, None


def _operator(text: str) -> tuple[str, int, int] | None:
    """The comparison in ``text``: its engine name and the span it occupies."""
    for phrase, name in _OPERATORS:
        position = text.find(phrase)
        if position >= 0:
            return name, position, position + len(phrase)
    return None


def _plan_head(command: str, text: str) -> CommandPlan | None:
    """``first 10 rows``."""
    match = _HEAD.search(text)
    if match is None:
        return None
    count = int(match.group("n"))
    step = PlannedStep(
        operation=Intent.HEAD.value,
        params={"n": count},
        summary_ar=f"أول {count} صفوف",
    )
    return CommandPlan(command=command, steps=(step,))


def _plan_select(command: str, text: str) -> CommandPlan | None:
    """``select columns a, b``."""
    match = _SELECT.search(text)
    if match is None:
        return None
    columns = _columns(match.group("rest"))
    if not columns:
        return None
    step = PlannedStep(
        operation=Intent.SELECT.value,
        params={"columns": list(columns)},
        summary_ar=f"اختيار الأعمدة: {', '.join(columns)}",
    )
    return CommandPlan(command=command, steps=(step,))


def _plan_sort(command: str, text: str) -> CommandPlan | None:
    """``sort by amount descending``."""
    match = _SORT.search(text)
    if match is None:
        return None
    tokens = [token for token in _SPLIT.split(match.group("rest")) if token]
    direction = "ascending"
    column: str | None = None
    for token in tokens:
        cleaned = _TRIM.sub("", token)
        if cleaned in _DESCENDING:
            direction = "descending"
            continue
        if cleaned in _ASCENDING:
            continue
        column = column or _column(token)
    if column is None:
        return None
    descending = direction == "descending"
    step = PlannedStep(
        operation=Intent.SORT_BY.value,
        params={"keys": [{"column": column, "descending": descending}]},
        summary_ar=f"ترتيب حسب {column} {'تنازلي' if descending else 'تصاعدي'}",
    )
    return CommandPlan(command=command, steps=(step,))


def _plan_group(command: str, text: str) -> CommandPlan | None:
    """``group by customer and sum amount``."""
    match = _GROUP.search(text)
    if match is None:
        return None
    key = _column(match.group("key"))
    measure = _column(match.group("measure") or "")
    if key is None:
        return None
    if measure is None:
        return None
    step = PlannedStep(
        operation=Intent.GROUP_BY.value,
        params={"keys": [key], "measures": {f"{measure}_sum": measure}},
        summary_ar=f"تجميع حسب {key} مع جمع {measure}",
    )
    note = "التجميع بيجمع القيم بس؛ لو العمود مش رقمي هيفشل عند التنفيذ."
    return CommandPlan(command=command, steps=(step,), notes_ar=(note,))


def _plan_filter(command: str, text: str) -> CommandPlan | None:
    """``filter amount greater than 1000``."""
    match = _FILTER.search(text)
    if match is None:
        return None
    rest = match.group("rest")
    found = _operator(rest)
    if found is None:
        return None
    name, start, end = found
    left, right = rest[:start], rest[end:]
    column = None
    for token in reversed([token for token in _SPLIT.split(left) if token]):
        column = _column(token)
        if column is not None:
            break
    bound: int | float | str | None
    digits: str | None
    bound, digits = _value(right)
    if bound is None:
        bound, digits = _text_value(right)
    if column is None or bound is None or digits is None:
        return None
    step = PlannedStep(
        operation=Intent.FILTER.value,
        params={"column": column, "operator": name, "value": bound, "value_text": digits},
        summary_ar=f"تصفية: العمود {column} {_OPERATOR_AR[name]} {bound}",
    )
    note = "وجود العمود ونوعه بيتأكد لما خط الأنابيب يتنفّذ، مش عند التخطيط."
    return CommandPlan(command=command, steps=(step,), notes_ar=(note,))
