"""Dataset versioning on top of the store and the catalog.

A version is immutable: the table is serialised to Arrow IPC, stored by content
hash, and the catalog records the version number, parent, operation and column
schema. Two identical tables produce the same object key, so committing the same
data twice costs one object and two catalog rows - the history is preserved even
when the bytes are shared.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import pyarrow as pa

from omni.core.exceptions import OmniError
from omni.storage.cache import ipc_to_table, table_to_ipc
from omni.storage.catalog import Catalog, VersionRow
from omni.storage.schema import require_unique_columns
from omni.storage.store import ContentAddressedStore


class VersionError(OmniError):
    """Raised when a version cannot be committed or materialised."""

    def __init__(
        self, message: str, *, code: str = "OMNI-STORE-060", context: dict[str, Any] | None = None
    ) -> None:
        """Build the error with a taxonomy code and a context mapping."""
        super().__init__(message, code=code, context=context or {})


@dataclass(frozen=True, slots=True)
class DatasetVersion:
    """One committed version of a dataset."""

    dataset_id: str
    version: int
    content_hash: str
    object_key: str
    rows: int
    columns: tuple[dict[str, Any], ...]
    parent_version: int | None
    operation_id: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: VersionRow) -> DatasetVersion:
        """Convert a catalog row into a version object."""
        return cls(
            dataset_id=row.dataset_id,
            version=row.version,
            content_hash=row.content_hash,
            object_key=row.object_key,
            rows=row.rows,
            columns=row.columns,
            parent_version=row.parent_version,
            operation_id=row.operation_id,
            created_at=row.created_at,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the CLI and the report."""
        return {
            "dataset_id": self.dataset_id,
            "version": self.version,
            "content_hash": self.content_hash,
            "object_key": self.object_key,
            "rows": self.rows,
            "columns": list(self.columns),
            "parent_version": self.parent_version,
            "operation_id": self.operation_id,
            "created_at": self.created_at,
        }


def _columns_of(table: pa.Table) -> tuple[dict[str, Any], ...]:
    return tuple({"name": field.name, "type": str(field.type)} for field in table.schema)


class VersionStore:
    """Commits and reads dataset versions."""

    def __init__(self, catalog: Catalog, store: ContentAddressedStore) -> None:
        """Bind versioning to a catalog and a store."""
        self.catalog = catalog
        self.store = store

    def create_dataset(self, name: str, *, dataset_id: str | None = None) -> str:
        """Register a new dataset identity and return its id."""
        identifier = dataset_id or f"dataset:{uuid.uuid4().hex[:16]}"
        self.catalog.create_dataset(identifier, name)
        return identifier

    def commit(
        self,
        dataset_id: str,
        table: pa.Table,
        *,
        operation_id: str | None = None,
        content_hash: str | None = None,
    ) -> DatasetVersion:
        """Store the table and append a version row."""
        if self.catalog.dataset_row(dataset_id) is None:
            raise VersionError(
                "dataset is not registered",
                code="OMNI-STORE-061",
                context={"dataset_id": dataset_id},
            )
        require_unique_columns(table, where="a saved table")
        payload = table_to_ipc(table)
        entry = self.store.put_bytes(payload, media_type="application/vnd.apache.arrow.file")
        self.catalog.register_object(
            entry.key,
            size=entry.size,
            stored_size=entry.stored_size,
            media_type=entry.media_type,
            compression=entry.compression,
            encrypted=entry.encrypted,
            key_id=entry.key_id,
        )
        # الهاش المسجّل لازم يوصف البايتات المخزّنة نفسها: تقرير النسخة بيكتب
        # الهاش ده جانب الملف، والقارئ بيهشّ الملف ويقارن. هاش المصدر (CSV مثلًا)
        # أو هاش جدول بترميز تاني بيتسجل هنا وبعدين مايطابقش الملف أبدًا.
        if content_hash is not None and content_hash.lower() != entry.key:
            raise VersionError(
                "content_hash must describe the bytes that are stored for the version",
                code="OMNI-STORE-067",
                context={
                    "dataset_id": dataset_id,
                    "content_hash": content_hash,
                    "stored": entry.key,
                },
            )
        latest = self.catalog.latest_version(dataset_id)
        version = self.catalog.add_version(
            dataset_id,
            content_hash=entry.key,
            object_key=entry.key,
            rows=table.num_rows,
            columns=_columns_of(table),
            parent_version=latest.version if latest is not None else None,
            operation_id=operation_id,
        )
        committed = self.catalog.version(dataset_id, version)
        if committed is None:  # pragma: no cover - a committed row must exist
            raise VersionError("version row disappeared after commit", code="OMNI-STORE-062")
        return DatasetVersion.from_row(committed)

    def materialise(self, version: DatasetVersion) -> pa.Table:
        """Load the table behind a version."""
        payload = self.store.get_bytes(version.object_key)
        table = ipc_to_table(payload)
        if table.num_rows != version.rows:
            raise VersionError(
                "materialised table does not match the version row",
                code="OMNI-STORE-063",
                context={"expected": version.rows, "actual": table.num_rows},
            )
        return table

    def latest(self, dataset_id: str) -> DatasetVersion | None:
        """Newest version, if any."""
        row = self.catalog.latest_version(dataset_id)
        return DatasetVersion.from_row(row) if row is not None else None

    def history(self, dataset_id: str) -> list[DatasetVersion]:
        """Every version, oldest first."""
        return [DatasetVersion.from_row(row) for row in self.catalog.history(dataset_id)]

    def repair_content_hashes(self) -> list[tuple[str, int, str, str]]:
        """اجعل كل صف نسخة يقول هاش البايتات اللي هو فعلاً بيشاور عليها.

        صف قديم اتكتب بهاش المصدر (CSV) مش هاش الـArrow المخزّن كان بيخلّي كل
        بناء تقرير يفشل على مشروع سليم. التصحيح بيتأكد الأول إن البايتات نفسها
        سليمة: المخزن معنون بالمحتوى وبيتحقق من الهاش وهو بيقرأ، فأي تلف بيرمي
        قبل ما الصف يتلمس. بيرجع الصفوف اللي اتصلحت.
        """
        repaired: list[tuple[str, int, str, str]] = []
        for row in self.catalog.all_versions():
            if row.content_hash.lower() == row.object_key.lower():
                continue
            self.store.get_bytes(row.object_key)  # يرمي لو البايتات مش مطابقة
            self.catalog.set_content_hash(row.dataset_id, row.version, row.object_key)
            repaired.append((row.dataset_id, row.version, row.content_hash, row.object_key))
        return repaired

    def diff(self, dataset_id: str, left: int, right: int) -> dict[str, Any]:
        """Compare two versions by hash, row count and schema."""
        first = self.catalog.version(dataset_id, left)
        second = self.catalog.version(dataset_id, right)
        if first is None or second is None:
            raise VersionError(
                "version not found",
                code="OMNI-STORE-064",
                context={"dataset_id": dataset_id, "left": left, "right": right},
            )
        left_names = {column["name"]: column["type"] for column in first.columns}
        right_names = {column["name"]: column["type"] for column in second.columns}
        return {
            "dataset_id": dataset_id,
            "left": left,
            "right": right,
            "same_content": first.content_hash == second.content_hash,
            "row_delta": second.rows - first.rows,
            "columns_added": sorted(set(right_names) - set(left_names)),
            "columns_removed": sorted(set(left_names) - set(right_names)),
            "columns_retyped": sorted(
                name
                for name in set(left_names) & set(right_names)
                if left_names[name] != right_names[name]
            ),
        }
