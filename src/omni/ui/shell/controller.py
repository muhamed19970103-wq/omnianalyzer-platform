"""Assembling the shell around a window it does not own."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from omni.assurance.engine import Severity, summarise
from omni.branding.catalog import t
from omni.commercial.demo import DemoSession
from omni.imports.service import ImportRequest, preview_measurement
from omni.reporting.table_report import VatEvidence, build_from_table, write_report
from omni.reporting.templates import PROFESSIONS
from omni.samples import materialise
from omni.samples.projects import app_data_dir
from omni.trust import Provenance, kind_from_origin
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.components.kpi import Kpi, KpiStrip
from omni.ui.components.labels import text as label_text
from omni.ui.jobs import JobCancelledError, TaskRunner
from omni.ui.project_file import (
    Decision,
    ProjectFile,
    file_sha256,
    load_project,
    reviewer,
    save_project,
    verify_source,
)
from omni.ui.shell.analysis import AnalysisScreen
from omni.ui.shell.assurance_screen import AssuranceScreen
from omni.ui.shell.b_shell import ACCOUNT_GROUPS, NAV_ITEMS, SideNav, StepBar
from omni.ui.shell.bank_screen import BankScreen
from omni.ui.shell.breadcrumbs import Breadcrumbs
from omni.ui.shell.cross_source_screen import CrossSourceScreen
from omni.ui.shell.dashboard import DashboardScreen
from omni.ui.shell.dashboard_export import export_html
from omni.ui.shell.failures import explain
from omni.ui.shell.home import PREVIEW_ROWS as HOME_PREVIEW_ROWS
from omni.ui.shell.home import HomeScreen
from omni.ui.shell.import_screen import ImportScreen
from omni.ui.shell.jobs_center import JobCenter
from omni.ui.shell.month_end_screen import MonthEndScreen
from omni.ui.shell.notifications import NotificationCenter
from omni.ui.shell.palette import CommandPalette
from omni.ui.shell.review_screen import ReviewScreen
from omni.ui.shell.reviewers_screen import ReviewersScreen
from omni.ui.shell.ribbon import Ribbon
from omni.ui.shell.search import GlobalSearch, Hit
from omni.ui.shell.templates_gallery import TemplateGallery
from omni.ui.shell.tour import GuidedTour
from omni.ui.shell.trust import ProvenancePopover
from omni.ui.widgets.chrome import ProjectBar
from omni.viz.aggregate import identifier
from omni.viz.models import MarkType

#: مطابقة ض.ق.م بتقارن تلات مصادر بالظبط.
_VAT_SOURCES = ("ledger", "filed", "invoices")


__all__ = ["Shell"]


#: Under this many seconds the elapsed figure keeps two decimals: "0.0" reads as unmeasured.
TENTH_DECIMAL_BELOW_S = 10.0


def ask_dashboard_format(parent: Any) -> str | None:
    """اسأل عن صيغة اللوحة. PowerPoint معروض ومعلَّم إنه لسه، مش مخفي."""
    html_word = t("shell.dashboard_export.html")
    pptx_word = t("shell.dashboard_export.pptx") + " — " + t("shell.dashboard_export.pptx_soon")
    dialog = QInputDialog(parent)
    dialog.setWindowTitle(t("shell.controller.dashboard_title"))
    dialog.setLabelText(t("shell.controller.dashboard_pick"))
    dialog.setComboBoxItems([html_word, pptx_word])
    dialog.setComboBoxEditable(False)
    dialog.setOkButtonText(t("shell.controller.dashboard_ok"))
    dialog.setCancelButtonText(t("shell.controller.dashboard_cancel"))
    if not dialog.exec():
        return None
    chosen = str(dialog.textValue())
    if chosen == html_word:
        return chosen
    return None


def ask_template(parent: Any, titles: list[str]) -> str | None:
    """اسأل عن نوع التقرير في قايمة، وزراراتها عربي زي باقي الشاشة."""
    dialog = QInputDialog(parent)
    dialog.setWindowTitle(t("shell.controller.report_title"))
    dialog.setLabelText(t("shell.controller.report_pick"))
    dialog.setComboBoxItems(titles)
    dialog.setComboBoxEditable(False)
    dialog.setOkButtonText(t("shell.controller.report_ok"))
    dialog.setCancelButtonText(t("shell.controller.report_cancel"))
    if not dialog.exec():
        return None
    return str(dialog.textValue())


class Shell(QObject):
    """Home tab, command palette, search, breadcrumbs, jobs and notices.

    ``install`` only adds things to the window it is given: a tab, a toolbar,
    two docks and one shortcut. It changes no existing widget and no
    signature, so a window without a shell behaves exactly as before.
    """

    #: The saved project's data file changed since the save: the reader chooses.
    changed_source = Signal(str)

    def __init__(
        self,
        window: QMainWindow,
        dataset_label: str,
        *,
        theme_name: str = "light",
        templates: list[dict[str, Any]] | None = None,
        previewer: Any = None,
        samples: list[dict[str, Any]] | None = None,
    ) -> None:
        """Remember the window and the project it shows."""
        super().__init__(window)
        self.window = window
        self.dataset_label = dataset_label
        self.theme_name = theme_name
        self.templates_payload = list(templates or [])
        self.previewer = previewer
        self.samples = list(samples or [])
        self.home: HomeScreen | None = None
        self.search: GlobalSearch | None = None
        self.breadcrumbs: Breadcrumbs | None = None
        self.jobs: JobCenter | None = None
        self.notifications: NotificationCenter | None = None
        self.palette: CommandPalette | None = None
        self.templates: TemplateGallery | None = None
        self.import_screen: ImportScreen | None = None
        self.tour: GuidedTour | None = None
        self.provenance: ProvenancePopover | None = None
        self.toolbar: QToolBar | None = None
        self.notifications_dock: QDockWidget | None = None
        self.home_index: int = -1
        self.demo: DemoSession | None = None
        self._project_path: Path | None = None
        self._pending_project: ProjectFile | None = None
        self.demo_banner: Badge | None = None
        self.screens: dict[str, Any] = {}
        self.loader: TaskRunner | None = None
        self.load_state: dict[str, Any] = {}

    def install(self) -> Shell:  # noqa: PLR0915 - one method builds the whole shell
        """Add the shell's parts to the window and wire them to each other."""
        self.home = HomeScreen(self.dataset_label, self.theme_name, self.window, self.samples)
        self.breadcrumbs = Breadcrumbs(self.theme_name, self.window)
        self.search = GlobalSearch(self.search_hits, self.theme_name, self.window)
        self.jobs = JobCenter(self.theme_name, self.window)
        self.notifications = NotificationCenter(self.theme_name, self.window)

        tabs = getattr(self.window, "tabs", None)
        if tabs is not None:
            self.home_index = tabs.insertTab(0, self.home, t("shell.common.home"))
            tabs.setCurrentIndex(self.home_index)
            self.import_screen = ImportScreen(
                self.previewer,
                self.theme_name,
                self.window,
                measurement_previewer=self._measurement_preview,
            )
            self.import_screen.import_requested.connect(self._on_import_requested)
            tabs.insertTab(1, self.import_screen, t("shell.common.import"))
            if self.templates_payload:
                self.templates = TemplateGallery(
                    self.templates_payload, self.theme_name, self.window
                )
                self.templates.template_chosen.connect(self.apply_template)
                tabs.insertTab(1, self.templates, t("shell.common.templates"))

        self.dashboard = DashboardScreen(self._grid_model(), self.theme_name, self.window)
        # The analysis screen answers a different question from the dashboard: what
        # the open table holds, column by column, with its anomalies and ranking. It
        # used to be the dashboard under another name, which is the defect this
        # screen and its own tab exist to end.
        self.analysis = AnalysisScreen(None, self.theme_name, self.window)
        # The review tab was a dock with a list and no record of why anything was
        # decided. It is now its own screen: a queue from the data itself, a reason
        # required for every decision, and a log of what was decided and why.
        self.review_screen = ReviewScreen(None, self.theme_name, self.window)
        # «الفحص والضمان» runs the assurance engine over the open table; it was a
        # nav entry with no screen behind it.
        self.assurance = AssuranceScreen(self.theme_name, self.window)
        # كشف البنك: المكتبة كانت مكتوبة ومسجّلة ومحدش بيوصلها. التاب ده هو الطريق.
        self.bank = BankScreen(self.theme_name, self.window)
        # «مقارنة المصادر» كانت محرك جاهز ومش موصول: نفس الرقم من إكسل ومن PDF،
        # والفرق بينهم صف بسطر.
        self.cross_source = CrossSourceScreen(self.theme_name, self.window)
        # «الخبراء المعتمدون»: قائمة الخبراء اللي بتتطبع على تسجيل الحزمة،
        # بتتقرا وتتعدّل من هنا مش من ملف على القرص.
        self.reviewers = ReviewersScreen(theme_name=self.theme_name, parent=self.window)
        # «الإهلاك» كان دالة في المكتبة ومش موصولة بأي شاشة: سجل الأصول بيتقرأ
        # من الملف، والفروق بتتعرض للمحاسب بدل ما يعيد الحساب بإيده.
        self.month_end = MonthEndScreen(self.theme_name, self.window)
        # بطاقات الأرقام فوق بتعدّ نتائج الضمان، فلازم تتحدّث بعد كل فحص.
        self.assurance.scan_finished.connect(lambda _count: self.update_kpis())
        # The dock's list and the screen show one queue: a decision on the screen
        # takes the item out of the dock too, so nothing is queued twice.
        drop = getattr(self.window, "drop_review_item", None)
        if drop is not None:
            self.review_screen.decision_made.connect(drop)
        if tabs is not None:
            tabs.addTab(self.dashboard, t("shell.tabs.dashboards"))
            tabs.addTab(self.analysis, t("shell.nav.analysis"))
            tabs.addTab(self.review_screen, t("shell.nav.review"))
            tabs.addTab(self.assurance, t("shell.assurance.title"))
            tabs.addTab(self.bank, t("shell.bank.title"))
            tabs.addTab(self.cross_source, t("shell.cross_source.title"))
            tabs.addTab(self.reviewers, t("shell.reviewers.title"))
            tabs.addTab(self.month_end, t("shell.month_end.title"))
            # «اللوحات» opens the dashboard that reads the open table. The
            # design mock's own screen (views.dashboards.DashboardsScreen) is
            # not in this strip: it carried four figures written into the code,
            # and a reader takes a figure on that screen for their own books.
            # It comes back when it draws from the engine, not before.
            tabs.currentChanged.connect(self._apply_focus_mode)

        self.side_nav = SideNav(self.window)
        self.side_nav.set_account_rows(self._account_rows())
        self.side_nav.account_filter.connect(self.side_nav.filter_accounts)
        self.side_nav.navigate.connect(self.navigate_side)
        # Its own toolbar rather than a dock: a dock in the right area gets
        # tabified behind the jobs and provenance panels, and the design's side
        # bar is always visible at the edge.
        nav_bar = QToolBar(t("shell.controller.sidebar_toolbar"), self.window)
        nav_bar.setObjectName("sideNavBar")
        nav_bar.setMovable(False)
        nav_bar.setOrientation(Qt.Orientation.Vertical)
        nav_bar.addWidget(self.side_nav)
        self.window.addToolBar(Qt.ToolBarArea.RightToolBarArea, nav_bar)
        self.side_nav_bar = nav_bar

        self.steps = StepBar(self.window)
        step_row = QToolBar(t("shell.controller.steps_toolbar"), self.window)
        step_row.setObjectName("stepBarRow")
        step_row.setMovable(False)
        step_row.addWidget(self.steps)
        self.window.addToolBar(Qt.ToolBarArea.TopToolBarArea, step_row)
        self.step_row = step_row

        # The KPI strip belongs to the shell, not to the home screen: the design
        # carries it on every screen, and a strip that disappears with the tab
        # leaves the screens below it looking bare. It is the component
        # library's strip, so its cards, spacing and type come from the design.
        self.kpi = KpiStrip([], self.theme_name, self.window)
        # The home screen still builds its own strip for its own layout; the
        # shell shows the one strip, so the second one stays out of sight.
        home_strip = getattr(self.home, "kpi", None)
        if home_strip is not None:
            home_strip.setVisible(False)

        # شريط المشروع من التصميم: كان مبنيًا من Phase 13B وعمره ما اتضاف لنافذة،
        # فالقارئ كان شايف عنوان وبريد كرامب ومفيش مشروع. بيتحط في صفّه الخاص فوق
        # شريط العنوان عشان ما يزاحمش البريد كرامب على نفس السطر.
        self.project_bar = ProjectBar(
            self.dataset_label, t("shell.project.ready"), "project", self.window
        )
        self.project_bar.setObjectName("ProjectBar")
        project_row = QToolBar(t("shell.controller.project_toolbar"), self.window)
        project_row.setObjectName("projectBarRow")
        project_row.setMovable(False)
        project_row.addWidget(self.project_bar)
        self.window.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.window.addToolBar(Qt.ToolBarArea.TopToolBarArea, project_row)
        self.project_row = project_row

        self.toolbar = QToolBar(t("shell.controller.shell_title"), self.window)
        self.toolbar.setObjectName("shellBar")
        self.toolbar.setMovable(False)
        self.toolbar.addWidget(self.breadcrumbs)
        # The search box belongs on the command row: alone on the bar below the
        # breadcrumbs it looked like a field floating in the middle of the page.
        command_bar = self.window.findChild(QToolBar, "commandBar")
        self.command_bar = command_bar
        if command_bar is not None:
            command_bar.addSeparator()
            command_bar.addWidget(self.search)
        else:
            self.toolbar.addSeparator()
            self.toolbar.addWidget(self.search)
        # Its own row: sharing one row with the command bar squeezed both
        # toolbars until the left-hand items were cut off mid-word.
        self.window.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)
        self.window.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)

        tour_action = QAction(t("shell.common.tour"), self.window)
        tour_action.setShortcut(QKeySequence("F1"))
        tour_action.triggered.connect(self.start_tour)
        self.window.addAction(tour_action)

        next_tab = QAction(t("shell.common.next_tab"), self.window)
        next_tab.setShortcut(QKeySequence("Ctrl+Tab"))
        next_tab.triggered.connect(lambda: self.cycle_tab(1))
        self.window.addAction(next_tab)
        previous_tab = QAction(t("shell.common.previous_tab"), self.window)
        previous_tab.setShortcut(QKeySequence("Ctrl+Shift+Tab"))
        previous_tab.triggered.connect(lambda: self.cycle_tab(-1))
        self.window.addAction(previous_tab)

        palette_action = QAction(t("shell.common.command_palette"), self.window)
        palette_action.setShortcut(QKeySequence("Ctrl+K"))
        palette_action.triggered.connect(self.open_palette)
        self.window.addAction(palette_action)

        # Both right-hand panels are asked for, not shown at start: open, they
        # took 600 of the window's 1440 pixels and squeezed every screen into a
        # narrow column with the empty area beside it.
        self.jobs_dock = self._add_dock(
            t("shell.common.jobs_center"), self.jobs, Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.jobs_dock.setVisible(False)
        self._add_left_column()
        self.provenance = ProvenancePopover(self.theme_name, self.window)
        self.provenance_dock = self._add_dock(
            t("shell.common.source_of_number"),
            self.provenance,
            Qt.DockWidgetArea.RightDockWidgetArea,
        )
        self.provenance_dock.setVisible(False)

        self.provenance.heading.setVisible(False)
        self.update_kpis()
        provenance_action = QAction(t("shell.common.source_of_number"), self.window)
        provenance_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        provenance_action.triggered.connect(
            lambda: self.show_provenance(self.provenance_for_selection())
        )
        self.window.addAction(provenance_action)

        self.ribbon = self._install_ribbon()
        self._add_data_card_tools()
        # رقم واحد للصفوف: بطاقة «الصفوف المحمّلة» بتتبع الفلتر زي شريط الحالة
        # وزي سطر المدى، وإلا بيفضل على ١٤٨ والفلتر شايل ١٩.
        filter_row = getattr(getattr(self.window, "grid", None), "filter_row", None)
        if filter_row is not None:
            filter_row.filter_changed.connect(lambda *_: self.update_kpis())
        if tabs is not None:
            # The ribbon carries the tabs now, and two strips of tabs on one
            # screen printed the same words twice. The tabs themselves stay: the
            # screens are still there and the ribbon reaches every one of them.
            tabs.tabBar().setVisible(False)
        self.home.action_chosen.connect(self._on_home_action)
        self.home.sample_chosen.connect(self._on_sample_chosen)
        self.breadcrumbs.segment_clicked.connect(self._on_segment)
        self.search.hit_chosen.connect(self._on_hit)
        self.refresh_breadcrumbs()
        # One row of notifications should not own half the column: capped, the
        # panel stops at its content and the queue below it is reachable.
        return self

    def _install_ribbon(self) -> Ribbon:  # noqa: PLR0915 - one method builds the strip
        """The design's top strip: five tabs, each with its own row of commands.

        Every button carries a key, and ``_on_ribbon_command`` answers it with an
        operation the window already has. A key with nothing behind it would put
        a button on the screen that does nothing when it is pressed.
        """
        ribbon = Ribbon(self.window)
        for key, title in (
            ("home", t("shell.nav.home")),
            ("data", t("shell.nav.data_short")),
            ("analysis", t("shell.nav.analysis")),
            ("review", t("shell.nav.review")),
            ("reports", t("shell.nav.report")),
        ):
            ribbon.add_page(key, title)

        screens = ribbon.add_group("home", t("shell.ribbon.screens"))
        screens.add_button("home_screen", t("shell.nav.home"), t("shell.ribbon.screens_tip"))
        screens.add_button(
            "templates_screen", t("shell.common.templates"), t("shell.ribbon.templates_tip")
        )
        screens.add_button("import_screen", t("shell.steps.import"), t("shell.ribbon.import_tip"))
        project = ribbon.add_group("home", t("shell.common.project"))
        project.add_button("import", t("shell.import.title"), t("shell.ribbon.import_file_tip"))
        project.add_button("refresh", t("shell.ribbon.refresh"), t("shell.ribbon.refresh_tip"))
        project.add_button("last_row", t("shell.ribbon.last_row"), t("shell.ribbon.last_row_tip"))
        view = ribbon.add_group("home", t("shell.ribbon.view"))
        view.add_button("theme", t("shell.ribbon.theme"), t("shell.ribbon.theme_tip"))
        view.add_button("copy", t("shell.ribbon.copy_cell"), t("shell.ribbon.copy_cell_tip"))
        view.add_button("search", t("shell.ribbon.search"), t("shell.ribbon.search_tip"))

        table = ribbon.add_group("data", t("shell.ribbon.table"))
        table.add_button("filter", t("shell.ribbon.filter"), t("shell.ribbon.filter_tip"))
        table.add_button("pin", t("shell.ribbon.pin"), t("shell.ribbon.pin_tip"))
        table.add_button(
            "clear_filters", t("shell.ribbon.clear_filters"), t("shell.ribbon.clear_filters_tip")
        )
        table.add_button(
            "export", t("shell.ribbon.export_excel"), t("shell.ribbon.export_excel_tip")
        )
        table.add_button(
            "export_report",
            t("shell.ribbon.export_report"),
            t("shell.ribbon.export_report_tip"),
        )
        table.add_button(
            "cross_source",
            t("shell.ribbon.cross_source"),
            t("shell.ribbon.cross_source_tip"),
        )
        table.add_button(
            "dashboard_export",
            t("shell.ribbon.dashboard_export"),
            t("shell.ribbon.dashboard_export_tip"),
        )
        move = ribbon.add_group("data", t("shell.ribbon.move"))
        move.add_button("top", t("shell.ribbon.first_row"), t("shell.ribbon.first_row_tip"))
        move.add_button("bottom", t("shell.ribbon.last_row"), t("shell.ribbon.bottom_tip"))

        views = ribbon.add_group("analysis", t("shell.ribbon.views"))
        views.add_button("dashboard", t("shell.ribbon.dashboard"), t("shell.ribbon.dashboard_tip"))
        views.add_button("design", t("shell.ribbon.design"), t("shell.ribbon.design_tip"))
        views.add_button("pipeline", t("shell.ribbon.pipeline"), t("shell.ribbon.pipeline_tip"))

        queue = ribbon.add_group("review", t("shell.nav.review"))
        queue.add_button(
            "review_queue", t("shell.common.review_queue"), t("shell.ribbon.review_queue_tip")
        )
        queue.add_button("accept", t("shell.ribbon.accept"), t("shell.ribbon.accept_tip"))
        queue.add_button("reject", t("shell.ribbon.reject"), t("shell.ribbon.reject_tip"))

        source = ribbon.add_group("reports", t("shell.ribbon.source"))
        source.add_button(
            "provenance", t("shell.common.source_of_number"), t("shell.ribbon.provenance_tip")
        )
        source.add_button("notices", t("shell.common.notifications"), t("shell.ribbon.notices_tip"))

        ribbon.command.connect(self._on_ribbon_command)
        ribbon.page_changed.connect(self._on_ribbon_page)
        for button in ribbon.buttons().values():
            button.clicked.connect(lambda _checked=False, key=button.key: ribbon.command.emit(key))
        # The ribbon sits above the screens and runs the whole width. A toolbar
        # would shrink it to the width of its own buttons, so it takes the top of
        # the central column instead, and the screens keep their place below it.
        holder = QWidget(self.window)
        holder.setObjectName("ribbonHolder")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(ribbon, 0)
        self._lift_kpi_into_shell(holder, column)
        central = self.window.centralWidget()
        if central is not None:
            column.addWidget(central, 1)
        self.window.setCentralWidget(holder)
        self.ribbon_holder = holder
        return ribbon

    def _lift_kpi_into_shell(self, holder: Any, column: Any) -> None:
        """Move the KPI strip out of the home screen and above every tab."""
        kpi = getattr(self, "kpi", None)
        if kpi is None:
            return
        owner = kpi.parentWidget()
        if owner is not None and owner.layout() is not None:
            owner.layout().removeWidget(kpi)
        kpi.setParent(holder)
        column.addWidget(kpi, 0)

    def _focus_widgets(self) -> list[Any]:
        """The chrome the dashboards screen replaces with its own bars.

        The steps bar stays: the design keeps it on every screen, so the
        dashboards screen shows it too. The list is built once, because a tab
        change should not walk the widget tree.
        """
        cached = getattr(self, "_focus_cache", None)
        if cached is not None:
            return cast("list[Any]", cached)
        widgets: list[Any] = [self.ribbon, self.toolbar]
        if self.command_bar is not None:
            widgets.append(self.command_bar)
        widgets.extend(self.window.findChildren(QDockWidget))
        widgets.append(self.window.menuBar())
        status = self.window.findChild(QStatusBar)
        if status is not None:
            widgets.append(status)
        self._focus_cache = widgets
        return widgets

    def _apply_focus_mode(self, index: int) -> None:
        """Let the dashboards screen own the window: its four bars and one status bar.

        The old chrome comes back on every other screen, so no command is lost:
        the dashboards project bar keeps a menu of the same commands.
        """
        tabs = getattr(self.window, "tabs", None)
        if tabs is None:
            return
        current = tabs.widget(index)
        # The lit nav entry follows the tab in front, whether or not the dashboards
        # screen exists: standing on the review tab with «الرئيسية» lit says the
        # wrong screen is open.
        for key, screen in self._nav_screens().items():
            if screen is current:
                self.side_nav.select(key)
                break
        else:
            # «الجداول والتحليل» is one destination with two halves: the table
            # and the analysis of it. The entry opens the table, and standing on
            # the analysis keeps that entry lit rather than leaving none lit.
            if current is getattr(self, "analysis", None):
                self.side_nav.select("data")
        # The queue panel in the left column and the review screen show the same
        # items. Only one of them is on screen at a time, or every cell is listed
        # twice; the panel steps aside while its own screen is in front.
        self.update_kpis()
        wanted = current is not getattr(self, "review_screen", None)
        for part in (getattr(self, "review_panel", None), getattr(self, "review_heading", None)):
            if part is not None:
                part.setVisible(wanted)
        dashboards = getattr(self, "dashboards", None)
        if dashboards is None:
            return
        focused = current is dashboards
        chrome = [widget for widget in self._focus_widgets() if widget is not None]
        if focused:
            # Remember which chrome the user actually had open: coming back must
            # restore that, not open every dock in the window. A dock the design
            # keeps closed (the source viewer) was being reopened here and took a
            # third of the height from every screen.
            self._chrome_before_focus: dict[Any, Any] | None = {
                widget: widget.isVisible() for widget in chrome
            }
            for widget in chrome:
                widget.setVisible(False)
            return
        before = getattr(self, "_chrome_before_focus", None)
        if before is None:
            return
        for widget in chrome:
            widget.setVisible(before.get(widget, widget.isVisible()))
        self._chrome_before_focus = None

    def _nav_screens(self) -> dict[str, Any]:
        """Which nav key each screen answers to, for the lit nav entry."""
        window = cast(Any, self.window)
        # The keys are the side nav's own (see NAV_ITEMS): «الجداول والتحليل» is
        # where the analysis screen belongs, and «الفحص والضمان» is where the
        # review queue belongs.
        screens: dict[str, Any] = {
            "home": getattr(self, "home", None),
            # «اللوحات» answers with the table's dashboard, the one screen that
            # computes its cards from the data. The design mock is not wired and
            # does not stand in for it.
            "dashboards": getattr(self, "dashboard", None),
            # «الجداول والتحليل» opens the table itself; the analysis screen is
            # the next tab along, so both are one click away. The grid now sits
            # inside the design card, so the card is what the tab holds.
            "data": getattr(window, "data_card", None) or getattr(window, "grid", None),
            "import": getattr(self, "import_screen", None),
            "quality": getattr(self, "assurance", None),
            "reviewers": getattr(self, "reviewers", None),
        }
        return {key: screen for key, screen in screens.items() if screen is not None}

    def _add_data_card_tools(self) -> int:
        """أدوات رأس كارت الجدول، مربوطة بنفس أوامر الشريط.

        الكتالوج بيحط في رأس كارت الجدول بحثًا وأعمدة وفلترًا وتثبيتًا وتصديرًا؛
        الأزرار دي بتنده نفس الأوامر اللي في الشريط، فمفيش زرار بلا وظيفة.
        """
        card = getattr(self.window, "data_card", None)
        if card is None:
            return 0
        grid = getattr(self.window, "grid", None)
        # كتالوج الكروت بيسمّي خمس أدوات في رأس كارت الجدول: بحث، أعمدة، فلتر،
        # تثبيت، Excel. «بحث» بيوصل لمربع البحث في المتصفح، و«فلتر» لصف الفلتر.
        tools: list[tuple[str, Any]] = [
            (t("shell.ribbon.search"), lambda: self._on_ribbon_command("search")),
            (label_text("components.filter.columns"), None),
            (t("shell.ribbon.filter"), lambda: self._on_ribbon_command("filter")),
            (t("shell.ribbon.pin"), lambda: self._on_ribbon_command("pin")),
            (t("shell.ribbon.export_excel"), lambda: self._on_ribbon_command("export")),
        ]
        added = 0
        for text, handler in tools:
            button = Button(text, kind="ghost", size="sm", parent=card)
            if handler is None:
                menu = QMenu(button)
                if grid is not None:
                    table_model = grid._table_model
                    for index in range(table_model.columnCount()):
                        name = str(table_model.headerData(index, Qt.Orientation.Horizontal) or "")
                        action = menu.addAction(name)
                        action.setCheckable(True)
                        action.setChecked(True)
                        action.toggled.connect(
                            lambda checked, column=index, target=grid: target.setColumnHidden(
                                column, not checked
                            )
                        )
                button.setMenu(menu)
            else:
                button.clicked.connect(lambda _checked=False, run=handler: run())
            card.add_header_widget(button)
            added += 1
        return added

    def _on_ribbon_command(self, key: str) -> Any:
        """Answer one ribbon key with the operation it stands for."""
        window = cast(Any, self.window)
        grid = getattr(window, "grid", None)
        actions: dict[str, Any] = {
            "import": self.choose_file,
            "refresh": window.refresh_data,
            "last_row": window.go_to_last_row,
            "theme": window.toggle_theme,
            "copy": window.copy_cell,
            "search": window.focus_catalog_filter,
            "filter": lambda: self._focus_filter(grid),
            "pin": lambda: grid.toggle_pinned() if grid is not None else 0,
            "clear_filters": lambda: grid.clear_filters() if grid is not None else 0,
            "top": lambda: grid.scrollToTop() if grid is not None else None,
            "bottom": window.go_to_last_row,
            "dashboard": lambda: self.show_tab(getattr(self, "dashboard", None)),
            "design": lambda: self.show_tab(getattr(window, "designer_scroll", None)),
            "pipeline": lambda: self.show_tab(getattr(window, "pipeline", None)),
            "review_queue": self._show_left_column,
            "accept": window.accept_review_item,
            "reject": window.reject_review_item,
            "provenance": lambda: self.show_provenance(self.provenance_for_selection()),
            "notices": self._show_left_column,
            "export": self.export_table,
            "export_report": self.export_report,
            "dashboard_export": self.export_dashboard,
            "cross_source": self.open_cross_source,
            "home_screen": lambda: self.show_tab(self.home),
            "templates_screen": lambda: self.show_tab(getattr(self, "templates", None)),
            "import_screen": lambda: self.show_tab(getattr(self, "import_screen", None)),
        }
        action = actions.get(key)
        if action is None:
            return None
        return action()

    def cycle_tab(self, step: int) -> int:
        """Move to the next or previous screen with the keyboard, and say where."""
        tabs = getattr(self.window, "tabs", None)
        if tabs is None or tabs.count() == 0:
            return -1
        index = (tabs.currentIndex() + step) % tabs.count()
        tabs.setCurrentIndex(index)
        return int(index)

    def register_screen(self, key: str, widget: Any) -> None:
        """Name a screen the ribbon's tab of that key opens.

        The ribbon is the window's one strip of tabs, so a screen that arrives
        later (a report pack, an audit) joins it by registering here instead of
        the window growing a second tab strip.
        """
        if widget is not None:
            self.screens[key] = widget

    def _on_ribbon_page(self, key: str) -> None:
        """Bring the screen that belongs to a ribbon tab to the front.

        The ribbon is the one strip of tabs on the window, so choosing a tab has
        to do what choosing a tab has always done: show that screen.
        """
        window = cast(Any, self.window)
        screens = {
            "home": self.home,
            "data": getattr(window, "data_card", None) or getattr(window, "grid", None),
            "analysis": getattr(self, "analysis", None),
            # The reports tab opens the report templates, or the report designer
            # when no template was supplied, until a report pack registers
            # itself under the same key; a tab that shows nothing is the defect
            # this map exists to prevent.
            "reports": getattr(self, "templates", None) or getattr(window, "designer_scroll", None),
        }
        if key == "review":
            self._show_left_column()
            screen = getattr(self, "review_screen", None)
            if screen is not None and self.show_tab(screen):
                return
            self._raise_review_dock()
            return
        screen = self.screens.get(key) or screens.get(key)
        if screen is None and key == "data":
            # No table is open yet, so the data tab had nothing to show and the
            # click looked dead; the import screen is where a reader starts.
            screen = getattr(self, "import_screen", None)
        if screen is None and key == "reports":
            # A window with no report templates and no designer still answers the
            # tab: it opens the findings column, which is where a report's own
            # numbers are read until a report pack registers itself here.
            self._show_left_column()
            return
        if screen is not None:
            self.show_tab(screen)

    def _raise_review_dock(self) -> None:
        """Bring the review queue in front, even when it is already open."""
        dock = getattr(self, "review_dock", None) or getattr(self, "notices_dock", None)
        if dock is None:
            return
        dock.show()
        dock.raise_()
        dock.setFocus()

    def export_table(self, writer: str = "xlsxwriter") -> Path | None:
        """Write the table as it stands to an .xlsx, and say where it went.

        The file is the rows the reader can see, filters and all, written by the
        streaming writer. With no file chosen, nothing is written.
        """
        window = cast(Any, self.window)
        grid = getattr(window, "grid", None)
        if grid is None:
            return None
        label = str(getattr(window, "_dataset_label", "") or t("shell.controller.dataset_fallback"))
        suggested = str(Path.home() / f"{label}.xlsx")
        chosen, _selected = QFileDialog.getSaveFileName(
            self.window, t("shell.controller.export_title"), suggested, "Excel (*.xlsx)"
        )
        if not chosen:
            return None
        target = Path(chosen)
        if target.suffix.lower() != ".xlsx":
            target = target.with_suffix(".xlsx")
        result = grid.model().export(target, writer=writer)
        rows = int(result.get("rows", 0))
        window.statusBar().showMessage(
            t("shell.controller.exported", rows=f"{rows:,}", name=target.name)
        )
        self.notify(t("shell.controller.exported", rows=f"{rows:,}", name=target.name), "success")
        return target

    def open_cross_source(self) -> None:
        """افتح شاشة مقارنة المصادر."""
        screen = getattr(self, "cross_source", None)
        tabs = getattr(self.window, "tabs", None)
        model = self._grid_model()
        if screen is not None and model is not None:
            # الشاشة بتقرأ من نفس العرض اللي على الشاشة دلوقتي، مش من نسخة قديمة.
            screen.set_connection(model.connection, model.source)
        if screen is not None and tabs is not None:
            tabs.setCurrentWidget(screen)

    def _report_findings(self) -> list[Any]:
        """نتائج الفحص اللي اتشغّل على الجدول، لو الشاشة شغّلت فحص."""
        screen = getattr(self, "assurance", None)
        if screen is None or not getattr(screen, "has_run", lambda: False)():
            return []
        return list(screen.findings())

    def _report_vat(self) -> VatEvidence | None:
        """نتيجة مطابقة ض.ق.م لو الشاشة طلّعتها، وإلا مفيش قسم خالص."""
        screen = getattr(self, "assurance", None)
        if screen is None:
            return None
        result = getattr(screen, "vat_result", None)
        if result is None:
            result = getattr(screen, "_vat_result", None)
        sources = getattr(screen, "_vat_sources", None)
        if result is None or sources is None or len(sources) != len(_VAT_SOURCES):
            return None
        views = cast("tuple[str, str, str]", tuple(str(item.view) for item in sources))
        return VatEvidence(result=result, views=views)

    def export_report(self) -> Path | None:
        """صدّر تقرير من الجدول المفتوح: القالب اللي يتختار، وورد أو HTML.

        PDF مش هنا بقصد: بيحتاج LibreOffice متسطّب على الجهاز، وده مش مقيس على
        ويندوز، ومحمد مش هيشوف زرار بيفشل عنده.
        """
        window = cast(Any, self.window)
        grid = getattr(window, "grid", None)
        if grid is None:
            return None
        model = grid.model()
        titles = [template.title_ar for template in PROFESSIONS]
        chosen = ask_template(self.window, titles)
        if not chosen:
            return None
        template = PROFESSIONS[titles.index(chosen)]
        label = str(getattr(window, "_dataset_label", "") or t("shell.controller.dataset_fallback"))
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d")
        suggested = str(Path.home() / f"{label} - {template.title_ar} - {stamp}.docx")
        chosen_path, _selected = QFileDialog.getSaveFileName(
            self.window,
            t("shell.controller.report_save"),
            suggested,
            t("shell.controller.report_filters"),
        )
        if not chosen_path:
            return None
        target = Path(chosen_path)
        if target.suffix.lower() not in {".docx", ".html", ".htm"}:
            target = target.with_suffix(".docx")
        try:
            built = build_from_table(
                model.connection,
                model.source,
                template=template,
                out=target,
                findings=self._report_findings(),
                vat=self._report_vat(),
            )
            written = write_report(built.report, target)
        except Exception as error:
            self.notify(t("shell.controller.report_failed", reason=str(error)), "danger")
            return None
        window.statusBar().showMessage(t("shell.controller.report_exported", name=written.name))
        self.notify(t("shell.controller.report_exported", name=written.name), "success")
        return written

    def export_dashboard(self) -> Path | None:
        """صدّر اللوحة كملف HTML واحد من نفس أرقام الشاشة.

        الصيغة بتتسأل الأول زي نوع التقرير. PowerPoint لسه مش مطروح: بيتعرض في
        القايمة ومعلَّم إنه لسه، عشان محدش يدوّر عليه ويستنتج إنه اتنسى.
        """
        window = cast(Any, self.window)
        screen = getattr(self, "dashboard", None)
        if screen is None:
            return None
        chosen = ask_dashboard_format(self.window)
        if not chosen:
            return None
        label = str(getattr(window, "_dataset_label", "") or t("shell.controller.dataset_fallback"))
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d")
        suggested = str(Path.home() / f"{label} - {stamp}.html")
        chosen_path, _selected = QFileDialog.getSaveFileName(
            self.window,
            t("shell.controller.dashboard_save"),
            suggested,
            t("shell.controller.dashboard_filters"),
        )
        if not chosen_path:
            return None
        target = Path(chosen_path).with_suffix(".html")
        try:
            written = export_html(screen, target)
        except Exception as error:
            self.notify(t("shell.controller.dashboard_failed", reason=str(error)), "danger")
            return None
        window.statusBar().showMessage(t("shell.controller.dashboard_saved", name=written.name))
        self.notify(t("shell.controller.dashboard_saved", name=written.name), "success")
        return written

    def _focus_filter(self, grid: Any) -> bool:
        """Put the cursor in the first column's filter field."""
        if grid is None:
            return False
        fields = list(grid.filter_row.fields().values())
        if not fields:
            return False
        fields[0].setFocus()
        return True

    def _show_left_column(self) -> bool:
        """Bring the notifications and review column to the front."""
        dock = getattr(self, "notifications_dock", None)
        if dock is None:
            return False
        dock.setVisible(True)
        dock.raise_()
        return True

    def _add_left_column(self) -> None:
        """The two left panels in one dock, one directly under the other.

        Tabbed, they shared a single slot: whichever one showed, the other's half
        of the column stayed blank. Stacked, the notifications take the height of
        their own words and the review queue sits right beneath them, with the
        leftover space below both instead of between them.
        """
        notifications = self.notifications
        if notifications is None:
            return
        panel = QWidget(self.window)
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        notifications.hide_heading()
        column.addWidget(notifications, 0)
        review_dock = self.window.findChild(QDockWidget, "reviewDock")
        if review_dock is not None:
            review_body = review_dock.widget()
            if review_body is not None:
                heading = QLabel(t("shell.common.review_queue"), panel)
                heading.setObjectName("cardTitle")
                column.addWidget(heading, 0)
                column.addWidget(review_body, 0)
                # Kept so the shell can hide the queue while its own screen is open.
                self.review_panel = review_body
                self.review_heading = heading
            self.window.removeDockWidget(review_dock)
            review_dock.deleteLater()
        column.addStretch(1)
        dock = QDockWidget(t("shell.common.notifications"), self.window)
        dock.setObjectName(f"shellDock-{notifications.objectName()}")
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        dock.setWidget(panel)
        self.window.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        # The notices column opens from its own command: standing open it took a
        # sixth of the window from every screen, every hour of the day.
        dock.setVisible(False)
        self.notifications_dock = dock

    def _add_dock(self, title: str, widget: QWidget, area: Qt.DockWidgetArea) -> QDockWidget:
        """Put one shell panel in a dock, tabbed beside what is already there."""
        dock = QDockWidget(title, self.window)
        dock.setObjectName(f"shellDock-{widget.objectName()}")
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        self.window.addDockWidget(area, dock)
        existing = self.window.findChildren(QDockWidget)
        for other in existing:
            if other is dock or self.window.dockWidgetArea(other) != area:
                continue
            self.window.tabifyDockWidget(other, dock)
        return dock

    def show_provenance(self, provenance: Provenance) -> ProvenancePopover:
        """Show one number's record in its dock and hand the panel back."""
        if self.provenance is None:
            self.provenance = ProvenancePopover(self.theme_name, self.window)
            self._add_dock(
                t("shell.common.source_of_number"),
                self.provenance,
                Qt.DockWidgetArea.RightDockWidgetArea,
            )
        dock = getattr(self, "provenance_dock", None)
        if dock is not None:
            dock.setVisible(True)
            dock.raise_()
        self.provenance.show_provenance(provenance)
        return self.provenance

    def provenance_for_selection(self) -> Provenance:
        """The record for the cell the grid has selected, from real data only.

        A grid cell holds a value copied from the source, so its kind is a fact.
        The engine has not scored it, and this says so instead of inventing one.
        """
        grid = getattr(self.window, "grid", None)
        model = getattr(self.window, "_model", None)
        if grid is None or model is None:
            return Provenance(source="", steps=(t("shell.controller.no_table"),))
        index = grid.currentIndex()
        if index is None or not index.isValid():
            return Provenance(source="", steps=(t("shell.controller.no_cell"),))
        row, column = index.row(), index.column()
        names = [str(name) for name in getattr(model, "columns", [])]
        if 0 <= column < len(names):
            name = names[column]
        else:
            name = t("shell.controller.column", name=column + 1)
        steps = (
            t("shell.controller.table", name=self.dataset_label),
            t("shell.controller.cell", row=f"{row + 1:,}", column=name),
        )
        return Provenance(
            kind=kind_from_origin("cell"),
            source=t("shell.controller.row", row=f"{row + 1:,}", value=name),
            steps=steps,
        )

    def search_hits(self) -> list[Hit]:
        """Columns and catalog entries as searchable hits."""
        hits: list[Hit] = []
        model = getattr(self.window, "catalog", None)
        if model is not None:
            for index in range(model.topLevelItemCount()):
                root = model.topLevelItem(index)
                hits.append(("item", root.text(0), root.text(1)))
                for child in range(root.childCount()):
                    item = root.child(child)
                    hits.append(("column", item.text(0), item.text(1)))
        return hits

    def start_tour(self) -> GuidedTour:
        """Show the guided tour over the window, starting at the first stop."""
        if self.tour is None:
            self.tour = GuidedTour(self.theme_name, self.window)
            self.tour.finished.connect(self._on_tour_finished)
        self.tour.index = 0
        self.tour._refresh()
        self.tour.show()
        self.tour.raise_()
        return self.tour

    def _on_tour_finished(self) -> None:
        """Remember that the tour was seen, so it is not pushed again."""
        self.notify(t("shell.controller.tour_finished"), "info")

    def open_palette(self) -> CommandPalette:
        """Show Ctrl+K over the window's own actions."""
        if self.palette is None:
            self.palette = CommandPalette(self.window, self.theme_name)
        self.palette.set_query("")
        self.palette.show()
        self.palette.field.setFocus()
        return self.palette

    def apply_template(self, payload: dict[str, Any]) -> int:
        """Put a template's cards on the designer canvas and say how many."""
        designer = getattr(self.window, "designer", None)
        cards = list(payload.get("design", {}).get("cards", []))
        if designer is None:
            self.notify(t("shell.controller.template", name=payload.get("name")), "info")
            return 0
        designer.canvas.clear()
        for card in cards:
            designer.canvas.add_widget(
                MarkType(str(card["mark"])),
                str(card.get("title", "")),
                span=int(card.get("span", 4)),
                row=int(card.get("row", 0)),
                column=int(card.get("column", 0)),
            )
        self.show_tab(getattr(self.window, "designer_scroll", None))
        self.notify(t("shell.controller.template_applied", name=payload.get("name")), "success")
        return len(cards)

    def _measurement_preview(self, path: str) -> dict[str, Any]:
        """ملف قياس: القارئ بيتنادى صراحةً من زراره، والمعاينة بترجع كبيانات للشاشة."""
        request = ImportRequest(path=Path(path), table_name="measurement")
        return preview_measurement(request).as_dict()

    def _on_import_requested(self, path: str, table_name: str) -> None:
        """The import screen asked for a file: load it into the open window."""
        sheet = None
        if self.import_screen is not None:
            sheet = self.import_screen.chosen_sheet()
        self.load_path(path, table_name or "src", sheet=sheet)

    def set_demo(self, session: DemoSession) -> Badge:
        """Say on every tab that this is a demonstration, and whose data it shows.

        The banner is a badge in the shell's own toolbar rather than a dialog: a
        demonstration that a click can dismiss is one a screenshot can lose, and
        a screenshot is what a demonstration is for.
        """
        self.demo = session
        if self.demo_banner is None:
            self.demo_banner = Badge(t("shell.demo.banner"), tone="warning", parent=self.window)
            self.demo_banner.setObjectName("demoBanner")
            self.demo_banner.setToolTip(t("shell.demo.project", name=session.project_name))
            if self.toolbar is not None:
                self.toolbar.addSeparator()
                self.toolbar.addWidget(self.demo_banner)
        return self.demo_banner

    def notify(self, text: str, tone: str = "info") -> Any:
        """Push one notice into the notification centre."""
        if self.notifications is None:
            return None
        return self.notifications.push(text, tone)

    def track_job(self, name: str, runner: Any) -> Any:
        """Follow a task runner in the job centre, and open it so it is seen."""
        if self.jobs is None:
            return None
        dock = getattr(self, "jobs_dock", None)
        if dock is not None:
            dock.setVisible(True)
            dock.raise_()
        return self.jobs.track(name, runner)

    def refresh_breadcrumbs(self) -> list[tuple[str, str]]:
        """Rebuild the trail: project, dataset, open tab."""
        if self.breadcrumbs is None:
            return []
        trail: list[tuple[str, str]] = [
            (t("shell.common.project"), "project"),
            (self.dataset_label, "dataset"),
        ]
        tabs = getattr(self.window, "tabs", None)
        if tabs is not None:
            trail.append((tabs.tabText(tabs.currentIndex()), "tab"))
        self.breadcrumbs.set_path(trail)
        return trail

    def _on_home_action(self, role: str) -> None:
        """Every button on the home screen does the thing its label says.

        ``open`` asks for a file, ``import`` goes to the import screen,
        ``template`` goes to the template gallery, ``demo`` opens the first
        sample project. A role nothing claims still answers with a notice, so a
        future button can never look dead in the user's hands.
        """
        if role == "open":
            self.choose_file()
        elif role == "import":
            self.show_tab(self.import_screen)
        elif role == "template":
            self.show_tab(self.templates)
        elif role == "demo":
            self.load_sample(self._first_sample_id())
        else:
            self.notify(t("shell.controller.selected", name=role), "info")

    def _on_sample_chosen(self, sample_id: str) -> None:
        """A sample was chosen from the home screen."""
        self.load_sample(sample_id)

    def _first_sample_id(self) -> str:
        """The first sample the app offered, for the "try the samples" button."""
        if not self.samples:
            return ""
        return str(self.samples[0].get("id", ""))

    def _grid_model(self) -> Any:
        """The grid's model, or None when the window has no grid."""
        grid = getattr(self.window, "grid", None)
        return grid.model() if grid is not None else None

    def _account_names(self) -> list[str]:
        """The account groups the design's tree lists, in the order it lists them."""
        return [t(name) for name in ACCOUNT_GROUPS]

    def _account_rows(self) -> list[tuple[str, int | None]]:
        """The account groups, with no count until a screen counts one."""
        return [(name, None) for name in ACCOUNT_GROUPS]

    def navigate_side(self, key: str) -> bool:
        """Open the tab a side-bar destination stands for.

        The tax and report screens are not built yet, so those two say so in the
        status bar rather than opening something that is not there.
        """
        # One map, not two: the highlight and the tab come from the same place,
        # so a destination cannot light up and open something else. A key with
        # nothing behind it does not light up at all; it says so and stays put.
        targets = self._nav_screens()
        target = targets.get(key)
        if target is None:
            label = dict(NAV_ITEMS).get(key, key)
            self.window.statusBar().showMessage(t("shell.controller.not_built", label=label))
            return False
        self.side_nav.select(key)
        self.show_tab(target)
        self.steps.set_step({"home": 0, "import": 1, "quality": 2, "data": 3}.get(key, 0))
        return True

    # ---------- the project file ----------
    def reload_screens(self) -> int:
        """Point every screen at the table that is open now.

        The dashboard keeps the dimension and the measure it was handed, so a
        file opened after another one went on charting the old file's columns,
        and a filter on a column of the old file was quietly a filter on nothing.
        """
        model = self._grid_model()
        drawn = 0
        if model is not None:
            drawn = self.dashboard.set_model(model)
        self.update_kpis()
        return drawn

    def project_state(self) -> ProjectFile:
        """What the window holds right now, as the file it would be saved to."""
        target = self.load_state.get("target")
        source = str(target) if target is not None else ""
        review = getattr(self, "review_screen", None)
        decisions: list[Decision] = []
        if review is not None:
            for entry in review.log():
                decisions.append(
                    Decision(
                        row=entry.row,
                        column=entry.column,
                        reason=entry.reason,
                        accepted=entry.accepted,
                        decided_at=entry.decided_at,
                        decided_by=reviewer(),
                    )
                )
        dashboard = getattr(self, "dashboard", None)
        filters = dashboard.active_filters() if dashboard is not None else {}
        chart = dashboard.chart_state() if dashboard is not None else {}
        bookmarks = dashboard.bookmarks_state() if dashboard is not None else []
        return ProjectFile(
            source=source,
            source_hash=file_sha256(source) if source and Path(source).is_file() else "",
            dataset=self.dataset_label,
            theme=self.theme_name,
            decisions=decisions,
            filters={str(key): str(value) for key, value in filters.items()},
            chart={str(key): str(value) for key, value in chart.items()},
            bookmarks=list(bookmarks),
        )

    def save_project(self, path: str | Path | None = None) -> Path | None:
        """Write the project, and say where it went."""
        target = Path(path) if path is not None else self._ask_project_path(save=True)
        if target is None:
            return None
        state = self.project_state()
        if not state.source:
            self.notify(t("shell.project.no_file"), "warning")
            return None
        written = save_project(target, state)
        self._project_path = written
        self.notify(t("shell.project.saved", name=written.name), "success")
        return written

    def open_project(self, path: str | Path, *, choice: str = "") -> bool:
        """Open a saved project, and never put its decisions on other data.

        When the data file changed since the save, the reader chooses: open the
        file as it is without the old decisions, or read the saved decisions
        without linking them to anything. Nothing is linked automatically.
        """
        try:
            project = load_project(path)
        except (OSError, ValueError) as error:
            self.notify(t("shell.project.open_failed", reason=error), "danger")
            return False
        matches, message = verify_source(project)
        if not matches and not choice:
            self.changed_source.emit(message)
            choice = self._ask_changed_source(message)
            if not choice:
                self.notify(t("shell.project.cancelled"), "warning")
                return False
        if not matches and choice == "read_only":
            self._show_saved_decisions(project)
            self.notify(t("shell.project.read_only"), "info")
            return True
        self._project_path = Path(path)
        self._apply_theme(project.theme)
        if project.source and Path(project.source).is_file():
            # The read runs on a worker thread, so the filters and the decisions
            # are put back when the table has landed, not before it replaces them.
            self._pending_project = project if matches else None
            self.load_path(project.source)
        elif project.source:
            self.notify(t("shell.project.source_missing"), "warning")
        self.notify(t("shell.project.opened", name=Path(path).name), "success")
        return True

    def _ask_changed_source(self, message: str) -> str:
        """Ask the reader what to do when the data file changed since the save.

        Two answers and nothing else: open the file as it is and leave the old
        decisions behind, or read the saved decisions with nothing behind them.
        Neither answer links a decision to a row it was not made on.
        """
        from PySide6.QtWidgets import QMessageBox  # noqa: PLC0415 - only when asked

        box = QMessageBox(self.window)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(t("shell.project.changed_title"))
        box.setText(message)
        as_is = box.addButton(t("shell.project.open_as_is"), QMessageBox.ButtonRole.AcceptRole)
        read_only = box.addButton(
            t("shell.project.read_only_choice"), QMessageBox.ButtonRole.ActionRole
        )
        box.addButton(t("shell.project.cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is as_is:
            return "as_is"
        if clicked is read_only:
            return "read_only"
        return ""

    def _apply_theme(self, mode: str) -> None:
        """Paint the window in the project's own mode, when it is one we offer."""
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415 - only when asked

        from omni.ui import b_theme  # noqa: PLC0415 - only when asked

        if mode not in ("light", "dark"):
            return
        application = QApplication.instance()
        if isinstance(application, QApplication):
            b_theme.set_mode(application, mode)
            self.theme_name = mode

    def _restore_view(self, project: ProjectFile) -> int:
        """Put the saved filters and chart back on the dashboard."""
        dashboard = getattr(self, "dashboard", None)
        if dashboard is None:
            return 0
        # العروض بتتحمّل قبل الحالة: القايمة اللي القارئ بيختار منها بتتحدد من
        # الملف، والحالة اللي فوقها هي اللي كانت مفتوحة آخر مرة.
        dashboard.set_bookmarks(list(project.bookmarks))
        return int(dashboard.restore_state(filters=project.filters, chart=project.chart))

    def _show_saved_decisions(self, project: ProjectFile) -> None:
        """Put the saved decisions on screen as text, with no row behind them."""
        review = getattr(self, "review_screen", None)
        if review is None:
            return
        review.show_saved([decision.line() for decision in project.decisions])

    def _restore_decisions(self, project: ProjectFile) -> None:
        """Bring the saved decisions back into the review log they came from."""
        from omni.ui.shell.review_screen import ReviewDecision  # noqa: PLC0415 - same package

        review = getattr(self, "review_screen", None)
        if review is None:
            return
        review.restore(
            [
                ReviewDecision(
                    row=decision.row,
                    column=decision.column,
                    reason=decision.reason,
                    accepted=decision.accepted,
                    decided_at=decision.decided_at,
                )
                for decision in project.decisions
            ]
        )

    def _ask_project_path(self, *, save: bool) -> Path | None:
        """Ask where the project lives."""
        from PySide6.QtWidgets import QFileDialog  # noqa: PLC0415 - only when asked

        if save:
            chosen, _selected = QFileDialog.getSaveFileName(
                self.window, t("shell.project.save"), str(Path.home()), "*.omniproj.json"
            )
        else:
            chosen, _selected = QFileDialog.getOpenFileName(
                self.window, t("shell.project.open"), str(Path.home()), "*.omniproj.json"
            )
        return Path(chosen) if chosen else None

    def update_kpis(self) -> int:
        """Fill the strip for the screen in front, from what that screen computed.

        A measure nobody computed is passed as ``None``, and the card shows a
        dash: a zero would claim the check found nothing when it never ran.
        """
        tabs = getattr(self.window, "tabs", None)
        current = tabs.currentWidget() if tabs is not None else None
        if current is getattr(self, "assurance", None):
            return self._kpis_for_assurance()
        model = self._grid_model()
        rows = model.rowCount() if model is not None else 0
        if self.home is not None:
            self.home.show_empty(rows == 0)
            columns, preview, numeric = self._home_preview(model)
            self.home.set_preview(columns, preview, numeric)
        cards = [Kpi(t("shell.kpi.rows_loaded"), rows)]
        # كارت «ملاحظات الجودة» بيظهر بعدد محسوب أو مايظهرش خالص: كارت فاضي
        # بشرطة بيتقري فراغ، والقاعدة إن القسم اللي مالوش بيانات بيتشال.
        notes = getattr(self, "assurance", None)
        if notes is not None and notes.has_run():
            cards.append(Kpi(t("shell.kpi.quality_notes"), len(notes.findings()), tone="accent"))
        # زمن المعالجة بيظهر لما يكون مقاس؛ «لم يُقس» في كل شاشة ضجيج مش معلومة.
        if isinstance(self.load_state.get("elapsed_ms"), (int, float)):
            cards.append(Kpi(t("shell.kpi.elapsed"), self._elapsed_text()))
        return self._set_kpi_cards(cards)

    def _home_preview(self, model: Any) -> tuple[list[str], list[tuple[Any, ...]], set[str]]:
        """أول صفوف الجدول المفتوح، عشان الرئيسية تبقى فيها بيانات حقيقية."""
        if model is None:
            return [], [], set()
        try:
            columns = list(model.columns)
            # الأعمدة بتتكتب بالاسم زي ما الموديل شايفها: الجدول ممكن يكون
            # مفتوح على مجموعة أعمدة أقل من اللي في المصدر، و«*» بترجّع
            # صفوف أعرض من الأعمدة اللي في الشاشة.
            select = ", ".join(identifier(name) for name in columns)
            # الأسماء جاية من `identifier()` والمصدر من الموديل نفسه، مش من
            # نص المستخدم، فالسطر مش قابل للحقن؛ والـnoqa مكتوب بالسبب.
            rows = model.query(
                f"SELECT {select} FROM {model.source} LIMIT {HOME_PREVIEW_ROWS}"  # noqa: S608
            )
            numeric = set(model.numeric_columns())
        except Exception:  # جدول ما اتقراش مش سبب تكسر الرئيسية
            return [], [], set()
        return columns, [tuple(row) for row in rows], numeric

    def _elapsed_text(self) -> str:
        """How long the last load took, or that it was not measured."""
        elapsed = self.load_state.get("elapsed_ms")
        if not isinstance(elapsed, (int, float)):
            return t("shell.kpi.elapsed.unmeasured")
        seconds = elapsed / 1000.0
        # تحت العشرة ثواني الرقم بيتقرا «0.00» فيبان كأنه مش مقاس: خانتين عشريتين.
        shown = f"{seconds:.2f}" if seconds < TENTH_DECIMAL_BELOW_S else f"{seconds:.1f}"
        return t("shell.kpi.elapsed.value", seconds=shown)

    def _set_kpi_cards(self, cards: list[Kpi]) -> int:
        """Hand the strip its cards for the screen in front."""
        self.kpi.set_cards(cards)
        return len(cards)

    def _kpis_for_assurance(self) -> int:
        """The audit's own numbers: findings, errors, warnings, roles read.

        A "share of rows that passed" card used to sit here. It could never be
        computed: every finding carries the entry it belongs to, not a row
        number (measured: ``reference.row`` is None for all of them), so the
        share stayed "—" on every run. A card that always shows a dash takes
        space and says nothing, so it is gone until the engine reports rows.
        """
        screen = self.assurance
        if not screen.has_run():
            # No scan has run, so there is no count: a zero here would say the
            # audit looked and found nothing.
            return self._set_kpi_cards(
                [
                    Kpi(t("shell.kpi.findings"), None),
                    Kpi(t("shell.kpi.errors"), None, tone="danger"),
                    Kpi(t("shell.kpi.warnings"), None, tone="warning"),
                    Kpi(t("shell.kpi.roles_read"), None),
                ]
            )
        findings = screen.findings()
        counts = summarise(findings)
        return self._set_kpi_cards(
            [
                Kpi(t("shell.kpi.findings"), len(findings)),
                Kpi(t("shell.kpi.errors"), counts.get(Severity.ERROR, 0), tone="danger"),
                Kpi(t("shell.kpi.warnings"), counts.get(Severity.WARNING, 0), tone="warning"),
                Kpi(t("shell.kpi.roles_read"), screen.roles_read()),
            ]
        )

    def show_tab(self, widget: Any) -> bool:
        """Bring one of the shell's tabs to the front, if it exists."""
        tabs = getattr(self.window, "tabs", None)
        if widget is None or tabs is None:
            return False
        index = tabs.indexOf(widget)
        if index < 0:
            # A widget inside a tab answers for the tab that holds it: the data
            # grid sits inside the card, and asking for the grid must still
            # bring its tab to the front instead of doing nothing.
            parent = widget.parentWidget()
            while index < 0 and parent is not None:
                index = tabs.indexOf(parent)
                parent = parent.parentWidget()
        if index < 0:
            return False
        tabs.setCurrentIndex(index)
        return True

    def choose_file(self) -> None:
        """Ask for a data file and load what the user picked."""
        path, _selected = QFileDialog.getOpenFileName(
            self.window,
            t("shell.common.open_file"),
            str(Path.home()),
            t("shell.controller.file_filters"),
        )
        if path:
            self.load_path(path)

    def load_path(
        self, path: str | Path, table: str | None = None, sheet: str | None = None
    ) -> dict[str, Any] | None:
        """Open one file without stopping the window while it is read.

        A 50,000-row workbook took 77 seconds to read and the window answered
        nothing at all until it finished. The read now runs on a worker thread
        and the window shows the job; only the part that puts the table on
        screen happens here, when the read is done.
        """
        target = Path(path)
        prepare = getattr(self.window, "prepare_load", None)
        if prepare is None:
            self.report_problem(t("shell.controller.no_loader"), str(target))
            return None
        if self.loader is not None and self.loader.is_running():
            self.notify(t("shell.controller.load_busy"), "warning")
            return None
        self.load_state = {
            "target": target,
            "table": table or "src",
            "sheet": sheet,
            "facts": None,
            "error": None,
            # من أول طلب التحميل لحد ما آخر صف يبقى على الشاشة: الرقم اللي
            # البطاقة بتقوله، مش تقدير.
            "started": time.perf_counter(),
        }
        runner = TaskRunner(self.window)
        self.loader = runner
        runner.finished.connect(self._on_load_read)
        runner.failed.connect(self._on_load_failed)
        base_table = self.load_state["table"]

        def work(report: Any, should_cancel: Any) -> dict[str, Any]:
            report(5)
            prepared = prepare(target, base_table, sheet=sheet)
            report(80)
            if should_cancel():
                raise JobCancelledError
            return cast("dict[str, Any]", prepared)

        if self.jobs is not None:
            self.jobs.track(t("shell.controller.loading", name=target.name), runner)
        self.notify(t("shell.controller.loading", name=target.name), "info")
        runner.start(work)
        return None

    def wait_for_load(self, timeout: float = 120.0) -> dict[str, Any] | None:
        """Block until the file being opened has landed, for a script or a test."""
        runner = self.loader
        if runner is None:
            return None
        runner.wait(timeout)
        application = QApplication.instance()
        if application is not None:
            application.processEvents()
        return self.load_state.get("facts")

    def _on_load_read(self, prepared: dict[str, Any]) -> None:
        """The read is done: put the table on screen, here on the interface thread."""
        apply_load = getattr(self.window, "apply_load", None)
        if apply_load is None:
            return
        try:
            facts = apply_load(prepared)
        except Exception as error:  # a bad file is a message, never a silent no-op
            self._on_load_failed(f"{type(error).__name__}: {error}")
            return
        self.load_state["facts"] = facts
        self._after_load(facts)

    def _on_load_failed(self, message: str) -> None:
        """A read that failed is reported with the reason, and never silently."""
        target = self.load_state.get("target")
        name = target.name if target is not None else ""
        self.load_state["error"] = message
        # الجملة اللي المستخدم بيقراها عربية وتقول إيه يعمل؛ نص الاستثناء تحت
        # للدعم، مش رسالة.
        self.report_problem(t("shell.controller.load_failed", source=name), explain(message))

    def update_project_bar(self, facts: dict[str, Any] | None = None) -> int:
        """Put the open project on its bar: which file, how many rows, how many columns.

        The numbers come from the table the window is showing, never from the
        loader's message: a bar that counts one thing while the grid shows another
        is worse than no bar.
        """
        bar = getattr(self, "project_bar", None)
        if bar is None:
            return 0
        label = str(facts["dataset"]) if facts and "dataset" in facts else self.dataset_label
        bar.title.setText(label)
        # الرقم من نفس المصدر اللي شريط الحالة بيقرا منه، وإلا الشريحة والشريط
        # بيقولوا رقمين مختلفين لنفس الملف.
        model = self._grid_model()
        window = getattr(self, "window", None)
        if model is not None and window is not None and hasattr(window, "dataset_counts"):
            rows, columns = window.dataset_counts()
            # ملف جديد اتحمّل ولسه ماوصلش للنافذة: أرقامه هو اللي تتكتب، وإلا
            # الشريحة بتفضل تقول أرقام الملف القديم لحد ما النافذة تبدّل.
            if facts and "rows" in facts and int(facts["rows"]) != rows:
                rows = int(facts["rows"])
                named = facts.get("columns")
                if isinstance(named, (list, tuple)):
                    columns = len(named)
        else:
            rows = int(facts["rows"]) if facts and "rows" in facts else 0
            columns = len(getattr(model, "columns", []) or []) if model is not None else 0
        for chip in list(bar.chips):
            bar.chip_row.removeWidget(chip)
            chip.deleteLater()
        bar.chips.clear()
        # كل شريحة بتعلن حسابها: التدقيق بيقبل الرقم اللي معاه تعبير، وبيفضّل
        # يمسك الرقم المكتوب بالإيد.
        bar.add_chip(t("shell.project.rows", count=f"{rows:,}"), "info", source="len(rows)")
        bar.add_chip(t("shell.project.columns", count=str(columns)), "plain", source="len(columns)")
        return len(bar.chips)

    def _after_load(self, facts: dict[str, Any]) -> None:
        """Everything the window does once a table is in front of the user."""
        started = self.load_state.get("started")
        if started is not None:
            self.load_state["elapsed_ms"] = (time.perf_counter() - started) * 1000.0
        summary = t("shell.controller.loaded", name=facts["dataset"], rows=f"{facts['rows']:,}")
        self.notify(summary, "success")
        self.update_project_bar(facts)
        self.show_tab(getattr(self.window, "grid", None))
        if getattr(self, "dashboard", None) is not None:
            # The dashboard is built over the table that is open now, so a new
            # file has to hand it the new model instead of the old one.
            self.dashboard.set_model(self._grid_model())
        pending = self._pending_project
        if pending is not None:
            self._pending_project = None
            self._restore_view(pending)
            self._restore_decisions(pending)
        analysis = getattr(self, "analysis", None)
        model = self._grid_model()
        if analysis is not None and model is not None:
            # The analysis screen reads the same view the grid reads, so it can
            # never describe a different table from the one on screen.
            analysis.set_source(model.connection, model.source)
        review = getattr(self, "review_screen", None)
        if review is not None and model is not None:
            review.set_model(model)
        assurance = getattr(self, "assurance", None)
        if assurance is not None and model is not None:
            # The engine reads the same view the grid reads.
            assurance.set_source(model.connection, model.source)
        cross = getattr(self, "cross_source", None)
        if cross is not None and model is not None:
            # نفس الاتصال اللي الشبكة بتقرأ منه، فمفيش نسخة تانية من البيانات.
            cross.set_connection(model.connection, model.source)
        empty = getattr(self.home, "empty", None)
        if empty is not None:
            empty.setVisible(False)
        # The source viewer opens when the user picks a value, not when a file
        # loads: open here it took 293 of the window's 900 pixels and pushed the
        # screens into a band with white space under them.
        source = getattr(self.window, "source_dock", None)
        if source is not None:
            source.setVisible(False)
        grid = getattr(self.window, "grid", None)
        opener = getattr(self.window, "open_source_viewer", None)
        if grid is not None and opener is not None and not getattr(self, "_source_wired", False):
            # Picking a cell is the user asking for its source: that opens it.
            grid.clicked.connect(lambda *_: opener())
            self._source_wired = True
        self.refresh_breadcrumbs()
        self.update_kpis()

    def load_sample(self, sample_id: str) -> dict[str, Any] | None:
        """Write a sample project to the app's own folder and open its first table."""
        if not sample_id:
            self.report_problem(t("shell.controller.no_samples"), "")
            return None
        try:
            written = materialise(sample_id, app_data_dir() / "samples" / sample_id)
        except Exception as error:  # the user must see why nothing opened
            self.report_problem(
                t("shell.controller.sample_failed", name=sample_id),
                f"{type(error).__name__}: {error}",
            )
            return None
        first = next(iter(written.values()), None)
        if first is None:
            self.report_problem(t("shell.controller.sample_failed", name=sample_id), "")
            return None
        facts = self.load_path(first)
        if facts is not None:
            self.notify(
                t("shell.controller.sample_loaded", name=sample_id, rows=f"{facts['rows']:,}"),
                "success",
            )
        # A sample opens like any other file: in the background, so the notice
        # for it comes from the load itself once the table is on screen.
        return facts

    def report_problem(self, headline: str, detail: str) -> None:
        """A failure the user has to see: a dialog with the reason, never silence."""
        QMessageBox.critical(self.window, headline, detail or headline)
        self.notify(headline, "danger")

    def _on_segment(self, role: str) -> None:
        """A breadcrumb asks the window to show that level."""
        tabs = getattr(self.window, "tabs", None)
        if tabs is not None and role == "project" and self.home_index >= 0:
            tabs.setCurrentIndex(self.home_index)
        self.refresh_breadcrumbs()

    def _on_hit(self, kind: str, label: str) -> None:
        """A search hit fills the catalog filter with what was found."""
        field = getattr(self.window, "catalog_filter", None)
        if field is not None:
            field.setText(label)
        self.notify(f"{kind}: {label}", "info")
