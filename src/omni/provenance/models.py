"""The provenance record: where a value came from and how much to trust it.

Design rules encoded here (each one is enforced by a validator and a test):

1. Every value has at least one :class:`SourceRef` with a SHA-256 digest. There
   is no anonymous value.
2. Every source location is typed (:class:`Location` union), so a cell, a page
   region, a byte range and a database row are all describable without string
   parsing.
3. The extraction :class:`Method` is explicit and versioned. A value produced by
   OCR never looks like a value produced by a direct read.
4. Confidence is mandatory, carries its basis, and a score below
   :data:`REVIEW_THRESHOLD` forces ``review_required`` to be true. The system may
   not silently accept a low-confidence value.
5. Derived values (computation, join, aggregation, rule application) must name
   the transformations that produced them; a join must name at least two sources.
"""

from __future__ import annotations

from decimal import Decimal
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

#: Below this score a value is flagged for human review.
REVIEW_THRESHOLD: Final[float] = 0.90

#: Above this score a value may be used without a review flag.
HIGH_CONFIDENCE: Final[float] = 0.99

#: A join consumes at least two inputs by definition.
MIN_JOIN_SOURCES: Final[int] = 2


class _Record(BaseModel):
    """Common configuration: frozen, strict, no unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)


class SourceKind(StrEnum):
    """What kind of thing the bytes came from."""

    FILE = "file"
    DATABASE = "database"
    API = "api"
    EMAIL = "email"
    WEB = "web"
    MANUAL = "manual"
    COMPUTED = "computed"


class IntegrityStatus(StrEnum):
    """Whether the source digest was re-checked after reading."""

    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    NOT_APPLICABLE = "not_applicable"


class SourceRef(_Record):
    """One physical or logical source of a value."""

    source_id: str = Field(min_length=1, max_length=200)
    kind: SourceKind
    uri: str = Field(min_length=1, description="file:// path, db://dsn/table, https:// ...")
    sha256: Sha256Hex
    size_bytes: int = Field(ge=0)
    mime_type: str | None = None
    captured_at: AwareDatetime
    integrity: IntegrityStatus = IntegrityStatus.UNVERIFIED
    integrity_verified_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _integrity_needs_proof(self) -> Self:
        if self.integrity is IntegrityStatus.VERIFIED and self.integrity_verified_at is None:
            raise ValueError("integrity='verified' requires integrity_verified_at")
        if (
            self.integrity is not IntegrityStatus.VERIFIED
            and self.integrity_verified_at is not None
        ):
            raise ValueError("integrity_verified_at set without integrity='verified'")
        return self


class BBox(_Record):
    """Axis-aligned rectangle in PDF/Image user space (points, origin top-left)."""

    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("bbox must satisfy x1 >= x0 and y1 >= y0")
        return self


class CellLocation(_Record):
    """A single spreadsheet cell."""

    kind: Literal["cell"] = "cell"
    sheet: str = Field(min_length=1)
    row: int = Field(ge=1, description="1-based row number as shown to the user")
    column: int = Field(ge=1, description="1-based column number")
    a1: str = Field(min_length=1, description="A1 notation, e.g. 'C17'")
    sheet_index: int = Field(ge=0, description="0-based sheet order in the workbook")
    table_id: str | None = Field(default=None, description="detected table inside the sheet")


class RangeLocation(_Record):
    """A rectangular spreadsheet range."""

    kind: Literal["range"] = "range"
    sheet: str = Field(min_length=1)
    range_a1: str = Field(min_length=1, description="e.g. 'A1:F120'")
    rows: int = Field(ge=1)
    columns: int = Field(ge=1)
    sheet_index: int = Field(ge=0)


class PageLocation(_Record):
    """A region of a PDF page or an image."""

    kind: Literal["page"] = "page"
    page: int = Field(ge=1, description="1-based page number")
    bbox: BBox | None = None
    rotation: float = Field(default=0.0, description="page /Rotate in degrees")


class TextSpanLocation(_Record):
    """A character span inside an extracted text stream."""

    kind: Literal["text_span"] = "text_span"
    page: int | None = Field(default=None, ge=1)
    start: int = Field(ge=0, description="inclusive character offset")
    end: int = Field(ge=0, description="exclusive character offset")
    text_sha256: Sha256Hex

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end < self.start:
            raise ValueError("text span end must be >= start")
        return self


class ByteRangeLocation(_Record):
    """A byte range inside a binary container."""

    kind: Literal["byte_range"] = "byte_range"
    offset: int = Field(ge=0)
    length: int = Field(gt=0)


class RowLocation(_Record):
    """A row of a derived dataset (used for computed values)."""

    kind: Literal["row"] = "row"
    dataset_id: str = Field(min_length=1)
    row_index: int = Field(ge=0)
    column: str = Field(min_length=1)


class DatabaseRowLocation(_Record):
    """A row of a database table, addressed by primary key."""

    kind: Literal["db_row"] = "db_row"
    table: str = Field(min_length=1)
    primary_key: dict[str, str] = Field(min_length=1)
    query_sha256: Sha256Hex


class JsonPointerLocation(_Record):
    """A value inside a JSON/XML document (RFC 6901 pointer)."""

    kind: Literal["json_pointer"] = "json_pointer"
    pointer: str = Field(pattern=r"^(/([^/~]|~[01])*)*$")


class LineLocation(_Record):
    """A line inside a text-like source (log file, CSV, code)."""

    kind: Literal["line"] = "line"
    line: int = Field(ge=1)
    column: int | None = Field(default=None, ge=1)


class WholeSourceLocation(_Record):
    """The value applies to the source as a whole (e.g. a file-level checksum)."""

    kind: Literal["whole_source"] = "whole_source"


Location = Annotated[
    CellLocation
    | RangeLocation
    | PageLocation
    | TextSpanLocation
    | ByteRangeLocation
    | RowLocation
    | DatabaseRowLocation
    | JsonPointerLocation
    | LineLocation
    | WholeSourceLocation,
    Field(discriminator="kind"),
]


class Method(StrEnum):
    """How a value was obtained."""

    DIRECT_READ = "direct_read"
    CACHED_VALUE = "cached_value"
    FORMULA_EVALUATION = "formula_evaluation"
    OCR = "ocr"
    LAYOUT_ANALYSIS = "layout_analysis"
    TABLE_DETECTION = "table_detection"
    TYPE_INFERENCE = "type_inference"
    COMPUTATION = "computation"
    JOIN = "join"
    AGGREGATION = "aggregation"
    RULE_APPLICATION = "rule_application"
    MANUAL_ENTRY = "manual_entry"
    IMPORT_MAPPING = "import_mapping"


class MethodRecord(_Record):
    """The method plus the exact tool and version that performed it."""

    name: Method
    tool: str = Field(min_length=1, description="component that produced the value")
    tool_version: str = Field(min_length=1)
    parameters: dict[str, str] = Field(default_factory=dict)
    deterministic: bool = Field(
        default=True,
        description="False for methods whose output may change between identical runs",
    )


class ConfidenceBasis(StrEnum):
    """Why the confidence score has the value it has."""

    EXACT = "exact"
    CHECKSUM_VERIFIED = "checksum_verified"
    DETERMINISTIC_RULE = "deterministic_rule"
    CROSS_CHECKED = "cross_checked"
    STATISTICAL = "statistical"
    MODEL_SCORE = "model_score"
    HEURISTIC = "heuristic"


class Confidence(_Record):
    """A confidence score with its basis and supporting signals."""

    score: float = Field(ge=0.0, le=1.0)
    basis: ConfidenceBasis
    signals: dict[str, float] = Field(default_factory=dict)
    review_required: bool = False

    @model_validator(mode="after")
    def _low_score_needs_review(self) -> Self:
        if self.score < REVIEW_THRESHOLD and not self.review_required:
            raise ValueError(
                f"confidence {self.score} is below the review threshold "
                f"{REVIEW_THRESHOLD}; review_required must be True"
            )
        return self

    @model_validator(mode="after")
    def _exact_is_certain(self) -> Self:
        if self.basis is ConfidenceBasis.EXACT and self.score < HIGH_CONFIDENCE:
            raise ValueError("basis='exact' requires score >= 0.99")
        return self


class ActorKind(StrEnum):
    """Who or what produced the value."""

    USER = "user"
    SYSTEM = "system"
    IMPORTER = "importer"
    RULE = "rule"
    SCHEDULER = "scheduler"


class Actor(_Record):
    """Identity of the producer, for the audit trail."""

    kind: ActorKind
    actor_id: str = Field(min_length=1, max_length=200)
    display_name: str | None = None


_DERIVED_METHODS: Final[frozenset[Method]] = frozenset(
    {
        Method.COMPUTATION,
        Method.AGGREGATION,
        Method.RULE_APPLICATION,
    }
)
_MODEL_METHODS: Final[frozenset[Method]] = frozenset(
    {
        Method.OCR,
        Method.LAYOUT_ANALYSIS,
        Method.TABLE_DETECTION,
        Method.TYPE_INFERENCE,
    }
)


class Provenance(_Record):
    """Complete provenance of one value.

    A provenance record is immutable and content-addressable: ``content_hash``
    covers every field, so a provenance record cannot be edited without the
    change being visible.
    """

    schema_version: Literal["1.0"] = "1.0"
    value_id: str = Field(min_length=1, max_length=200)
    sources: list[SourceRef] = Field(min_length=1)
    location: Location
    method: MethodRecord
    confidence: Confidence
    lineage_node_id: str = Field(min_length=1)
    transformation_ids: list[str] = Field(default_factory=list)
    actor: Actor
    created_at: AwareDatetime
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _unique_sources(self) -> Self:
        ids = [source.source_id for source in self.sources]
        if len(ids) != len(set(ids)):
            raise ValueError("source_id values must be unique within a provenance record")
        return self

    @model_validator(mode="after")
    def _derived_needs_transformations(self) -> Self:
        if self.method.name in _DERIVED_METHODS and not self.transformation_ids:
            raise ValueError(
                f"method={self.method.name.value!r} requires at least one transformation id"
            )
        return self

    @model_validator(mode="after")
    def _join_needs_two_sources(self) -> Self:
        if self.method.name is Method.JOIN and len(self.sources) < MIN_JOIN_SOURCES:
            raise ValueError("method='join' requires at least two sources")
        return self

    @model_validator(mode="after")
    def _model_methods_carry_scores(self) -> Self:
        if self.method.name in _MODEL_METHODS and self.confidence.basis is ConfidenceBasis.EXACT:
            raise ValueError(
                f"method={self.method.name.value!r} cannot claim basis='exact'; "
                "model and heuristic outputs must state their real basis"
            )
        return self

    @model_validator(mode="after")
    def _location_matches_method(self) -> Self:
        if self.method.name is Method.OCR and not isinstance(
            self.location, PageLocation | TextSpanLocation
        ):
            raise ValueError("OCR provenance must point at a page or a text span")
        return self

    @property
    def content_hash(self) -> str:
        """SHA-256 over the canonical form of this record."""
        return sha256_hex(canonical_json(self.model_dump(mode="json")))

    def to_canonical(self) -> bytes:
        """Canonical JSON bytes, used for hashing and for the audit trail."""
        return canonical_json(self.model_dump(mode="json"))

    def needs_review(self) -> bool:
        """True when a human must confirm this value before it is reported."""
        return self.confidence.review_required or self.confidence.score < REVIEW_THRESHOLD

    def one_click_trace(self) -> dict[str, Any]:
        """The payload the UI shows when a user clicks a number.

        It answers three questions in order: where did it come from, how was it
        produced, how much should I trust it.
        """
        return {
            "value_id": self.value_id,
            "sources": [
                {
                    "uri": source.uri,
                    "sha256": source.sha256,
                    "size_bytes": source.size_bytes,
                    "integrity": source.integrity.value,
                }
                for source in self.sources
            ],
            "location": self.location.model_dump(mode="json"),
            "method": {
                "name": self.method.name.value,
                "tool": self.method.tool,
                "tool_version": self.method.tool_version,
                "parameters": dict(sorted(self.method.parameters.items())),
            },
            "confidence": {
                "score": self.confidence.score,
                "basis": self.confidence.basis.value,
                "review_required": self.needs_review(),
            },
            "transformations": list(self.transformation_ids),
            "lineage_node_id": self.lineage_node_id,
        }


def confidence_from_signals(
    *,
    basis: ConfidenceBasis,
    signals: dict[str, float],
    floor: float = 0.0,
) -> Confidence:
    """Derive a :class:`Confidence` from named signals.

    The rule is deliberately simple and auditable: the score is the minimum
    signal, clamped into ``[floor, 1.0]``. Averages hide a single bad signal,
    and a bad signal is exactly what must survive into the review flag.
    """
    if not signals:
        raise ValueError("confidence_from_signals requires at least one signal")
    for name, value in signals.items():
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"signal {name!r}={value} outside [0, 1]")
    score = min(max(floor, min(signals.values())), 1.0)
    score = float(Decimal(str(score)).quantize(Decimal("0.0001")))
    return Confidence(
        score=score,
        basis=basis,
        signals=dict(sorted(signals.items())),
        review_required=score < REVIEW_THRESHOLD,
    )
