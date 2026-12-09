"""The database form on the import screen: real clicks, a fake driver, a real secret store."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_drivers import FakeDriver, FakeError, FakeServer
from omni.ui.shell.db_connect import DbConnectPanel
from omni.ui.shell.import_screen import ImportScreen
from test_connectors_engines import transaction_table

pytestmark = pytest.mark.usefixtures("qapp")
ENGINES = ["postgres", "mysql", "sqlserver", "oracle"]


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def _panel(tmp_path: Path, engine: str, driver: FakeDriver | None = None) -> DbConnectPanel:
    server = FakeServer(
        engine=engine, tables=[transaction_table(engine)], permission_denied=engine == "sqlserver"
    )
    panel = DbConnectPanel(secrets_dir=tmp_path, driver=driver or FakeDriver(engine, server=server))
    panel.engine_box.setCurrentIndex(panel.engine_box.findData(engine))
    panel.fields["host"].setText("db.example")
    panel.fields["database"].setText("ORCL" if engine == "oracle" else "shop")
    panel.fields["user"].setText("reader")
    if engine == "oracle":
        panel.fields["schema"].setText("SHOP")
    return panel


@pytest.mark.parametrize("engine", ENGINES)
def test_clicking_test_connection_connects_and_lists_the_tables(
    tmp_path: Path, engine: str
) -> None:
    """The button is pressed, a connection is made, the tables fill the list."""
    panel = _panel(tmp_path, engine)
    panel.password.setText("hunter2-secret")
    panel.test_button.click()
    assert panel.last_result is not None
    assert panel.last_result.ok is True
    assert "تمام" in panel.result.text()
    assert panel.tables.count() == 2
    assert panel.tables.itemText(1) == "transactions"


def test_the_password_goes_to_the_secret_store_and_nowhere_else(tmp_path: Path) -> None:
    """The field is cleared, and no file holds the password in clear text."""
    panel = _panel(tmp_path, "postgres")
    panel.password.setText("hunter2-secret")
    panel.test_button.click()
    assert panel.password.text() == ""
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"hunter2-secret" not in path.read_bytes()
    assert "hunter2-secret" not in panel.result.text()
    assert panel.store().get(panel.profile().secret_slot()) == "hunter2-secret"


def test_a_failed_connection_says_why_in_the_panel_without_the_password(tmp_path: Path) -> None:
    """The driver's refusal is shown, with the password scrubbed."""

    class Refusing(FakeDriver):
        def connect(self, *_args: object, **_kwargs: object) -> object:
            raise FakeError("FATAL: password=hunter2-secret rejected")

    panel = _panel(tmp_path, "postgres", driver=Refusing("postgres"))
    panel.password.setText("hunter2-secret")
    panel.test_button.click()
    assert panel.last_result.ok is False
    assert "فشل الاتصال" in panel.result.text()
    assert "hunter2-secret" not in panel.result.text()


def test_sql_server_shows_the_read_only_warning_when_the_server_accepts_writes(
    tmp_path: Path,
) -> None:
    """A login that can write gets a visible warning next to the green result."""
    server = FakeServer(
        engine="sqlserver", tables=[transaction_table("sqlserver")], read_only=False
    )
    panel = _panel(tmp_path, "sqlserver", driver=FakeDriver("sqlserver", server=server))
    panel.test_button.click()
    assert "db_datareader" in panel.result.text()


def test_the_import_screen_button_opens_the_form() -> None:
    """«من قاعدة بيانات» shows the panel, and pressing it again hides it."""
    screen = ImportScreen()
    screen.show()
    assert not screen.db_panel.isVisible()
    screen.db_button.click()
    assert screen.db_panel.isVisible()
    screen.db_button.click()
    assert not screen.db_panel.isVisible()
    screen.close()
