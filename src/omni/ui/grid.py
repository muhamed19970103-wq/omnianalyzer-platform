"""A grid over ten million rows that only ever holds a page of them.

The view asks for the cell the reader is looking at; the model answers from a
page it fetched once, and asks the database for another page only when the
reader moves past the end of what it holds.

Three things keep that true at ten million rows:

* **key paging** - when the source is a base table the page is read by ``rowid``
  range, so page 39,000 costs the same as page 1. A view (a Parquet file read in
  place) has no ``rowid``, so it falls back to ``LIMIT/OFFSET``, which is slower
  and is measured as such;
* **chunked fetch** - a page is fetched in chunks that shrink when the memory
  budget is under pressure, and every chunk is a cancellation checkpoint, so a
  long fetch stops when the reader closes the file;
* **eviction** - the page cache gives pages back before the budget refuses a
  new one, and it is what a memory-pressure callback reclaims first.
"""

# ruff: noqa: S608 - every identifier passes through identifier(); values are bound.

from __future__ import annotations

import time
from collections import OrderedDict
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import duckdb
from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableView,
    QWidget,
)

from omni.branding.catalog import t
from omni.branding.money import number_text
from omni.storage.xlsx_stream import export_query
from omni.ui import b_theme
from omni.viz.aggregate import identifier

__all__ = ["DuckTableModel", "PageCache", "VirtualGrid", "display_value"]

DISPLAY_ROLES = (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole)

#: Bytes one cached cell is assumed to cost: a Python object plus its slot.
CELL_BYTES = 96


class PageCache:
    """The last few pages, oldest dropped first."""

    def __init__(self, capacity: int = 48) -> None:
        """Hold at most ``capacity`` pages."""
        self._capacity = max(1, capacity)
        self._pages: OrderedDict[int, list[tuple[Any, ...]]] = OrderedDict()
        self._bytes = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, page: int) -> list[tuple[Any, ...]] | None:
        """One page, or None when it is not held."""
        rows = self._pages.get(page)
        if rows is None:
            self.misses += 1
            return None
        self.hits += 1
        self._pages.move_to_end(page)
        return rows

    def clear(self) -> None:
        """Forget every page, after the data behind them changed."""
        self._pages.clear()
        self._bytes = 0

    def put(self, page: int, rows: list[tuple[Any, ...]]) -> None:
        """Keep one page, dropping the least recently used."""
        previous = self._pages.pop(page, None)
        if previous is not None:
            self._bytes -= _page_bytes(previous)
        self._pages[page] = rows
        self._bytes += _page_bytes(rows)
        self._pages.move_to_end(page)
        while len(self._pages) > self._capacity:
            _dropped, evicted = self._pages.popitem(last=False)
            self._bytes -= _page_bytes(evicted)
            self.evictions += 1

    def evict(self, count: int) -> int:
        """Drop the ``count`` oldest pages; returns the bytes given back."""
        freed = 0
        for _ in range(max(0, count)):
            if not self._pages:
                break
            _dropped, evicted = self._pages.popitem(last=False)
            freed += _page_bytes(evicted)
            self.evictions += 1
        self._bytes = max(0, self._bytes - freed)
        return freed

    def evict_all(self) -> int:
        """Drop every page; this is what a memory-pressure callback calls."""
        freed = self._bytes
        self._pages.clear()
        self._bytes = 0
        return freed

    @property
    def bytes_held(self) -> int:
        """Approximate bytes held by the cached pages."""
        return self._bytes

    def __len__(self) -> int:
        """How many pages are held."""
        return len(self._pages)


def _page_bytes(rows: list[tuple[Any, ...]]) -> int:
    """Approximate bytes a page of Python tuples costs."""
    if not rows:
        return 0
    return len(rows) * max(1, len(rows[0])) * CELL_BYTES


LRM = "\u200e"
#: How many columns stay in view while the rest scroll: the row number and the first field.
PINNED_COLUMNS = 2

#: عرض العمود: بيسع أطول قيمة في أول صفحة، بين حد أدنى وحد أقصى.
COLUMN_MIN_W: Final[int] = 96
COLUMN_MAX_W: Final[int] = 260
COLUMN_PAD_W: Final[int] = 24
#: عدد الصفوف اللي بيتقاس عليها العرض: الصفحة الأولى بس، مش الجدول كله.
COLUMN_SAMPLE_ROWS: Final[int] = 40


def display_value(value: Any, column: str = "") -> str:
    """A cell as the reader sees it: numbers grouped, and always left to right.

    A number inside a right-to-left cell would otherwise put its minus sign at
    the end, so every number carries a left-to-right mark.

    ``column`` is the column's name, because the one rule in
    :mod:`omni.branding.money` writes money with two decimals and every other
    unit with up to six: a money column used to come out as «1,000» in the grid
    and «1,000.00» in the card above it.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "نعم" if value else "لا"
    if isinstance(value, (int, float, Decimal)):
        return LRM + number_text(value, column=column)
    return str(value)


class DuckTableModel(QAbstractTableModel):
    """Rows read from a DuckDB view a page at a time."""

    def __init__(
        self,
        connection: duckdb.DuckDBPyConnection,
        source: str = "src",
        columns: list[str] | None = None,
        *,
        page_size: int = 256,
        cache_pages: int = 48,
        row_numbers: bool = True,
        parent: Any = None,
        cancellation: Any = None,
        budget: Any = None,
    ) -> None:
        """Bind the model to a view, and learn how many rows it holds.

        ``cancellation`` is a :class:`omni.storage.cancel.CancellationToken` and
        ``budget`` a :class:`omni.storage.budget.MemoryBudgetManager`; both are
        optional so a caller that has neither keeps the old behaviour exactly.
        """
        super().__init__(parent)
        self._connection = connection
        self._source = identifier(source)
        self._columns = columns or self._discover_columns()
        self._row_numbers = row_numbers
        self._offset = 1 if row_numbers else 0
        self._page_size = page_size
        self._pages = PageCache(cache_pages)
        self._cancellation = cancellation
        self._budget = budget
        self._rowid = self._has_rowid()
        counted = connection.execute(f"SELECT count(*) FROM {self._source}").fetchone()
        self._rows = int(counted[0]) if counted else 0
        self._filters: dict[str, str] = {}
        self.fetches = 0
        self.last_fetch_ms = 0.0

    @property
    def connection(self) -> duckdb.DuckDBPyConnection:
        """The connection this model reads from, so another file can be loaded into it."""
        return self._connection

    @property
    def page_cache(self) -> PageCache:
        """The page cache, so a memory-pressure callback can shrink it."""
        return self._pages

    def _has_rowid(self) -> bool:
        """Whether the source is a base table, which can be paged by row id."""
        try:
            self._connection.execute(f"SELECT rowid FROM {self._source} LIMIT 1").fetchone()
        except Exception:
            return False
        return True

    def attach_budget(self, budget: Any) -> None:
        """Let a memory budget take the page cache back when the process is under pressure."""
        self._budget = budget
        budget.register_reclaimer("grid-page-cache", self._pages.evict_all)

    def reload(self, source: str | None = None) -> None:
        """Re-read the view after the table changed, keeping the same connection.

        The caller has already written the new table; this only tells every view
        the columns and the row count are different now.
        """
        self.beginResetModel()
        try:
            if source is not None:
                self._source = identifier(source)
            self._columns = self._discover_columns()
            self._rows = self._counted()
            self._rowid = self._has_rowid()
            self._pages.clear()
        finally:
            self.endResetModel()

    def _where(self) -> tuple[str, list[Any]]:
        """The WHERE clause the current column filters make, with its parameters."""
        clauses: list[str] = []
        params: list[Any] = []
        for column, text in self._filters.items():
            clauses.append(f"CAST({identifier(column)} AS VARCHAR) ILIKE ?")
            params.append(f"%{text}%")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def _counted(self) -> int:
        """How many rows the filters leave."""
        where, params = self._where()
        counted = self._connection.execute(
            f"SELECT count(*) FROM {self._source}{where}", params
        ).fetchone()
        return int(counted[0]) if counted else 0

    @property
    def filters(self) -> dict[str, str]:
        """The text each column is filtered by."""
        return dict(self._filters)

    def set_column_filter(self, column: str, text: str) -> int:
        """Filter one column by text, and hand back the rows that are left."""
        self.beginResetModel()
        try:
            if text.strip():
                self._filters[column] = text.strip()
            else:
                self._filters.pop(column, None)
            self._rows = self._counted()
            self._pages.clear()
        finally:
            self.endResetModel()
        return self._rows

    def is_number_column(self, column: int) -> bool:
        """العمود رقمي؟ (النتيجة محفوظة: DESCRIBE مش بتتنفذ في كل خلية)."""
        cache = getattr(self, "_number_columns_cache", None)
        if cache is None:
            cache = set(self.numeric_columns())
            self._number_columns_cache = cache
        return self.column_label(column) in cache

    def number_alignment(self, column: int) -> Any:
        """محاذاة خلية رقمية: يمين، ومحاذاة عشرية معناها يمين والتقريب ثابت."""
        if self.is_number_column(column):
            # `AlignAbsolute`: من غيرها Qt بتقرا AlignRight كـ«حد البداية»، وفي
            # واجهة RTL البداية على اليمين — فالرقم كان بيتحاذى شمال الخلية.
            # بالـabsolute المحاذاة على الحد اليمين الفعلي، والنقطة العشرية على
            # بكسل واحد في العمود كله.
            return int(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter
                | Qt.AlignmentFlag.AlignAbsolute
            )
        return None

    def numeric_columns(self) -> list[str]:
        """The data columns whose type can be added up."""
        kinds: tuple[str, ...] = (
            "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UBIGINT", "UINTEGER",
            "FLOAT", "DOUBLE", "DECIMAL",
        )  # fmt: skip
        described = self._connection.execute(f"DESCRIBE SELECT * FROM {self._source}").fetchall()
        return [str(row[0]) for row in described if str(row[1]).upper().startswith(kinds)]

    def measure_columns(self) -> list[str]:
        """الأعمدة الرقمية اللي ليها مجموع: الكميات، مش المعرّفات.

        رقم القيد وكود الحساب والسنة أرقام، وجمعها بيحط في صف الإجمالي رقمًا
        محدش حسبه، والقارئ بيقراه مبلغ. العمود بيتشال لو اسمه بيقول إنه معرّف،
        أو لو قيمه الصحيحة متسلسلة 1،2،3… — شكل المعرّف. ولو مش متأكد، بيتشال:
        الفراغ أأمن من رقم غلط.
        """
        candidates = self.numeric_columns()
        if not candidates:
            return []
        parts: list[str] = []
        for index, name in enumerate(candidates):
            quoted = identifier(name)
            parts.append(
                f"count({quoted}) AS n{index}, count(DISTINCT {quoted}) AS d{index}, "
                f"min({quoted}) AS lo{index}, max({quoted}) AS hi{index}"
            )
        row = self._connection.execute(f"SELECT {', '.join(parts)} FROM {self._source}").fetchone()
        measures: list[str] = []
        for index, name in enumerate(candidates):
            if _looks_like_identifier(str(name)):
                continue
            count, distinct, low, high = (row or ())[index * 4 : index * 4 + 4]
            try:
                integral = float(low) == int(low) and float(high) == int(high)
            except (TypeError, ValueError):
                integral = False
            if integral and count and distinct == count and (high - low) == (count - 1):
                # 1،2،3… أو 1000،1001،1002…: تسلسل معرّف مش كمية.
                continue
            measures.append(name)
        return measures

    def totals(self) -> dict[str, Any]:
        """The sum of every numeric column over the rows the filters leave."""
        names = self.measure_columns()
        if not names:
            return {}
        where, params = self._where()
        parts = ", ".join(f"sum({identifier(name)})" for name in names)
        row = self._connection.execute(
            f"SELECT {parts} FROM {self._source}{where}", params
        ).fetchone()
        return dict(zip(names, row or [], strict=False))

    @property
    def source(self) -> str:
        """The table or view the rows come from, quoted and ready for a query."""
        return self._source

    def where_clause(self) -> tuple[str, list[Any]]:
        """The column filters as a WHERE clause and the values they bind."""
        return self._where()

    def query(self, sql: str, params: Any = None) -> list[tuple[Any, ...]]:
        """Run one read-only statement on the table's own connection."""
        return self._connection.execute(sql, params or []).fetchall()

    def export_query(self) -> tuple[str, list[Any]]:
        """The SELECT the reader is looking at: every column, the filters applied."""
        where, params = self._where()
        return f"SELECT * FROM {self._source}{where}", params

    def export(self, path: str | Path, *, writer: str = "xlsxwriter") -> dict[str, Any]:
        """Write the rows the filters leave to an .xlsx workbook.

        ``xlsxwriter`` streams the rows out in batches, so a large table does not
        have to fit in memory first. It is the only writer for a table today.
        """
        if writer != "xlsxwriter":
            raise ValueError(f"لا يوجد كاتب اسمه {writer}")
        sql, params = self.export_query()
        result = export_query(self._connection, sql, path, title="", params=params)
        return result.to_dict()

    def _discover_columns(self) -> list[str]:
        """The view's columns, without reading a row."""
        described = self._connection.execute(f"SELECT * FROM {self._source} LIMIT 0").description
        return [str(column[0]) for column in described or []]

    @property
    def columns(self) -> list[str]:
        """Column names, left to right as stored."""
        return list(self._columns)

    def rowCount(  # noqa: N802 - Qt API
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        """Every row in the view, virtualized."""
        return 0 if parent is not None and parent.isValid() else self._rows

    def columnCount(  # noqa: N802 - Qt API
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        """Every column in the view, including the row number when it is shown."""
        if parent is not None and parent.isValid():
            return 0
        return len(self._columns) + self._offset

    def is_row_number(self, column: int) -> bool:
        """Whether a view column carries the row number rather than data."""
        return self._row_numbers and column == 0

    def column_label(self, column: int) -> str:
        """The header of a view column."""
        if self.is_row_number(column):
            return "#"
        return self._columns[column - self._offset]

    def data_column(self, column: int) -> int | None:
        """The data column behind a view column, or None for the row number."""
        if self.is_row_number(column):
            return None
        index = column - self._offset
        return index if 0 <= index < len(self._columns) else None

    def data(
        self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        """One cell, from the page that holds it."""
        if index.isValid() and role == int(Qt.ItemDataRole.TextAlignmentRole):
            # عمود الأرقام على اليمين: النقطة العشرية على خط واحد في العمود كله،
            # فالمحاسب يقارن المقادير رأسيًا من غير ما عينه تتحرك لكل صف.
            return self.number_alignment(index.column())
        if not index.isValid() or role not in DISPLAY_ROLES:
            return None
        column = self.data_column(index.column())
        if column is None:
            return display_value(index.row() + 1)
        values = self._safe_row(index.row())
        if values is None:
            return t("shell.grid.cell_error")
        return display_value(values[column], self._columns[column])

    def headerData(  # noqa: N802 - Qt API
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        """Column names across, row numbers down."""
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self.column_label(section)
        return f"{section + 1:,}"

    def raw_value(self, row: int, column: int) -> Any:
        """The value before formatting, for the source viewer."""
        data_column = self.data_column(column)
        if data_column is None:
            return row + 1
        values = self._safe_row(row)
        if values is None:
            return None
        return values[data_column]

    def row_values(self, row: int) -> dict[str, Any]:
        """One row as a mapping, the way a report cites it."""
        values = self._row(row)
        return dict(zip(self._columns, values, strict=True))

    def _safe_row(self, row: int) -> tuple[Any, ...] | None:
        """The row, or None when it could not be read.

        A read that fails on one cell must not take the window down with it:
        the grid says so in the cell and the rest of the table stays usable.
        """
        try:
            return self._row(row)
        except Exception as error:  # a bad cell is a message, not a crash
            self.last_error = f"{type(error).__name__}: {error}"
            return None

    def _row(self, row: int) -> tuple[Any, ...]:
        """The row, fetching its page when the cache does not hold it."""
        page_index, offset = divmod(row, self._page_size)
        page = self._pages.get(page_index)
        if page is None:
            page = self._fetch(page_index)
            self._pages.put(page_index, page)
        return page[offset]

    def _chunk_rows(self) -> int:
        """Rows to ask for in one round trip, smaller under memory pressure."""
        if self._budget is None:
            return self._page_size
        share = getattr(self._budget, "fetch_share", 1.0)
        return max(32, int(self._page_size * max(0.125, min(1.0, share))))

    def _make_room(self) -> None:
        """Give the page cache back when the budget is close to its ceiling."""
        if self._budget is None:
            return
        level = self._budget.level()
        if level == "ok":
            return
        freed = self._pages.evict(max(1, len(self._pages) // 2))
        self._budget.note_reclaimed(freed, what="grid-page-cache")

    def _fetch(self, page_index: int) -> list[tuple[Any, ...]]:
        """Read one page from the database, in chunks, honouring cancellation."""
        if self._cancellation is not None:
            self._cancellation.checkpoint()
        projection = ", ".join(identifier(column) for column in self._columns)
        wanted = self._page_size
        start = page_index * self._page_size
        rows: list[tuple[Any, ...]] = []
        started = time.perf_counter()
        where, params = self._where()
        while len(rows) < wanted:
            take = min(self._chunk_rows(), wanted - len(rows))
            offset = start + len(rows)
            if self._rowid and not where:
                fetched = self._connection.execute(
                    f"SELECT {projection} FROM {self._source} "
                    f"WHERE rowid BETWEEN ? AND ? ORDER BY rowid",
                    [offset, offset + take - 1],
                ).fetchall()
            else:
                fetched = self._connection.execute(
                    f"SELECT {projection} FROM {self._source}{where} LIMIT ? OFFSET ?",
                    [*params, take, offset],
                ).fetchall()
            if not fetched:
                break
            rows.extend(tuple(row) for row in fetched)
            if self._cancellation is not None:
                self._cancellation.checkpoint()
            if len(fetched) < take:
                break
        self.last_fetch_ms = (time.perf_counter() - started) * 1000.0
        self.fetches += 1
        self._make_room()
        return rows

    def page_stats(self) -> dict[str, int | float]:
        """What the cache did, for a report line."""
        return {
            "pages_held": len(self._pages),
            "page_hits": self._pages.hits,
            "page_misses": self._pages.misses,
            "evictions": self._pages.evictions,
            "cache_bytes": self._pages.bytes_held,
            "key_paging": int(self._rowid),
            "fetches": self.fetches,
            "rows": self._rows,
            "last_fetch_ms": round(self.last_fetch_ms, 2),
        }


class FilterRow(QWidget):
    """One filter field per column, sitting under the header.

    The design gives the row its own height, 24 pixels, and one field per column, so a
    reader narrows a column without opening a dialog. The fields follow the
    header: same widths, same horizontal scroll.
    """

    filter_changed = Signal(str, str)

    def __init__(self, model: DuckTableModel, parent: Any = None) -> None:
        """A field for every column that holds data."""
        super().__init__(parent)
        self.setObjectName("filterRow")
        metrics = b_theme.tokens()["metrics"]
        self.setFixedHeight(int(metrics["table_filter_row_h"]))
        self._fields: dict[int, QLineEdit] = {}
        for column in range(model.columnCount()):
            if model.is_row_number(column):
                continue
            name = model.column_label(column)
            field = QLineEdit(self)
            field.setObjectName("filterField")
            # الحقل بيفضل بلا كلمة مكتوبة: الكلمة نفسها تحت كل عمود بتتقري
            # صف ترويسة تاني. الاسم اللي بيفسر الحقل في التلميح وفي قارئ الشاشة.
            field.setPlaceholderText("")
            field.setToolTip(f"فلترة عمود «{name}»")
            field.setAccessibleName(f"فلترة عمود {name}")
            field.setClearButtonEnabled(True)
            # The design gives the filter row 24 pixels; a field that grows past it
            # would hang over the first data row.
            field.setFixedHeight(int(metrics["table_filter_row_h"]) - 2)
            field.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            field.textChanged.connect(
                lambda text, column_name=name: self.filter_changed.emit(column_name, text)
            )
            self._fields[column] = field

    def fields(self) -> dict[int, QLineEdit]:
        """The field of each column, by model column."""
        return dict(self._fields)

    def place(self, header: Any) -> int:
        """Lay every field over the column it filters, and hand back how many."""
        placed = 0
        for column, field in self._fields.items():
            left = header.sectionViewportPosition(column)
            width = header.sectionSize(column)
            field.setGeometry(left + 1, 1, max(width - 2, 24), self.height() - 2)
            placed += 1
        return placed


#: كلمات في اسم العمود بتقول إنه معرّف: رقم قيد، كود حساب، سنة… مالهاش مجموع.
IDENTIFIER_NAME_HINTS: Final = (
    "رقم",
    "كود",
    "مسلسل",
    "id",
    "#",
    "سنة",
    "هوية",
    "موبايل",
    "هاتف",
    "تليفون",
    "ضريبي",
)


def _looks_like_identifier(name: str) -> bool:
    """Whether a column name says the column is a number and not a quantity."""
    text = name.strip().lower()
    return any(hint in text for hint in IDENTIFIER_NAME_HINTS)


def _total_alignment(model: DuckTableModel, column: int) -> Qt.AlignmentFlag:
    """محاذاة خلية الإجمالي: رقم تحت رقمه على اليمين، والباقي في النص."""
    if model.is_row_number(column) or model.is_number_column(column):
        return (
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignVCenter
            | Qt.AlignmentFlag.AlignAbsolute
        )
    return Qt.AlignmentFlag.AlignCenter


class TotalRow(QWidget):
    """The bottom row of the table: «الإجمالي» and the sum of every numeric column.

    It follows the filters, so it always adds up the rows the reader can see by
    scrolling, and it sits on the design's total-row colours.
    """

    TITLE = "الإجمالي"

    def __init__(self, model: DuckTableModel, parent: Any = None) -> None:
        """One label for every model column."""
        super().__init__(parent)
        self.setObjectName("totalRow")
        # A plain QWidget only paints the background the sheet gives it when it is
        # told to, so the total row asks for it.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._model = model
        self.setFixedHeight(int(b_theme.tokens()["metrics"]["table"]["total_row_height"]))
        self._labels: dict[int, QLabel] = {}
        for column in range(model.columnCount()):
            label = QLabel("", self)
            label.setObjectName("totalCell")
            label.setAlignment(_total_alignment(model, column))
            self._labels[column] = label
        self.refresh()

    def label(self, column: int) -> QLabel:
        """The label of one model column."""
        return self._labels[column]

    def refresh(self) -> dict[str, Any]:
        """Recompute the sums from the database and write them in.

        A table that cannot be read leaves the row blank instead of taking the
        window down with it: a dead connection is a state the reader has to see
        and fix, not a crash that hides the screen behind it.
        """
        try:
            totals = self._model.totals()
        except Exception:  # the sums of a table nothing can read are unknown
            totals = {}
        for column, label in self._labels.items():
            if self._model.is_row_number(column):
                label.setText(self.TITLE)
                continue
            value = totals.get(self._model.column_label(column))
            label.setText(
                ""
                if value is None
                else LRM + number_text(value, column=self._model.column_label(column))
            )
        return totals

    def place(self, header: Any) -> int:
        """Put each label under the column it adds up.

        عمود رقم الصف بقى ضيّق (بعرضه المحسوب)، وكلمة «الإجمالي» أوسع منه، فحدّه
        بيتوسّع لجوه على العمود اللي جنبه بدل ما الكلمة تتقص.
        """
        for column, label in self._labels.items():
            left = header.sectionViewportPosition(column)
            width = header.sectionSize(column)
            if self._model.is_row_number(column):
                needed = label.sizeHint().width()
                if needed > width:
                    left -= needed - width
                    width = needed
            label.setGeometry(left, 0, width, self.height())
        return len(self._labels)


class _MarginView(QTableView):
    """A table view that keeps room above and below its rows for extra rows of widgets.

    ``QTableView`` sets its own viewport margins every time it lays out, so extra
    room has to be added after that, in ``updateGeometries``.
    """

    def __init__(self, parent: Any = None) -> None:
        """No extra room until the owner asks for it."""
        super().__init__(parent)
        self.extra_top = 0
        self.extra_bottom = 0
        self._adjusting = False
        self.wheel_target: _MarginView | None = None
        self.geometry_hook: Any = None

    def wheelEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Scroll the view this one shadows, so the wheel works over the pinned columns."""
        if self.wheel_target is not None:
            bar = self.wheel_target.verticalScrollBar()
            bar.setValue(bar.value() - event.angleDelta().y())
            event.accept()
            return
        super().wheelEvent(event)

    def updateGeometries(self) -> None:  # noqa: N802 - Qt API
        """Lay out as usual, then push the rows down and up by the extra room."""
        super().updateGeometries()
        if self._adjusting or not (self.extra_top or self.extra_bottom):
            return
        self._adjusting = True
        try:
            self.setViewportMargins(
                0, self.horizontalHeader().height() + self.extra_top, 0, self.extra_bottom
            )
            header = self.horizontalHeader()
            # The margins moved the rows down; the header goes back to the top edge,
            # and the filter row sits between it and the first row.
            header.setGeometry(
                self.viewport().x(), self.frameWidth(), self.viewport().width(), header.height()
            )
        finally:
            self._adjusting = False
        if self.geometry_hook is not None:
            # The viewport just moved, and the widgets laid over it follow it.
            self.geometry_hook()


class VirtualGrid(_MarginView):
    """A table view tuned for very long datasets."""

    def __init__(self, model: DuckTableModel, parent: Any = None) -> None:
        """Attach the model and set the reading order."""
        super().__init__(parent)
        # The design's table rules are keyed on this name, so the grid has to carry it.
        self.setObjectName("DataGrid")
        self.setModel(model)
        self._table_model = model
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        # the row number is a model column now, so the header strip is not needed
        self.verticalHeader().setVisible(False)
        self.setCornerButtonEnabled(False)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(True)
        metrics = b_theme.tokens()["metrics"]
        self.verticalHeader().setMinimumSectionSize(int(metrics["table_row_h"]))
        self.verticalHeader().setDefaultSectionSize(int(metrics["table_row_h"]))
        # Qt will not go below the height the font needs; asking for the token
        # value as the minimum is what keeps the row at the design's 26 pixels.
        self.verticalHeader().setMinimumSectionSize(int(metrics["table_row_h"]))
        self.verticalHeader().setSectionResizeMode(self.verticalHeader().ResizeMode.Fixed)
        header = self.horizontalHeader()
        # العمود الأخير ما بياخدش المساحة الفاضلة لوحده: «الحالة» اللي محتواه
        # ست كلمات كان بياخد نص الجدول وأعمدة الأسماء تتزنق. التوزيع بيحصل في
        # `fit_columns` بنسبة المحتوى، والسكرول الأفقي بيفضل شغال لما الأعمدة
        # تبقى أوسع من الشاشة.
        header.setStretchLastSection(False)
        header.setDefaultSectionSize(140)
        # An Arabic column name must sit on one line: a squeezed section wrapped
        # it into a column of letters, which is what the first Windows build did.
        header.setMinimumSectionSize(96)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setFixedHeight(int(metrics["table_header_h"]))
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.filter_row = FilterRow(model, self)
        self.filter_row.filter_changed.connect(self.apply_filter)
        header.geometriesChanged.connect(self._place_filter_row)
        header.sectionResized.connect(lambda *_args: self._place_filter_row())
        self.horizontalScrollBar().valueChanged.connect(lambda _value: self._place_filter_row())
        self._place_filter_row()
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.total_row = TotalRow(model, self)
        self._filter_height = self.filter_row.height()
        self.extra_top = self._filter_height
        self.extra_bottom = self.total_row.height()
        self.geometry_hook = self._place_pinned
        self.updateGeometries()
        self.pinned_count = PINNED_COLUMNS
        self.pinned = self._build_pinned(model)
        header.sectionResized.connect(lambda *_args: self._place_pinned())
        header.geometriesChanged.connect(self._place_pinned)
        self.horizontalScrollBar().valueChanged.connect(lambda _value: self._place_pinned())
        model.modelReset.connect(self.total_row.refresh)
        # أول ما الصفوف توصل، الأعمدة بتاخد عرض محتواها.
        model.modelReset.connect(self.fit_columns)
        self._place_pinned()

    def _build_pinned(self, model: DuckTableModel) -> QTableView:
        """A second view on the same model that keeps the first columns in sight.

        It shares the model, the selection and the vertical scroll bar, so a
        click, a scroll or a filter acts on both and nothing is copied.
        """
        view = _MarginView(self)
        view.setObjectName("pinnedGrid")
        view.wheel_target = self
        view.extra_top = self._filter_height
        view.extra_bottom = self.total_row.height()
        view.setModel(model)
        view.setSelectionModel(self.selectionModel())
        view.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        view.setFrameShape(QFrame.Shape.NoFrame)
        # The pinned block is one shaded strip in the design, not striped rows.
        view.setAlternatingRowColors(False)
        view.setWordWrap(False)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        view.verticalHeader().setVisible(False)
        view.verticalHeader().setDefaultSectionSize(self.verticalHeader().defaultSectionSize())
        view.verticalHeader().setMinimumSectionSize(self.verticalHeader().minimumSectionSize())
        view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        view.horizontalHeader().setFixedHeight(self.horizontalHeader().height())
        view.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        view.horizontalHeader().setStretchLastSection(False)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        view.updateGeometries()
        for column in range(self.pinned_count, model.columnCount()):
            view.setColumnHidden(column, True)
        self.verticalScrollBar().valueChanged.connect(view.verticalScrollBar().setValue)
        view.verticalScrollBar().valueChanged.connect(self.verticalScrollBar().setValue)
        # The pinned block has no scroll bar of its own, so a move down there has
        # to scroll the table that owns the rows.
        self.selectionModel().currentRowChanged.connect(
            lambda current, _previous: self.scrollTo(
                current, QAbstractItemView.ScrollHint.EnsureVisible
            )
        )
        view.show()
        return view

    def set_pinned_count(self, count: int) -> int:
        """Keep this many columns in sight while the rest scroll; zero turns it off."""
        total = self._table_model.columnCount()
        count = max(0, min(int(count), total))
        self.pinned_count = count
        self.pinned.setVisible(count > 0)
        for column in range(total):
            self.pinned.setColumnHidden(column, column >= count)
        self._place_pinned()
        return count

    def toggle_pinned(self) -> int:
        """Turn the pinned block off, or back to the design's two columns."""
        return self.set_pinned_count(0 if self.pinned_count else PINNED_COLUMNS)

    def clear_filters(self) -> int:
        """Empty every filter field, so the table shows every row again."""
        for field in self.filter_row.fields().values():
            field.clear()
        return self._table_model.rowCount()

    def fit_columns(self) -> int:
        """وسّع كل عمود على قد أطول قيمة فيه، من غير ما يكسر تخطيط الصف.

        العميل «مؤسسة أسيوط للمقاولات» كان بيتقطع «مؤسسة أسيوط للمقا...» لأن
        كل عمود كان واقف على عرض افتراضي واحد. الالتفاف ممنوع — الصف ارتفاعه
        26px ثابت — فالحل عرض أوسع، بحد أقصى عشان العمود ما يبلعش الشاشة.
        """
        model = self._table_model
        columns = model.columnCount()
        if columns <= 0:
            return 0
        font = self.font()
        metrics = QFontMetrics(font)
        rows = min(COLUMN_SAMPLE_ROWS, model.rowCount())
        fitted = 0
        widths: list[int] = []
        for column in range(columns):
            title = str(model.headerData(column, Qt.Orientation.Horizontal) or "")
            widest = metrics.horizontalAdvance(title)
            for row in range(rows):
                text = model.data(model.index(row, column), Qt.ItemDataRole.DisplayRole)
                if text:
                    widest = max(widest, metrics.horizontalAdvance(str(text)))
            widths.append(max(COLUMN_MIN_W, min(COLUMN_MAX_W, widest + COLUMN_PAD_W)))
        widths = self._spread_leftover(widths)
        for column, width in enumerate(widths):
            self.setColumnWidth(column, width)
            fitted += 1
        self._place_pinned()
        return fitted

    def _spread_leftover(self, widths: list[int]) -> list[int]:
        """المساحة الفاضلة تتوزّع بنسبة المحتوى، وبسقف ضعف أوسع نص في العمود.

        عمود قصير المحتوى ما بياخدش أكتر من ضعف محتواه، والباقي بيروح لأوسع
        عمود. لما الأعمدة تبقى أوسع من الشاشة مفيش زيادة، فالسكرول بيفضل شغال.

        عمود رقم الصف ما بيشاركش: ترقيم بعرض 193px مش مساحة مستحقّة، والمساحة
        اللي بياخدها بتتخصم من أعمدة المحتوى.
        """
        total = sum(widths)
        available = self.viewport().width()
        if not widths or total <= 0 or available <= total:
            return widths
        fixed = {
            index: width
            for index, width in enumerate(widths)
            if self._table_model.is_row_number(index)
        }
        flexible = [index for index in range(len(widths)) if index not in fixed]
        if not flexible:
            return widths
        base = sum(widths[index] for index in flexible)
        free = available - sum(fixed.values())
        share = free / base if base else 1.0
        spread = list(widths)
        for index in flexible:
            spread[index] = min(int(widths[index] * share), widths[index] * 2)
        leftover = available - sum(spread)
        if leftover > 0:
            widest = max(flexible, key=lambda index: widths[index])
            spread[widest] += leftover
        return spread

    def _place_pinned(self) -> None:
        """Keep the pinned view on the reading edge, as wide as its columns."""
        pinned = getattr(self, "pinned", None)
        if pinned is None:
            return
        width = 0
        for column in range(self.pinned_count):
            size = self.columnWidth(column)
            pinned.setColumnWidth(column, size)
            width += size
        frame = self.frameWidth()
        viewport = self.viewport().geometry()
        height = self.horizontalHeader().height() + self._filter_height + viewport.height()
        height += self.total_row.height()
        pinned.setGeometry(viewport.right() + 1 - width, frame, width, height)
        pinned.horizontalHeader().setFixedHeight(self.horizontalHeader().height())
        self.filter_row.setGeometry(
            viewport.x(),
            frame + self.horizontalHeader().height(),
            viewport.width(),
            self._filter_height,
        )
        self.total_row.setGeometry(
            viewport.x(), viewport.bottom() + 1, viewport.width(), self.total_row.height()
        )
        self.filter_row.raise_()
        self.total_row.raise_()
        self.total_row.place(self.horizontalHeader())

    def showEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """أول ما الجدول يظهر، الأعمدة بتاخد عرضها على المساحة الحقيقية.

        `fit_columns` بتحتاج عرض الـviewport، والـviewport قبل الظهور عرضه
        صفر — فالتوزيع كان بيحصل على مساحة غلط.
        """
        super().showEvent(event)
        # التوزيع بيحتاج عرض الـviewport بعد التخطيط، مش قبلُ: أول دورة في
        # الـevent loop هي أول لحظة العرض فيها معروف.
        QTimer.singleShot(0, self.fit_columns)

    def _place_filter_row(self) -> None:
        """Keep the filter fields over their columns after a scroll or a resize."""
        row = getattr(self, "filter_row", None)
        if row is not None:
            row.place(self.horizontalHeader())
        self._place_pinned()

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        """Re-place the filter row when the view changes size, and re-spread the columns."""
        super().resizeEvent(event)
        self._place_filter_row()
        self.fit_columns()

    def apply_filter(self, column: str, text: str) -> int:
        """Filter one column and hand back the rows that are left."""
        rows = self._table_model.set_column_filter(column, text)
        self._place_filter_row()
        return rows
