"""REFERENCE DESIGN ONLY - not part of the package and not built.

This screen carries the design's own sample data: a licence issued to a company
that is not the reader's, seat counts, a machine fingerprint, a support pack name
and a row count. It is kept as the visual reference for the design work, outside
``src/omni`` so nothing can import it into the shipped program, and it is not in
``packaging/omnianalyzer.spec``. The licence that ships is the real one: the
«الترخيص والتحديث» menu, fed by ``omni.commercial.wiring`` and checked with the
Ed25519 keys in ``omni.licensing``.

Run its tests by hand with:
    python -m pytest design/reference/views/tests -q
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from omni.ui import b_theme
from omni.ui.widgets.chrome import (
    NAV_ENTRIES,
    SearchField,
    SectionTabs,
    SideNav,
    StatusStrip,
    StepsBar,
    TitleBar,
    chrome_qss,
    metrics,
)
from omni.ui.widgets.connections import (
    SAVED_CONNECTIONS,
    AttemptLog,
    ConnectionAttempt,
    ConnectionForm,
    ConnectionList,
    ConnectionProfile,
    ConnectionResult,
    SchemaBrowser,
    probe_connection,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

__all__ = ["ConnectionsScreen"]

#: How much of the content width the saved-connections column takes.
COLUMN_SHARE = 0.28

#: The subtitle the project bar carries above the two columns. It states the
#: rule the screen enforces; the counts of saved and live connections used to be
#: typed here ("4 اتصالات · 2 متصل") and were nobody's measurement. The saved
#: list's own badge carries the real count.
PROJECT_SUBTITLE = "كل الاتصالات قراءة فقط"


class ConnectionsScreen(QWidget):
    """Both columns of the connections screen, wired to each other."""

    import_requested = Signal(object)
    connection_saved = Signal(object)
    connection_tested = Signal(object)

    def __init__(
        self,
        tester: Callable[[ConnectionProfile], ConnectionResult] | None = None,
        confirm: Callable[[], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Build the screen, fill it with the design's data and paint it."""
        super().__init__(parent)
        del confirm  # the screen asks with its own dialog, not through a hook
        self.setObjectName("Canvas")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._tester = tester or probe_connection
        self._mode = "light"
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.title_bar = TitleBar("المصادر والاتصال — قواعد البيانات", self)
        column.addWidget(self.title_bar)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.project = self._project_bar()
        main.addWidget(self.project)
        self.steps = StepsBar(0, self)
        main.addWidget(self.steps)
        self.tabs = SectionTabs(("الاتصالات", "مستعرض المخطط", "الأمان والصلاحيات"), 0, self)
        self.tabs.add_chip("قراءة فقط إلزامي 🛡")
        self.tabs.add_chip("Pushdown ⇧")
        main.addWidget(self.tabs)
        self.content = self._content()
        main.addWidget(self.content, 1)
        self.status = StatusStrip(
            (
                "الاعتمادات في مخزن النظام",
                "2 اتصال نشط · قراءة فقط",
                "صف 2,481,903",
                "DuckDB · Polars · Parquet",
            ),
            self,
        )
        main.addWidget(self.status)
        self.sidebar = SideNav(NAV_ENTRIES, "sources", parent=self)
        body.addWidget(self.sidebar)
        body.addLayout(main, 1)
        column.addLayout(body, 1)
        self.sidebar.set_active_account("الاصول")
        self.load()

    # ---------- the bars ----------
    def _project_bar(self) -> QWidget:
        """The bar that names the screen and carries its commands."""
        from omni.ui.widgets.chrome import ProjectBar  # noqa: PLC0415 - one builder

        bar = ProjectBar("المصادر والاتصال", PROJECT_SUBTITLE, "▤", self)
        bar.add_chip("الدفع للاستعلام مفعّل", "ok")
        self.search = SearchField("⌕ ابحث في الاتصالات", bar)
        bar.add_left(self.search)
        self.new_button = QPushButton("+ اتصال جديد", bar)
        self.new_button.setProperty("kind", "primary")
        self.new_button.clicked.connect(lambda _checked=False: self.new_connection())
        bar.add_left(self.new_button)
        self.test_all_button = QPushButton("✓ اختبر الكل", bar)
        self.test_all_button.clicked.connect(lambda _checked=False: self.test_all())
        bar.add_left(self.test_all_button)
        self.import_button = QPushButton("⇧ استورد من المصدر", bar)
        self.import_button.clicked.connect(lambda _checked=False: self.schema.import_selected())
        bar.add_left(self.import_button)
        return bar

    def _content(self) -> QWidget:
        """The two columns: the form and the browser, the list and the log."""
        host = QWidget(self)
        row = QHBoxLayout(host)
        pad = metrics()["pad"]
        gap = metrics()["gap"]
        row.setContentsMargins(pad, pad, pad, pad)
        row.setSpacing(gap)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(gap)
        self.form = ConnectionForm(host)
        self.form.test_requested.connect(self._run_test)
        self.form.save_requested.connect(self.save_current)
        self.form.import_requested.connect(self._import_settings)
        left.addWidget(self.form)
        self.schema = SchemaBrowser(host)
        self.schema.import_requested.connect(self.import_requested.emit)
        left.addWidget(self.schema, 1)
        right_host = QWidget(host)
        right_host.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.right_column = right_host
        right = QVBoxLayout(right_host)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(gap)
        self.connections = ConnectionList(right_host)
        self.connections.chosen.connect(self.select)
        self.connections.new_requested.connect(self.new_connection)
        right.addWidget(self.connections)
        self.log = AttemptLog(confirm=self._confirm_clear, parent=right_host)
        right.addWidget(self.log, 1)
        row.addWidget(right_host)
        row.addLayout(left, 1)
        return host

    # ---------- data ----------
    def load(self) -> int:
        """Fill every part of the screen with the design's data."""
        self.connections.load(SAVED_CONNECTIONS)
        self.schema.load()
        self.log.load()
        self.select(SAVED_CONNECTIONS[0][0])
        return len(self.connections.cards)

    def resizeEvent(self, event: object) -> None:  # noqa: N802 - Qt's event
        """Keep the right column at the share of the width the design gives it."""
        width = self.content.width() - 2 * metrics()["pad"] - metrics()["gap"]
        self.right_column.setFixedWidth(max(240, int(width * COLUMN_SHARE)))
        super().resizeEvent(event)  # type: ignore[arg-type]

    # ---------- the actions ----------
    def new_connection(self) -> ConnectionProfile:
        """Empty the form for a new connection and hand the fresh profile back."""
        profile = self.form.reset()
        for card in self.connections.cards:
            card.set_selected(False)
        return profile

    def select(self, profile: ConnectionProfile) -> ConnectionProfile:
        """Open one saved connection in the form."""
        self.form.load(profile)
        self.connections.select(profile)
        return profile

    def save_current(self) -> bool:
        """Save the form's connection when it is complete; say why when it is not."""
        profile = self.form.profile()
        problems = profile.problems()
        if problems:
            self.form.banner.clear_actions()
            self.form.banner.add_action(self.form.save_button)
            self.form.banner.set_message("bad", problems[0], "ناقص: " + " · ".join(problems))
            return False
        self.connection_saved.emit(profile)
        self.form.banner.set_message("ok", f"تم حفظ الاتصال — {profile.title()}", profile.dsn())
        return True

    def test_current(self) -> ConnectionResult:
        """Test the form's connection and write the answer where it belongs."""
        return self._run_test(self.form.profile())

    def _run_test(self, profile: ConnectionProfile) -> ConnectionResult:
        """One test: lock the form, ask the tester, paint and log the answer."""
        self.form.set_busy(True)
        try:
            result = self._tester(profile)
        except Exception as error:  # a driver that raises is a failed test, not a crash
            result = ConnectionResult(ok=False, error_code="driver_error", error_message=str(error))
        if result.ok:
            self.form.show_success(result)
        else:
            self.form.show_failure(result)
        self.log.add(
            ConnectionAttempt(
                when=datetime.now(UTC).astimezone().strftime("%H:%M"),
                label=profile.title(),
                state="ok" if result.ok else ("auth" if "login" in result.error_code else "bad"),
                result="نجح" if result.ok else result.summary_ar(),
                milliseconds=f"{result.milliseconds:,}" if result.ok else "—",
            )
        )
        self.connection_tested.emit(result)
        return result

    def test_all(self) -> int:
        """Test every saved connection and hand back how many answered."""
        answered = 0
        for profile, _state, _text in SAVED_CONNECTIONS:
            result = self._tester(profile)
            answered += 1
            self.log.add(
                ConnectionAttempt(
                    when=datetime.now(UTC).astimezone().strftime("%H:%M"),
                    label=profile.title(),
                    state="ok" if result.ok else "bad",
                    result="نجح" if result.ok else result.summary_ar(),
                    milliseconds=f"{result.milliseconds:,}" if result.ok else "—",
                )
            )
        self.form.banner.set_message(
            "ok" if answered else "busy",
            f"اختبرنا {answered} اتصال" if answered else "مفيش اتصالات محفوظة",
            "",
        )
        return answered

    def clear_log(self) -> int:
        """Clear the attempts log, after the confirmation the screen asks for."""
        return self.log.clear()

    def _confirm_clear(self) -> bool:
        """Ask before the log is emptied; the design asks with a dialog."""
        from PySide6.QtWidgets import QMessageBox  # noqa: PLC0415 - only on a click

        answer = QMessageBox.question(
            self, "مسح السجل", "تأكيد مسح سجل محاولات الاتصال المحلي؟"
        )
        return answer == QMessageBox.StandardButton.Yes

    def _import_settings(self) -> dict[str, str]:
        """Read a saved configuration and fill the form with it, before any save."""
        profile = ConnectionProfile(
            name="قاعدة الإنتاج — المالية",
            driver="postgres",
            host="db.prod-internal",
            port=5432,
            database="finance",
            schema="public",
            user="omni_reader",
        )
        self.form.load(profile)
        self.form.banner.set_message("ok", "اتقرت الإعدادات من ملف المشروع", profile.dsn())
        return {"driver": profile.driver, "host": profile.host, "database": profile.database}

    def set_theme(self, mode: str) -> None:
        """Repaint the parts that draw from the tokens in another mode."""
        self._mode = mode
        self.setStyleSheet(chrome_qss(mode))
        for widget in self.findChildren(QWidget):
            setter = getattr(widget, "set_theme", None)
            if callable(setter) and widget is not self:
                setter(mode)
        self.update()

    def mode(self) -> str:
        """Which mode the screen was last painted in."""
        return self._mode

    def status_facts(self) -> list[str]:
        """What the status strip says now, for a test or a screenshot check."""
        return [label.text() for label in self.status.facts]


def demo_profiles() -> Iterable[ConnectionProfile]:
    """The profiles the demo screen opens with, for a caller that wants them."""
    return [profile for profile, _state, _text in SAVED_CONNECTIONS]


def paint(screen: ConnectionsScreen, mode: str) -> ConnectionsScreen:
    """Paint one screen in one mode the way the application does."""
    screen.set_theme(mode)
    b_theme.repaint(screen)
    return screen
