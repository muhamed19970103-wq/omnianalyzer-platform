"""The connector surface: what a data source must answer, and how it proves it is safe."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import pyarrow as pa

from omni.core.exceptions import OmniError


class ConnectorError(OmniError):
    """Raised when a connector cannot open, inspect or read its source."""

    def __init__(
        self, message: str, *, code: str = "OMNI-CON-010", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    """One column as the source describes it."""

    name: str
    type_name: str
    nullable: bool = True


@dataclass(frozen=True, slots=True)
class TableInfo:
    """One table, its columns, and the row count the source reports."""

    name: str
    columns: tuple[ColumnInfo, ...]
    row_count: int | None = None
    schema: str = ""


@dataclass(frozen=True, slots=True)
class WriteAttempt:
    """One real write statement and what the engine did with it."""

    statement: str
    kind: str
    refused: bool
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "statement": self.statement,
            "kind": self.kind,
            "refused": self.refused,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class ReadOnlyProof:
    """The record of every write the connector tried and could not make."""

    connector: str
    attempts: tuple[WriteAttempt, ...] = ()

    @property
    def enforced(self) -> bool:
        """True only when every attempted write was refused."""
        return bool(self.attempts) and all(attempt.refused for attempt in self.attempts)

    @property
    def kinds(self) -> tuple[str, ...]:
        """The statement kinds that were attempted."""
        return tuple(attempt.kind for attempt in self.attempts)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "connector": self.connector,
            "enforced": self.enforced,
            "attempts": [attempt.to_dict() for attempt in self.attempts],
        }


@dataclass(slots=True)
class PushdownReport:
    """What the source did versus what the caller had to do."""

    table: str
    filter_expression: str
    rows_in_source: int
    rows_delivered: int
    plan: tuple[str, ...] = ()

    @property
    def filtered_in_source(self) -> int:
        """Rows the source dropped itself."""
        return self.rows_in_source - self.rows_delivered

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report."""
        return {
            "table": self.table,
            "filter": self.filter_expression,
            "rows_in_source": self.rows_in_source,
            "rows_delivered": self.rows_delivered,
            "filtered_in_source": self.filtered_in_source,
            "plan": list(self.plan),
        }


@runtime_checkable
class Connector(Protocol):
    """What every data source must be able to do."""

    name: str

    def tables(self) -> tuple[TableInfo, ...]:
        """The tables this source exposes."""
        ...

    def batches(self, query: str, *, batch_size: int = 50_000) -> Iterator[pa.RecordBatch]:
        """Yield the result in bounded batches, never the whole result at once."""
        ...

    def read_only_proof(self) -> ReadOnlyProof:
        """Run real write statements and record the refusals."""
        ...


@dataclass(slots=True)
class Registry:
    """The plugin interface: a name, a factory, and nothing else."""

    _factories: dict[str, Callable[..., Connector]] = field(default_factory=dict)

    def register(self, name: str) -> Callable[[Callable[..., Connector]], Callable[..., Connector]]:
        """Register a connector factory under a name."""

        def decorator(factory: Callable[..., Connector]) -> Callable[..., Connector]:
            """Decorator."""
            if name in self._factories:
                raise ConnectorError(
                    "a connector is already registered under this name",
                    code="OMNI-CON-011",
                    context={"name": name},
                )
            self._factories[name] = factory
            return factory

        return decorator

    def create(self, name: str, **options: Any) -> Connector:
        """Build a connector by name."""
        factory = self._factories.get(name)
        if factory is None:
            raise ConnectorError(
                "no connector is registered under this name",
                code="OMNI-CON-012",
                context={"name": name, "known": sorted(self._factories)},
            )
        return factory(**options)

    def names(self) -> tuple[str, ...]:
        """Every registered connector name."""
        return tuple(sorted(self._factories))


CONNECTORS = Registry()
