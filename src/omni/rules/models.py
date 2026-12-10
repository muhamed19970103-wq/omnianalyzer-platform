"""Rule pack schema.

A rule pack is data, never code. The guarantees the platform promises about
regulatory logic are encoded as model constraints here:

* every rule cites at least one :class:`RuleSource` with a retrieval date and a
  document hash, so an invented rule cannot be represented;
* every rule declares the jurisdiction and the effective date window it applies
  to, and the window must be inside the pack window;
* every rule ships at least one executable :class:`RuleTestCase`, so a rule that
  nobody can test cannot be published;
* every rule carries its own version and its own reviewer, both null by default,
  and a reviewer made of spaces is refused: an unsigned rule is stated as
  unsigned, never as signed by nobody in particular;
* the expression language is a closed set of operators (no ``eval``), with a
  bounded depth, so a rule pack cannot execute arbitrary code.
"""

from __future__ import annotations

import re
from datetime import date
from enum import StrEnum
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from omni.core.ids import canonical_json, sha256_hex

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
SemVer = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
_RULE_ID_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Z]{2,6}(?:-[A-Z0-9]{1,12}){1,6}$")

#: Operators the expression language accepts. Every operator is total: it either
#: returns a value or raises a typed evaluation error, never ``None`` silently.
OPERATORS: Final[frozenset[str]] = frozenset(
    {
        "and",
        "or",
        "not",
        "eq",
        "ne",
        "lt",
        "le",
        "gt",
        "ge",
        "add",
        "sub",
        "mul",
        "div",
        "abs",
        "neg",
        "round",
        "coalesce",
        "in",
        "between",
        "is_null",
        "len",
        "lower",
        "upper",
        "startswith",
        "endswith",
        "contains",
        "date_between",
    }
)

MAX_EXPRESSION_DEPTH: Final[int] = 24
MAX_EXPRESSION_NODES: Final[int] = 512


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)


class RuleSeverity(StrEnum):
    """How a failed rule is presented to the user."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Jurisdiction(_Record):
    """The legal scope a rule applies to."""

    country_code: CountryCode = Field(description="ISO 3166-1 alpha-2, e.g. 'EG'")
    subdivision: str | None = Field(default=None, max_length=8, description="e.g. 'EG-C'")
    tax_system: str | None = Field(default=None, max_length=64)


class RuleSource(_Record):
    """A citation that a rule is derived from.

    ``document_sha256`` is mandatory: a rule must point at the exact bytes of the
    regulation or guidance it encodes, so that a later revision is detectable.
    """

    source_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    publisher: str = Field(min_length=1, max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    document_sha256: Sha256Hex
    retrieved_at: AwareDatetime
    citation: str = Field(
        min_length=1, max_length=300, description="article / section / paragraph reference"
    )
    language: str = Field(default="ar", max_length=16)


class EffectiveWindow(_Record):
    """The dates on which a rule is in force (inclusive)."""

    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be >= effective_from")
        return self

    def covers(self, day: date) -> bool:
        """Return True when ``day`` falls inside this window."""
        if day < self.effective_from:
            return False
        return self.effective_to is None or day <= self.effective_to


class Expression(_Record):
    """A node of the closed rule expression language.

    Shape::

        {"op": "and", "args": [ {...}, {...} ]}
        {"ref": "invoice.total"}
        {"const": "123.45"}
    """

    op: str | None = None
    args: list[Expression] = Field(default_factory=list)
    ref: str | None = Field(default=None, max_length=200)
    const: Any = None

    @model_validator(mode="after")
    def _exactly_one_form(self) -> Self:
        # ``const`` may not be JSON null: a null constant is expressed with the
        # ``is_null`` operator instead, which keeps the three forms unambiguous
        # and makes a dump/validate round trip exact.
        forms = [self.op is not None, self.ref is not None, self.const is not None]
        if sum(forms) != 1:
            raise ValueError("an expression node must be exactly one of op / ref / const")
        if self.op is not None:
            if self.op not in OPERATORS:
                raise ValueError(f"unknown operator {self.op!r}; allowed: {sorted(OPERATORS)}")
            if not self.args:
                raise ValueError(f"operator {self.op!r} requires at least one argument")
            if self.op in {"not", "abs", "neg", "is_null", "len", "lower", "upper"} and (
                len(self.args) != 1
            ):
                raise ValueError(f"operator {self.op!r} takes exactly one argument")
        if self.ref is not None and not self.ref.strip():
            raise ValueError("ref cannot be blank")
        return self

    def walk(self) -> list[Expression]:
        """Return every node of the tree in pre-order."""
        out: list[Expression] = [self]
        for arg in self.args:
            out.extend(arg.walk())
        return out

    def depth(self) -> int:
        """Return the height of the tree (a leaf has depth 1)."""
        if not self.args:
            return 1
        return 1 + max(arg.depth() for arg in self.args)

    def referenced_fields(self) -> list[str]:
        """Return the sorted, de-duplicated field references used by the tree."""
        return sorted({node.ref for node in self.walk() if node.ref is not None})


class FieldSpec(_Record):
    """An input field a rule reads."""

    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_.]*$")
    dtype: Literal["money", "decimal", "integer", "text", "date", "boolean", "quantity"]
    required: bool = True
    description_ar: str = Field(min_length=1, max_length=300)
    description_en: str = Field(min_length=1, max_length=300)


class RuleTestCase(_Record):
    """One executable example that pins a rule's behaviour."""

    case_id: str = Field(min_length=1, max_length=100)
    given: dict[str, Any] = Field(min_length=1)
    expect_result: bool
    expect_message_contains: str | None = Field(default=None, max_length=300)


class Rule(_Record):
    """A single declarative check."""

    rule_id: str = Field(min_length=3, max_length=80)
    name_ar: str = Field(min_length=1, max_length=200)
    name_en: str = Field(min_length=1, max_length=200)
    description_ar: str = Field(min_length=1, max_length=2000)
    description_en: str = Field(min_length=1, max_length=2000)
    severity: RuleSeverity
    category: str = Field(min_length=1, max_length=80)
    jurisdiction: Jurisdiction
    window: EffectiveWindow
    source_refs: list[str] = Field(min_length=1)
    version: SemVer | None = Field(
        default=None,
        description="the rule's own version; null means it ships at the pack's version",
    )
    reviewed_by: str | None = Field(
        default=None,
        max_length=200,
        description="qualified professional who signed off this rule; null until one does",
    )
    inputs: list[FieldSpec] = Field(min_length=1)
    expression: Expression
    message_ar: str = Field(min_length=1, max_length=1000)
    message_en: str = Field(min_length=1, max_length=1000)
    remediation_ar: str | None = Field(default=None, max_length=1000)
    tests: list[RuleTestCase] = Field(min_length=1)

    @model_validator(mode="after")
    def _reviewer_is_a_name(self) -> Self:
        if self.reviewed_by is not None and not self.reviewed_by.strip():
            raise ValueError(
                "reviewed_by is blank; leave it null until a named professional signs the rule"
            )
        return self

    @model_validator(mode="after")
    def _rule_id_shape(self) -> Self:
        if not _RULE_ID_RE.match(self.rule_id):
            raise ValueError(
                f"rule_id {self.rule_id!r} must look like 'VAT-EG-OUTPUT-01' "
                "(upper-case segments separated by '-')"
            )
        return self

    @model_validator(mode="after")
    def _expression_bounded(self) -> Self:
        nodes = self.expression.walk()
        if len(nodes) > MAX_EXPRESSION_NODES:
            raise ValueError(f"expression has {len(nodes)} nodes, limit is {MAX_EXPRESSION_NODES}")
        if self.expression.depth() > MAX_EXPRESSION_DEPTH:
            raise ValueError(
                f"expression depth {self.expression.depth()} exceeds limit {MAX_EXPRESSION_DEPTH}"
            )
        return self

    @model_validator(mode="after")
    def _references_declared_inputs(self) -> Self:
        declared = {spec.name for spec in self.inputs}
        used = set(self.expression.referenced_fields())
        undeclared = sorted(used - declared)
        if undeclared:
            raise ValueError(f"expression reads undeclared inputs: {undeclared}")
        unused = sorted(declared - used)
        if unused:
            raise ValueError(f"declared inputs never read by the expression: {unused}")
        return self

    @model_validator(mode="after")
    def _test_cases_cover_declared_inputs(self) -> Self:
        declared = {spec.name for spec in self.inputs}
        for case in self.tests:
            missing = sorted(declared - set(case.given))
            if missing:
                raise ValueError(f"test case {case.case_id!r} is missing inputs {missing}")
        return self


class RulePack(_Record):
    """A versioned bundle of rules for one jurisdiction and window."""

    schema_version: Literal["1.0"] = "1.0"
    pack_id: str = Field(min_length=3, max_length=80, pattern=r"^[a-z][a-z0-9-]*$")
    version: SemVer
    title_ar: str = Field(min_length=1, max_length=300)
    title_en: str = Field(min_length=1, max_length=300)
    jurisdiction: Jurisdiction
    window: EffectiveWindow
    sources: list[RuleSource] = Field(min_length=1)
    rules: list[Rule] = Field(min_length=1)
    created_at: AwareDatetime
    supersedes: str | None = Field(default=None, max_length=80)
    reviewed_by: str | None = Field(
        default=None, max_length=200, description="qualified professional who signed off"
    )

    @model_validator(mode="after")
    def _reviewer_is_a_name(self) -> Self:
        if self.reviewed_by is not None and not self.reviewed_by.strip():
            raise ValueError(
                "reviewed_by is blank; leave it null until a named professional signs the pack"
            )
        return self

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        source_ids = [source.source_id for source in self.sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("source_id values must be unique within a pack")
        rule_ids = [rule.rule_id for rule in self.rules]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("rule_id values must be unique within a pack")
        case_ids = [case.case_id for rule in self.rules for case in rule.tests]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("test case_id values must be unique within a pack")
        return self

    @model_validator(mode="after")
    def _rules_cite_pack_sources(self) -> Self:
        known = {source.source_id for source in self.sources}
        for rule in self.rules:
            unknown = sorted(set(rule.source_refs) - known)
            if unknown:
                raise ValueError(f"rule {rule.rule_id!r} cites unknown sources {unknown}")
        return self

    @model_validator(mode="after")
    def _rules_inside_pack_window(self) -> Self:
        for rule in self.rules:
            if rule.window.effective_from < self.window.effective_from:
                raise ValueError(f"rule {rule.rule_id!r} starts before the pack window")
            if (
                self.window.effective_to is not None
                and rule.window.effective_to is not None
                and rule.window.effective_to > self.window.effective_to
            ):
                raise ValueError(f"rule {rule.rule_id!r} ends after the pack window")
        return self

    @model_validator(mode="after")
    def _rules_share_pack_jurisdiction(self) -> Self:
        for rule in self.rules:
            if rule.jurisdiction.country_code != self.jurisdiction.country_code:
                raise ValueError(
                    f"rule {rule.rule_id!r} jurisdiction {rule.jurisdiction.country_code} "
                    f"differs from pack {self.jurisdiction.country_code}"
                )
        return self

    @property
    def content_hash(self) -> str:
        """SHA-256 over the canonical form of this pack (the pack's identity)."""
        return sha256_hex(canonical_json(self.model_dump(mode="json")))
