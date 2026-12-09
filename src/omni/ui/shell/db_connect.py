"""The database connection form: fields, «اختبار الاتصال», and the table list.

The fields come from ``omni.connectors.PROFILE_FIELDS`` so the screen and the
engines cannot drift apart. The password is typed into a masked field, written to
the encrypted secret store at once and cleared from the widget; the profile that
travels on holds only a reference to it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.commercial.state import state_root
from omni.connectors import (
    DEFAULT_PORTS,
    ENGINE_LABELS_AR,
    PROFILE_FIELDS,
    SERVER_ENGINES,
    ConnectionProfile,
    SecretStore,
    check_connection,
    create_connector,
)
from omni.connectors.base import ConnectorError
from omni.connectors.dbapi import scrub
from omni.connectors.profiles import parse_options

TABLES_PLACEHOLDER = "shell.db.tables_after_connect"
FIELD_KEYS = ("host", "port", "database", "user", "schema", "options")
OK_TEXT = "shell.db.connected"
FAILED_TEXT = "shell.db.failed"
PASSWORD_HINT_KEY = "shell.db.need_password"  # noqa: S105


class DbConnectPanel(QWidget):
    """One form for the four server engines, with a test button that really connects."""

    tested = Signal(object)

    def __init__(
        self,
        secrets_dir: Path | None = None,
        driver: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        """Build the form; ``driver`` replaces the real driver module in tests."""
        super().__init__(parent)
        self.setObjectName("dbConnectPanel")
        self._secrets_dir = secrets_dir
        self._driver = driver
        self._store: SecretStore | None = None
        self.last_result: Any = None
        self.engine_box = QComboBox(self)
        self.engine_box.setObjectName("dbEngine")
        self.engine_box.setAccessibleName(t("shell.db.kind"))
        for engine in SERVER_ENGINES:
            self.engine_box.addItem(ENGINE_LABELS_AR.get(engine, engine), engine)
        self.engine_box.currentIndexChanged.connect(self._engine_changed)
        self.fields: dict[str, QLineEdit] = {}
        form = QFormLayout()
        form.addRow(t("shell.db.kind"), self.engine_box)
        specs = {spec.key: spec for spec in PROFILE_FIELDS}
        for key in FIELD_KEYS:
            spec = specs[key]
            edit = QLineEdit(self)
            edit.setObjectName(f"db-{key}")
            edit.setToolTip(spec.hint_ar)
            edit.setAccessibleName(spec.label_ar)
            self.fields[key] = edit
            form.addRow(spec.label_ar, edit)
        self.password = QLineEdit(self)
        self.password.setObjectName("db-password")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setToolTip(specs["password"].hint_ar)
        self.password.setAccessibleName(specs["password"].label_ar)
        form.addRow(specs["password"].label_ar, self.password)
        self.test_button = QPushButton(t("shell.db.test_connection"), self)
        self.test_button.setObjectName("dbTestButton")
        self.test_button.clicked.connect(self.test_connection)
        self.result = QLabel("", self)
        self.result.setObjectName("dbResult")
        self.result.setWordWrap(True)
        self.tables = QComboBox(self)
        self.tables.setObjectName("dbTables")
        self.tables.setAccessibleName(t("shell.db.tables"))
        self.tables.addItem(t(TABLES_PLACEHOLDER))
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.test_button)
        layout.addWidget(self.result)
        layout.addWidget(self.tables)
        self._engine_changed()

    @property
    def engine(self) -> str:
        """The engine key the combo shows."""
        return str(self.engine_box.currentData())

    def _engine_changed(self) -> None:
        port = DEFAULT_PORTS.get(self.engine)
        self.fields["port"].setPlaceholderText(str(port) if port else "")

    def store(self) -> SecretStore:
        """The encrypted store, opened on first use."""
        if self._store is None:
            folder = self._secrets_dir or state_root() / "connections"
            folder.mkdir(parents=True, exist_ok=True)
            self._store = SecretStore.open(folder / "secrets.json", folder / "secrets.key")
        return self._store

    def profile(self) -> ConnectionProfile:
        """The profile the fields describe. It carries no password."""
        port_text = self.fields["port"].text().strip()
        return ConnectionProfile(
            engine=self.engine,
            host=self.fields["host"].text().strip(),
            port=int(port_text) if port_text else None,
            database=self.fields["database"].text().strip(),
            user=self.fields["user"].text().strip(),
            schema=self.fields["schema"].text().strip(),
            options=parse_options(self.fields["options"].text()),
        )

    def test_connection(self) -> Any:
        """Save the password, connect for real, and say what happened in Arabic."""
        try:
            profile = self.profile()
        except (ValueError, ConnectorError) as error:
            return self._show(None, t(FAILED_TEXT, reason=scrub(str(error))))
        typed = self.password.text()
        if typed:
            slot = profile.secret_slot()
            self.store().put(slot, typed)
            profile = profile.with_secret(slot)
            self.password.clear()
        result = check_connection(profile, driver=self._driver, secret_store=self.store())
        if not result.ok:
            return self._show(result, t(FAILED_TEXT, reason=result.error))
        text = t(
            OK_TEXT,
            target=result.target,
            version=result.server_version or t("shell.db.missing"),
            ms=result.elapsed_ms,
        )
        if result.warning:
            text = f"{text}\n{result.warning}"
        self._fill_tables(profile)
        return self._show(result, text)

    def _fill_tables(self, profile: ConnectionProfile) -> None:
        self.tables.clear()
        self.tables.addItem(t(TABLES_PLACEHOLDER))
        try:
            with create_connector(
                profile, driver=self._driver, secret_store=self.store()
            ) as connector:
                for table in connector.tables():
                    self.tables.addItem(table.name)
        except Exception as error:  # the list is a convenience; the test already passed
            self.result.setToolTip(scrub(str(error)))

    def _show(self, result: Any, text: str) -> Any:
        self.last_result = result
        self.result.setText(text)
        self.result.setProperty("tone", "success" if result is not None and result.ok else "error")
        self.tested.emit(result)
        return result
