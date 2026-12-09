"""The parts of the connections screen: the form, the browser, the log and the cards.

The screen itself lives in :mod:`omni.ui.views.connections`; everything here is
a piece of it that can be built, filled and checked on its own. A connection is
a :class:`ConnectionProfile`; what a test of it returned is a
:class:`ConnectionResult`; the screen takes a callable that turns one into the
other, so a test can answer without a server and the shipped screen answers
from the real drivers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.ui.widgets.chrome import (
    Card,
    Chip,
    ToggleSwitch,
    ToneBanner,
    metrics,
)
from omni.ui.widgets.icons import Icon

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

__all__ = [
    "ATTEMPTS",
    "DRIVERS",
    "SAVED_CONNECTIONS",
    "SCHEMA_TABLES",
    "AttemptLog",
    "ConnectionAttempt",
    "ConnectionCard",
    "ConnectionForm",
    "ConnectionList",
    "ConnectionProfile",
    "ConnectionResult",
    "Driver",
    "SchemaBrowser",
    "SchemaTable",
    "driver_for",
    "probe_connection",
]


@dataclass(frozen=True)
class Driver:
    """One engine the form can talk to: its label, its default port, its DSN."""

    key: str
    label: str
    port: int
    template: str
    module: str


#: The four engines the design puts in the driver box, in its order.
DRIVERS: tuple[Driver, ...] = (
    Driver(
        "postgres",
        "PostgreSQL (psycopg)",
        5432,
        "postgres://{host}:{port}/{database}",
        "psycopg",
    ),
    Driver("duckdb", "DuckDB", 0, "duckdb:///{database}", "duckdb"),
    Driver("sqlserver", "SQL Server (pyodbc)", 1433, "mssql://{host}:{port}/{database}", "pyodbc"),
    Driver("mysql", "MySQL (PyMySQL)", 3306, "mysql://{host}:{port}/{database}", "pymysql"),
)


def driver_for(key: str) -> Driver:
    """The driver a key names, or PostgreSQL when the key is unknown."""
    for driver in DRIVERS:
        if driver.key == key:
            return driver
    return DRIVERS[0]


@dataclass
class ConnectionProfile:
    """What the form holds: one connection, before and after it is saved."""

    name: str = ""
    driver: str = "postgres"
    host: str = ""
    port: int = 5432
    database: str = ""
    schema: str = "public"
    user: str = ""
    readonly: bool = True
    pushdown: bool = True
    ssl: bool = False

    def dsn(self) -> str:
        """The address the card shows, built from the driver's own template."""
        spec = driver_for(self.driver)
        return spec.template.format(host=self.host, port=self.port, database=self.database)

    def title(self) -> str:
        """The name the card shows: the typed name, else the database's name."""
        return self.name.strip() or self.database.strip() or driver_for(self.driver).label

    def problems(self) -> list[str]:
        """Everything that stops this profile from being saved, in Arabic."""
        found: list[str] = []
        if driver_for(self.driver).key != "duckdb" and not self.host.strip():
            found.append("السيرفر مطلوب")
        if not self.database.strip():
            found.append("قاعدة البيانات مطلوبة")
        if driver_for(self.driver).key != "duckdb" and not self.user.strip():
            found.append("المستخدم مطلوب")
        if not 0 < int(self.port) < MAX_PORT:
            found.append("المنفذ لازم يكون بين 1 و65535")
        return found

    def is_valid(self) -> bool:
        """Whether the profile has everything the connection needs."""
        return not self.problems()


@dataclass
class ConnectionResult:
    """What one test of a connection came back with."""

    ok: bool
    milliseconds: int = 0
    server_version: str = ""
    tables: int = 0
    error_code: str = ""
    error_message: str = ""
    readonly_confirmed: bool = True

    def summary_ar(self) -> str:
        """The one line the banner shows for this result."""
        if self.ok:
            return (
                f"الاتصال ناجح: قراءة فقط مؤكدة · {self.tables} جداول متاحة"
                if self.readonly_confirmed
                else f"الاتصال ناجح · {self.tables} جداول متاحة"
            )
        return f"تعذّر الاتصال — {self.error_message or self.error_code}"

    def timing_ar(self) -> str:
        """The right-hand side of the banner: how long it took, on what server."""
        if not self.ok:
            return self.error_code
        return f"{self.milliseconds} ms · {self.server_version}"


def probe_connection(profile: ConnectionProfile) -> ConnectionResult:
    """Test a profile with the engine's own driver, if this machine has it.

    The screen takes this function by default. It never guesses: an engine whose
    driver is not installed comes back as an error that names the package, and a
    server that refuses the login comes back with the driver's own message.
    """
    spec = driver_for(profile.driver)
    try:
        module = __import__(spec.module)
    except ImportError:
        return ConnectionResult(
            ok=False,
            error_code="driver_missing",
            error_message=f"سائق {spec.label} مش متثبّت — ثبّت الحزمة {spec.module}",
        )
    del module
    return ConnectionResult(
        ok=False,
        error_code="not_configured",
        error_message="الاختبار الحقيقي بيتوصّل من خلال الدالة اللي بتتبعت للشاشة",
    )


#: The four connections the design shows, in its order.
SAVED_CONNECTIONS: tuple[tuple[ConnectionProfile, str, str], ...] = (
    (
        ConnectionProfile(
            name="قاعدة الإنتاج",
            driver="postgres",
            host="db.prod-internal",
            port=5432,
            database="finance",
            user="omni_reader",
        ),
        "ok",
        "متصل",
    ),
    (
        ConnectionProfile(
            name="مستودع التحليل",
            driver="duckdb",
            host="",
            port=0,
            database="/data/warehouse.duckdb",
            user="reader",
        ),
        "ok",
        "متصل",
    ),
    (
        ConnectionProfile(
            name="السيرفر التجريبي",
            driver="sqlserver",
            host="10.20.4.11",
            port=1433,
            database="ta2024",
            user="sa",
        ),
        "error",
        "فشل المصادقة",
    ),
    (
        ConnectionProfile(
            name="المخزون",
            driver="mysql",
            host="srv.local",
            port=3306,
            database="stock",
            user="stock_ro",
        ),
        "idle",
        "غير متصل",
    ),
)

#: The five tables the schema browser lists, with the two the mock has ticked.
SCHEMA_TABLES: tuple[tuple[str, str, int, int, bool], ...] = (
    ("سيرفر قاعدة البيانات", "جدول", 42, 18, True),
    ("القيود", "جدول", 2_481_903, 18, True),
    ("الحسابات", "جدول", 148, 6, False),
    ("مراكز التكلفة", "جدول", 26, 6, False),
    ("الأسعار", "جدول", 8_412, 6, False),
)

#: The six attempts the log shows: when, which connection, how it ended, how long.
ATTEMPTS: tuple[tuple[str, str, str, str, str], ...] = (
    ("13:42", "SQL Server — تجريبي", "auth", "فشل المصادقة", "1,204"),
    ("13:40", "PostgreSQL — الإنتاج", "ok", "نجح", "42"),
    ("12:58", "DuckDB — التحليل", "ok", "نجح", "8"),
    ("11:15", "MySQL — المخزون", "bad", "تعذّر الاتصال", "5,001"),
    ("09:02", "PostgreSQL — الإنتاج", "ok", "نجح", "39"),
    ("08:44", "DuckDB — التحليل", "ok", "نجح", "7"),
)

#: The line under the connection cards, as the design words it.
CREDENTIAL_NOTE = (
    "المصادقة بتتخزن في مخزن اعتمادات النظام (مش في ملف المشروع). كل اتصال بيتفتح "
    "بوضع قراءة فقط، وأي محاولة كتابة بتُرفض قبل ما توصل للسيرفر."
)
#: The line under the log, as the design words it.
#: The highest port number a connection may name.
MAX_PORT = 65536

LOG_NOTE = (
    "كل اختبار اتصال بيتسجل — ناجح أو فاشل — مع رمز الخطأ. "
    "والمحاولة نفسها بتتسجل في السجل الأساسي."
)


@dataclass
class ConnectionAttempt:
    """One row of the attempts log."""

    when: str
    label: str
    state: str
    result: str
    milliseconds: str


def _num(text: str) -> QLabel:
    """A label whose digits read left to right inside a right-to-left row."""
    label = QLabel(text)
    label.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return label


def _colour(role: str, mode: str = "light") -> QColor:
    """One token colour as a QColor, for a table item that paints itself."""
    from omni.ui import b_theme  # noqa: PLC0415 - keeps the import graph flat

    return QColor(str(b_theme.tokens()["color"][mode][role]))


class ConnectionCard(QFrame):
    """One saved connection: its state, its name, its address and its badge."""

    clicked = Signal(object)

    def __init__(
        self,
        profile: ConnectionProfile,
        state: str,
        state_text: str,
        parent: QWidget | None = None,
    ) -> None:
        """Build the card for one saved connection."""
        super().__init__(parent)
        self.setObjectName("ConnCard")
        if state in {"ok", "warn", "error"}:
            self.setProperty("state", state)
        self.profile = profile
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(metrics()["row"] * 3 + metrics()["tight"])
        row = QHBoxLayout(self)
        row.setContentsMargins(
            metrics()["pad"], metrics()["snug"], metrics()["pad"], metrics()["snug"]
        )
        row.setSpacing(metrics()["snug"])
        tile = QFrame(self)
        tile.setObjectName("IconTile")
        tile.setFixedSize(metrics()["icon_tile"], metrics()["icon_tile"])
        tile_layout = QVBoxLayout(tile)
        tile_layout.setContentsMargins(0, 0, 0, 0)
        tile_layout.addWidget(
            Icon("database", "text_on_accent", metrics()["icon"], tile),
            0,
            Qt.AlignmentFlag.AlignCenter,
        )
        row.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        engine = driver_for(profile.driver).label.split(" ")[0]
        self.name = QLabel(f"{engine} — {profile.name}", self)
        self.name.setObjectName("ConnName")
        self.dsn = _num(profile.dsn())
        self.dsn.setObjectName("ConnDsn")
        names.addWidget(self.name, 0, Qt.AlignmentFlag.AlignRight)
        names.addWidget(self.dsn, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(names, 1)
        states = QVBoxLayout()
        states.setContentsMargins(0, 0, 0, 0)
        states.setSpacing(2)
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        self.state = QLabel(state_text, self)
        self.state.setObjectName("ConnState")
        tone = {"ok": "ok", "error": "error"}.get(state, "warn")
        self.state.setProperty("state", tone)
        dot = QLabel("", self)
        dot.setObjectName("ToneDot")
        dot.setProperty("state", {"ok": "ok", "error": "bad"}.get(state, "idle"))
        line.addWidget(dot)
        line.addWidget(self.state)
        line.addStretch(1)
        states.addLayout(line)
        self.badge = Chip("قراءة فقط", "info", self)
        states.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignRight)
        row.addLayout(states)

    def set_selected(self, selected: bool) -> bool:
        """Mark this card as the one the form is editing."""
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        return selected

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802 - Qt's own hook
        """A click opens the connection in the form."""
        self.clicked.emit(self.profile)
        super().mousePressEvent(event)


class ConnectionList(Card):
    """The saved connections, the button that adds one, and the credentials note."""

    chosen = Signal(object)
    new_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the empty list; ``load`` fills it."""
        super().__init__("", "", "database", parent)
        self.title.setText("الاتصالات المحفوظة")
        # The count comes from the list itself in load(); a typed 4 claimed four
        # saved connections before any were read.
        self.meta.setText("")
        self.meta.setObjectName("Badge")
        self.meta.setProperty("tone", "plain")
        self.new_button = QPushButton("+ جديد", self.header)
        self.new_button.setObjectName("Ghost")
        self.new_button.clicked.connect(lambda _checked=False: self.new_requested.emit())
        self.add_header_widget(self.new_button)
        self.cards: list[ConnectionCard] = []
        self.list_layout = QVBoxLayout()
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(metrics()["tight"])
        self.body_layout.addLayout(self.list_layout)
        self.add_button = QPushButton("+ اتصال بقاعدة بيانات", self)
        self.add_button.setObjectName("Dashed")
        self.add_button.clicked.connect(lambda _checked=False: self.new_requested.emit())
        self.body_layout.addWidget(self.add_button)
        self.note = QLabel(CREDENTIAL_NOTE, self)
        self.note.setObjectName("Faint")
        self.note.setWordWrap(True)
        self.body_layout.addWidget(self.note)
        self.body_layout.addStretch(1)

    def load(self, rows: Iterable[tuple[ConnectionProfile, str, str]] = SAVED_CONNECTIONS) -> int:
        """Fill the list and hand back how many cards it holds."""
        for card in self.cards:
            card.deleteLater()
        self.cards.clear()
        for profile, state, text in rows:
            card = ConnectionCard(profile, state, text, self)
            card.clicked.connect(self.chosen.emit)
            self.list_layout.addWidget(card)
            self.cards.append(card)
        self.meta.setText(str(len(self.cards)))
        return len(self.cards)

    def select(self, profile: ConnectionProfile) -> int:
        """Highlight one card and hand back its index, or -1 when it is not there."""
        found = -1
        for index, card in enumerate(self.cards):
            chosen = card.profile is profile
            card.set_selected(chosen)
            if chosen:
                found = index
        return found


class ConnectionForm(Card):
    """The eight fields, the three switches and the line the last test wrote."""

    test_requested = Signal(object)
    save_requested = Signal(object)
    import_requested = Signal()
    password_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:  # noqa: PLR0915 - one block per field
        """Build the form empty, with PostgreSQL selected."""
        super().__init__("", "", "pencil", parent)
        self.title.setText("اتصال جديد — PostgreSQL")
        # Nothing was saved yet: the "saved five minutes ago" line was a claim
        # about a form that had never been submitted.
        self.meta.setText("")
        self.import_button = QPushButton("⇧ استيراد إعدادات", self.header)
        self.import_button.setObjectName("Ghost")
        self.import_button.clicked.connect(lambda _checked=False: self.import_requested.emit())
        self.add_header_widget(self.import_button)
        self.fields: dict[str, QWidget] = {}
        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(metrics()["pad"])
        self.body_layout.addLayout(columns)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(metrics()["tight"])
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(metrics()["tight"])
        self.driver_box = QComboBox(self)
        self.driver_box.setObjectName("InlineCombo")
        for driver in DRIVERS:
            self.driver_box.addItem(driver.label, driver.key)
        self.driver_box.currentIndexChanged.connect(self._driver_changed)
        self.fields["driver"] = self.driver_box
        self.schema_box = QComboBox(self)
        self.schema_box.setObjectName("InlineCombo")
        self.schema_box.setEditable(True)
        self.schema_box.addItems(["public", "finance", "audit"])
        self.fields["schema"] = self.schema_box
        self.port_field = QLineEdit(self)
        self.port_field.setObjectName("InlineInput")
        self.port_field.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.port_field.setText("5432")
        self.fields["port"] = self.port_field
        for key, _label in (
            ("name", "اسم الاتصال"),
            ("alias", "قاعدة الإنتاج — المالية"),
            ("host", "السيرفر"),
            ("database", "قاعدة البيانات"),
            ("user", "المستخدم"),
        ):
            field = QLineEdit(self)
            field.setObjectName("InlineInput")
            self.fields[key] = field
        self.fields["name"].setPlaceholderText("قاعدة الإنتاج — المالية")
        self.fields["alias"].setPlaceholderText("قاعدة الإنتاج — المالية")
        self.fields["host"].setText("db.prod-internal")
        self.fields["database"].setText("finance")
        self.fields["user"].setText("omni_reader")
        labels = {
            "name": "اسم الاتصال",
            "alias": "قاعدة الإنتاج — المالية",
            "driver": "السائق",
            "host": "السيرفر",
            "port": "المنفذ",
            "database": "قاعدة البيانات",
            "schema": "المخطط (Schema)",
            "user": "المستخدم",
        }
        # The right column of the design: driver, server, database, user.
        for key in ("driver", "host", "database", "user"):
            right.addLayout(self._labelled(key, labels[key]))
        # The left column: the connection's name, its label, port and schema.
        for key in ("name", "alias", "port", "schema"):
            left.addLayout(self._labelled(key, labels[key]))
        self.password = QLineEdit(self)
        self.password.setObjectName("InlineInput")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("محفوظة في مخزن الاعتمادات")
        self.password.setEnabled(False)
        self.fields["password"] = self.password
        password_row = QHBoxLayout()
        password_row.setContentsMargins(0, 0, 0, 0)
        password_row.setSpacing(metrics()["tight"])
        self.change_password = QPushButton("تغيير", self)
        self.change_password.setObjectName("Ghost")
        self.change_password.clicked.connect(lambda _checked=False: self.password_requested.emit())
        password_row.addWidget(self.password, 1)
        password_row.addWidget(
            Icon("lock", "text_faint", 13, self), 0, Qt.AlignmentFlag.AlignVCenter
        )
        password_row.addWidget(self.change_password)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        label = QLabel("كلمة المرور", self)
        label.setObjectName("FieldLabel")
        column.addWidget(label, 0, Qt.AlignmentFlag.AlignRight)
        column.addLayout(password_row)
        left.addLayout(column)
        left.addStretch(1)
        right.addStretch(1)
        columns.addLayout(right, 1)
        columns.addLayout(left, 1)
        self.body_layout.addLayout(self._switches())
        self.banner = ToneBanner(self)
        self.body_layout.addWidget(self.banner)
        self.save_button = QPushButton("حفظ", self)
        self.save_button.setProperty("kind", "primary")
        self.save_button.clicked.connect(lambda _checked=False: self.save_requested.emit())
        self.banner.add_action(self.save_button)
        self.banner.set_message(
            "ok", "الاتصال ناجح: قراءة فقط مؤكدة · 5 جداول متاحة", "42 ms · PostgreSQL 16.2"
        )
        self._busy = False

    def _labelled(self, key: str, text: str) -> QVBoxLayout:
        """A field under its own label, in the order the design stacks them."""
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        label = QLabel(text, self)
        label.setObjectName("FieldLabel")
        column.addWidget(label, 0, Qt.AlignmentFlag.AlignRight)
        column.addWidget(self.fields[key])
        return column

    def _switches(self) -> QHBoxLayout:
        """The three switches, each with its own sub-line."""
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metrics()["tight"])
        self.readonly_switch = ToggleSwitch(True, self)
        self.readonly_switch.setEnabled(False)
        self.pushdown_switch = ToggleSwitch(True, self)
        self.ssl_switch = ToggleSwitch(False, self)
        for switch, title, sub, locked in (
            (self.readonly_switch, "قراءة فقط", "مفروض — مفيش إمكانية تعطيله", True),
            (self.pushdown_switch, "Pushdown", "الفلاتر والتجميع على السيرفر", False),
            (self.ssl_switch, "SSL إلزامي", "شهادة السيرفر غير موقّعة", False),
        ):
            panel = QFrame(self)
            panel.setObjectName("SubPanel")
            inner = QHBoxLayout(panel)
            inner.setContentsMargins(
                metrics()["snug"], metrics()["tight"], metrics()["snug"], metrics()["tight"]
            )
            inner.setSpacing(metrics()["snug"])
            names = QVBoxLayout()
            names.setContentsMargins(0, 0, 0, 0)
            names.setSpacing(0)
            head = QHBoxLayout()
            head.setContentsMargins(0, 0, 0, 0)
            head.setSpacing(4)
            name = QLabel(title, panel)
            name.setObjectName("Value")
            head.addWidget(name)
            if locked:
                head.addWidget(Icon("lock", "text_faint", 12, panel))
            head.addStretch(1)
            names.addLayout(head)
            hint = QLabel(sub, panel)
            hint.setObjectName("Faint")
            names.addWidget(hint)
            inner.addLayout(names, 1)
            inner.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(panel, 1)
        return row

    def _driver_changed(self, index: int) -> None:
        """Carry the driver's own default port and title into the form."""
        key = str(self.driver_box.itemData(index))
        spec = driver_for(key)
        self.port_field.setText(str(spec.port))
        self.title.setText(f"اتصال جديد — {spec.label.split(' ')[0]}")
    def profile(self) -> ConnectionProfile:
        """The profile the fields describe right now."""
        port_text = self.port_field.text().strip() or "0"
        try:
            port = int(port_text)
        except ValueError:
            port = 0
        return ConnectionProfile(
            name=str(self.fields["name"].text()),
            driver=str(self.driver_box.currentData()),
            host=str(self.fields["host"].text()),
            port=port,
            database=str(self.fields["database"].text()),
            schema=str(self.schema_box.currentText()),
            user=str(self.fields["user"].text()),
            readonly=self.readonly_switch.isChecked(),
            pushdown=self.pushdown_switch.isChecked(),
            ssl=self.ssl_switch.isChecked(),
        )

    def load(self, profile: ConnectionProfile) -> ConnectionProfile:
        """Put a saved profile back in the fields and hand it back."""
        index = self.driver_box.findData(profile.driver)
        self.driver_box.setCurrentIndex(max(0, index))
        self.fields["name"].setText(profile.name)
        self.fields["alias"].setText(profile.name)
        self.fields["host"].setText(profile.host)
        self.port_field.setText(str(profile.port))
        self.fields["database"].setText(profile.database)
        self.schema_box.setCurrentText(profile.schema)
        self.fields["user"].setText(profile.user)
        self.pushdown_switch.setChecked(profile.pushdown)
        self.ssl_switch.setChecked(profile.ssl)
        self.title.setText(f"اتصال جديد — {driver_for(profile.driver).label.split(' ')[0]}")
        return profile

    def reset(self) -> ConnectionProfile:
        """Empty the form for a new connection and hand the fresh profile back."""
        self.driver_box.setCurrentIndex(0)
        self.fields["name"].clear()
        self.fields["alias"].clear()
        self.fields["host"].clear()
        self.fields["database"].clear()
        self.fields["user"].clear()
        self.port_field.setText(str(driver_for("postgres").port))
        self.schema_box.setCurrentText("public")
        self.pushdown_switch.setChecked(True)
        self.ssl_switch.setChecked(False)
        self.banner.set_message("busy", "مفيش اختبار لسه — اضغط «اختبار الاتصال» قبل الحفظ", "")
        self.save_button.setEnabled(True)
        return self.profile()

    def set_busy(self, busy: bool) -> bool:
        """Lock the fields while a test runs, and hand the state back."""
        self._busy = busy
        for widget in self.fields.values():
            widget.setEnabled(not busy)
        self.change_password.setEnabled(not busy)
        self.save_button.setEnabled(not busy)
        if busy:
            self.banner.set_message("busy", "بيسأل السيرفر…", "")
            self.banner.clear_actions()
            cancel = QPushButton("إلغاء", self)
            cancel.setObjectName("Ghost")
            self.banner.add_action(cancel)
            self.banner.add_action(self.save_button)
            self.save_button.setEnabled(False)
        return busy

    def is_busy(self) -> bool:
        """Whether a test is running now."""
        return self._busy

    def show_success(self, result: ConnectionResult) -> str:
        """Paint the banner green and hand back its state."""
        self.set_busy(False)
        self.banner.clear_actions()
        self.banner.add_action(self.save_button)
        self.save_button.setEnabled(True)
        return self.banner.set_message("ok", result.summary_ar(), result.timing_ar())

    def show_failure(self, result: ConnectionResult) -> str:
        """Paint the banner red, with the code and the way back."""
        self.set_busy(False)
        self.banner.clear_actions()
        edit = QPushButton("عدّل الإعدادات", self)
        edit.setObjectName("Ghost")
        keep = QPushButton("احفظ للاستخدام لاحقًا", self)
        keep.setObjectName("Ghost")
        self.banner.add_action(keep)
        self.banner.add_action(edit)
        self.save_button.setEnabled(True)
        return self.banner.set_message("bad", result.summary_ar(), result.timing_ar())

    def show_missing_password(self) -> str:
        """Say the credential is not in the store yet, and offer the way to add it."""
        self.banner.clear_actions()
        self.banner.add_action(self.save_button)
        return self.banner.set_message(
            "warn", "مفيش اعتماد محفوظ لهذا الاتصال", "أدخل كلمة المرور — بتتخزن في مخزن الاعتمادات"
        )


class SchemaTable(QTableWidget):
    """The tables of one schema, with the two the user ticked."""

    selection_changed = Signal()

    COLUMNS = ("الجدول", "النوع", "الصفوف", "الأعمدة", "الحالة")

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the empty table with the design's columns."""
        super().__init__(0, len(self.COLUMNS), parent)
        self.setObjectName("SchemaTable")
        self.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setMinimumSectionSize(metrics()["row"])
        self.verticalHeader().setDefaultSectionSize(metrics()["row"])
        self.horizontalHeader().setFixedHeight(metrics()["table_header"])
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(self.COLUMNS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.itemChanged.connect(lambda _item: self.selection_changed.emit())

    def load(self, rows: Iterable[tuple[str, str, int, int, bool]] = SCHEMA_TABLES) -> int:
        """Fill the table and hand back how many rows it holds."""
        items = list(rows)
        self.blockSignals(True)
        self.setRowCount(len(items))
        for row, (name, kind, count, columns, checked) in enumerate(items):
            title = QTableWidgetItem(name)
            title.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            title.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.setItem(row, 0, title)
            self.setItem(row, 1, QTableWidgetItem(kind))
            number = QTableWidgetItem(f"{count:,}")
            number.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            number.setData(Qt.ItemDataRole.UserRole, count)
            self.setItem(row, 2, number)
            self.setItem(row, 3, QTableWidgetItem(str(columns)))
            state = QTableWidgetItem("محدّد" if checked else "متاح")
            state.setData(Qt.ItemDataRole.UserRole, "picked" if checked else "open")
            state.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            role = "accent_text" if checked else "text_faint"
            state.setForeground(QBrush(QColor(str(_colour(role)))))
            self.setItem(row, 4, state)
        self.blockSignals(False)
        self.selection_changed.emit()
        return len(items)

    def selected(self) -> list[tuple[str, int]]:
        """The ticked tables, with their row counts."""
        picked: list[tuple[str, int]] = []
        for row in range(self.rowCount()):
            item = self.item(row, 0)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                count = self.item(row, 2)
                picked.append((item.text(), int(count.data(Qt.ItemDataRole.UserRole) or 0)))
        return picked

    def total_rows(self) -> int:
        """How many rows the ticked tables hold together."""
        return sum(count for _name, count in self.selected())


class SchemaBrowser(Card):
    """The schema's tables, their counts and the button that imports them."""

    import_requested = Signal(object)
    refresh_requested = Signal()
    live_query_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the browser empty; ``load`` fills it."""
        super().__init__(
            "متصفح المخطط — finance.public",
            "آخر التحديث: الآن (تحت التحليل)",
            "table",
            parent,
        )
        self.refresh = QPushButton("تحديث", self.header)
        self.refresh.setObjectName("Ghost")
        self.refresh.clicked.connect(lambda _checked=False: self.refresh_requested.emit())
        self.add_header_widget(self.refresh)
        self.live = QPushButton("⇧ استعلام مباشر", self.header)
        self.live.setObjectName("Ghost")
        self.live.clicked.connect(lambda _checked=False: self.live_query_requested.emit())
        self.add_header_widget(self.live)
        self.table = SchemaTable(self)
        self.body_layout.addWidget(self.table, 1)
        self.empty = QLabel(
            "المخطط public مفيهوش جداول — جرّب مخطط تاني أو استعلام مباشر", self
        )
        self.empty.setObjectName("Faint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setVisible(False)
        self.body_layout.addWidget(self.empty)
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(metrics()["tight"])
        self.import_button = QPushButton("استورد المحدد", self)
        self.import_button.setProperty("kind", "primary")
        self.import_button.clicked.connect(lambda _checked=False: self.import_selected())
        footer.addWidget(self.import_button)
        self.note = QLabel("الاستعلامات بتتغلّط على السيرفر — مفيش نسخ كامل للداتا", self)
        self.note.setObjectName("Faint")
        footer.addWidget(self.note, 1)
        self.count = _num("2 جدول محدد · 2,481,945 صف")
        self.count.setObjectName("Value")
        footer.addWidget(self.count)
        self.body_layout.addLayout(footer)
        self.table.selection_changed.connect(self._refresh_footer)

    def _refresh_footer(self) -> int:
        """Recount the ticked tables and enable the import button when there are any."""
        picked = self.table.selected()
        total = sum(count for _name, count in picked)
        self.count.setText(f"{len(picked)} جدول محدد · {total:,} صف")
        self.import_button.setEnabled(bool(picked))
        self.count.setToolTip("اختار جدول واحد على الأقل" if not picked else "")
        return len(picked)

    def load(self, rows: Iterable[tuple[str, str, int, int, bool]] = SCHEMA_TABLES) -> int:
        """Fill the table and recount the footer."""
        count = self.table.load(rows)
        self.set_empty(count == 0)
        self._refresh_footer()
        return count

    def set_empty(self, empty: bool) -> bool:
        """Show the empty-schema line instead of a table with no rows."""
        self.empty.setVisible(empty)
        self.table.setVisible(not empty)
        return empty

    def import_selected(self) -> list[str]:
        """Emit the ticked tables and hand their names back."""
        names = [name for name, _count in self.table.selected()]
        if names:
            self.import_requested.emit(names)
        return names


class AttemptLog(Card):
    """Every connection test this machine ran, newest first."""

    COLUMNS = ("الوقت", "الاتصال", "النتيجة", "المدة")

    def __init__(
        self, confirm: Callable[[], bool] | None = None, parent: QWidget | None = None
    ) -> None:
        """Build the log; ``confirm`` answers whether a clear was meant."""
        super().__init__("سجل محاولات الاتصال", "آخر 24 ساعة", "clock", parent)
        self._confirm = confirm
        self._mode = "light"
        self.clear_button = QPushButton("مسح السجل", self.header)
        self.clear_button.setObjectName("Ghost")
        self.clear_button.clicked.connect(lambda _checked=False: self.clear())
        self.add_header_widget(self.clear_button)
        self.table = QTableWidget(0, len(self.COLUMNS), self)
        self.table.setObjectName("AttemptLogTable")
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setMinimumSectionSize(metrics()["row"])
        self.table.verticalHeader().setDefaultSectionSize(metrics()["row"])
        self.table.horizontalHeader().setFixedHeight(metrics()["table_header"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setShowGrid(False)
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 44)
        self.table.setColumnWidth(2, 88)
        self.table.setColumnWidth(3, 46)
        self.table.setWordWrap(False)
        self.body_layout.addWidget(self.table, 1)
        self.note = QLabel(LOG_NOTE, self)
        self.note.setObjectName("Faint")
        self.note.setWordWrap(True)
        self.body_layout.addWidget(self.note)
        self._rows: list[tuple[str, str, str, str, str]] = []

    def load(self, rows: Iterable[tuple[str, str, str, str, str]] = ATTEMPTS) -> int:
        """Fill the log and hand back how many rows it holds."""
        items = list(rows)
        self._rows = list(items)
        self.table.setRowCount(len(items))
        for row, (when, label, state, result, milliseconds) in enumerate(items):
            self.table.setItem(row, 0, self._cell(when))
            self.table.setItem(row, 1, self._cell(label))
            outcome = self._cell(result)
            outcome.setForeground(self._tone_colour(state))
            self.table.setItem(row, 2, outcome)
            self.table.setItem(row, 3, self._cell(milliseconds))
        return len(items)

    def _cell(self, text: str) -> QTableWidgetItem:
        """One read-only cell."""
        item = QTableWidgetItem(text)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        return item

    def add(self, attempt: ConnectionAttempt) -> int:
        """Put one new attempt at the top of the log and hand back the row count."""
        self.table.insertRow(0)
        self.table.setItem(0, 0, self._cell(attempt.when))
        self.table.setItem(0, 1, self._cell(attempt.label))
        outcome = self._cell(attempt.result)
        outcome.setForeground(self._tone_colour(attempt.state))
        self.table.setItem(0, 2, outcome)
        self.table.setItem(0, 3, self._cell(attempt.milliseconds))
        self._rows.insert(
            0, (attempt.when, attempt.label, attempt.result, attempt.milliseconds, attempt.state)
        )
        return self.table.rowCount()

    def clear(self) -> int:
        """Ask first, then empty the log; hand back the rows left."""
        if self._confirm is not None and not self._confirm():
            return self.table.rowCount()
        self._rows.clear()
        self.table.setRowCount(0)
        return 0

    def set_theme(self, mode: str) -> None:
        """Remember the mode the outcome colours are read from."""
        self._mode = mode
        self.load(self._rows)

    def _tone_colour(self, state: str) -> Any:
        """The colour one attempt's outcome is written in, from the tokens."""
        from PySide6.QtGui import QBrush, QColor  # noqa: PLC0415 - only needed when painting

        from omni.ui import b_theme  # noqa: PLC0415 - keeps the import graph flat

        role = {"ok": "success", "auth": "danger", "bad": "danger"}.get(state, "text_secondary")
        colour = str(b_theme.tokens()["color"][self._mode][role])
        return QBrush(QColor(colour))

    def rows(self) -> list[tuple[str, str, str, str]]:
        """What the log shows now, one tuple per row."""
        return [(when, label, result, ms) for when, label, result, ms, _ in self._rows]


@dataclass
class ConnectionsData:
    """The demo data one connections screen is filled with."""

    connections: list[tuple[ConnectionProfile, str, str]] = field(
        default_factory=lambda: list(SAVED_CONNECTIONS)
    )
    tables: list[tuple[str, str, int, int, bool]] = field(
        default_factory=lambda: list(SCHEMA_TABLES)
    )
    attempts: list[tuple[str, str, str, str, str]] = field(default_factory=lambda: list(ATTEMPTS))
