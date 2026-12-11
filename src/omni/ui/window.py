"""The main screen: catalog, grid, source viewer and review queue."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from omni.branding.catalog import t
from omni.commercial.state import state_root
from omni.imports import (
    WORKBOOK_KINDS,
    ImportRequest,
    detect_kind,
    execute,
    preview,
    workbook_table,
)
from omni.lineage.graph import LineageGraph
from omni.storage import columnar
from omni.storage.budget import manager_for
from omni.trust import Confidence
from omni.ui import b_theme
from omni.ui.components.cards import Card
from omni.ui.components.labels import rows_word
from omni.ui.components.labels import text as label_text
from omni.ui.designer import DesignerPanel
from omni.ui.grid import DuckTableModel, VirtualGrid
from omni.ui.inspector import highlight_pixmap
from omni.ui.pipeline import PipelinePanel
from omni.ui.review import find_review_items
from omni.ui.shell import Shell
from omni.ui.shell.trust import ConfidenceBadge
from omni.ui.theme import dark_theme, light_theme

__all__ = ["MainWindow"]

REVIEW_ROWS = (
    ("قيمة مبلغ بثقة 0.62 — تحتاج مراجعة", "عالية"),
    ("تاريخ بلا مصدر مقابل — سطر 12", "عالية"),
    ("اسم مورّد مطابق جزئيًا", "متوسطة"),
    ("عملة غير معلنة في العمود", "متوسطة"),
    ("وحدة قياس مفقودة", "منخفضة"),
)


class MainWindow(QMainWindow):
    """One dataset, its catalog, its cells and the values awaiting review."""

    def __init__(
        self,
        model: DuckTableModel,
        *,
        dataset_label: str,
        theme_name: str = "light",
        graph: LineageGraph | None = None,
        frame: Any = None,
        with_shell: bool = False,
        templates: list[dict[str, Any]] | None = None,
        previewer: Any = None,
        samples: list[dict[str, Any]] | None = None,
    ) -> None:
        """Build the screen around one dataset model, and its pipeline if given."""
        super().__init__()
        # A closed window must take its ~690 widgets with it. Without this the
        # C++ object outlives the close: every later theme switch walks
        # `QApplication.allWidgets()`, which still holds every window that was
        # ever opened, so the same switch costs more each time. Measured on a
        # full window: setup 0.40s flat with this attribute, and 0.48 -> 3.40s
        # over six windows without it, with the widget count climbing by 681
        # each time.
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(f"OmniAnalyzer — {dataset_label}")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._theme_name = theme_name
        self._project_menu: QMenu | None = None
        self._model = model
        self._dataset_label = dataset_label
        self._catalog_root: QTreeWidgetItem | None = None
        self.grid = VirtualGrid(model, self)
        # عرض الأعمدة على قد محتواها أول ما الجدول يتفتح: العميل «مؤسسة أسيوط
        # للمقاولات» كان بيتقطع عند عرض افتراضي واحد لكل الأعمدة.
        self.grid.fit_columns()
        self.tabs = QTabWidget(self)
        self.tabs.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        # جدول البيانات جوه قشرة كارت التصميم: رأس 28px بالعنوان وأدواته،
        # وحد وظل وحواف 10px حوالين الشبكة (كان الجدول ملزوق في التاب).
        self.data_card = Card(dataset_label, theme_name, header=True, stretch=False)
        self.data_card.add(self.grid)
        # فاصل بين صف الإجمالي (جوه الشبكة) وسطر المدى تحته: الاتنين كانا
        # بيلزقوا في شريط واحد، والقارئ بيقرا 12,066 كأنه جزء من «عرض 1 إلى 12».
        self.data_card.body.addSpacing(8)
        # سطر المدى تحت الشبكة: «عرض 1 إلى 18 من 148». صف الإجمالي جوه الشبكة،
        # والمدى هنا، فمفيش رقمين لنفس الحاجة في مكانين.
        self.range_label = QLabel(self.data_card)
        self.range_label.setObjectName("cardRange")
        self.range_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.data_card.add(self.range_label)
        self.tabs.addTab(self.data_card, "البيانات")
        self.pipeline: PipelinePanel | None = None
        if graph is not None:
            theme = dark_theme() if theme_name == "dark" else light_theme()
            self.pipeline = PipelinePanel(graph, theme, self)
            self.tabs.addTab(self.pipeline, "المسار")
        self.designer: DesignerPanel | None = None
        self.designer_scroll: QScrollArea | None = None
        if frame is not None:
            self.designer = DesignerPanel(frame, self)
            self.designer_scroll = QScrollArea(self)
            self.designer_scroll.setWidgetResizable(True)
            self.designer_scroll.setWidget(self.designer)
            self.tabs.addTab(self.designer_scroll, "التصميم")
        self.setCentralWidget(self.tabs)
        self._build_catalog(dataset_label)
        self._build_source_viewer()
        self._build_review_queue()
        self._build_actions()
        self._wire()
        self.shell: Shell | None = None
        if with_shell:
            self.shell = Shell(
                self,
                dataset_label,
                theme_name=theme_name,
                templates=templates,
                previewer=previewer,
                samples=samples,
            ).install()
            self.tabs.currentChanged.connect(lambda _index: self.shell.refresh_breadcrumbs())
            self.build_project_menu()
        self.statusBar().showMessage(self.status_text())

    def build_project_menu(self) -> QMenu | None:
        """One «الملف» menu: save the project, open a project.

        The window had no menu bar at all. This adds one menu and nothing else,
        because the reader's work is the project file, and losing it took a whole
        evening's review with it.
        """
        if self.shell is None:
            return None
        menu = self.menuBar().addMenu(t("shell.project.menu"))
        save = QAction(t("shell.project.save"), self)
        save.setShortcut(QKeySequence.StandardKey.Save)
        save.triggered.connect(lambda _checked=False: self.shell.save_project())
        open_action = QAction(t("shell.project.open"), self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self._open_project_dialog)
        menu.addAction(save)
        menu.addAction(open_action)
        self._project_menu = menu
        return menu

    def _open_project_dialog(self) -> None:
        """Ask for a project file, then let the shell open it."""
        if self.shell is None:
            return
        chosen = self.shell._ask_project_path(save=False)
        if chosen is not None:
            self.shell.open_project(chosen)

    def load_path(
        self, path: str | Path, table: str = "src", sheet: str | None = None
    ) -> dict[str, Any]:
        """Load a file into this window's live connection and show it.

        The window is built around one dataset, so this is the only supported way
        to put another one in front of the user without rebuilding it. Nothing is
        swallowed: a file that cannot be read raises, and the caller tells the
        user why.
        """
        return self.apply_load(self.prepare_load(path, table=table, sheet=sheet))

    def prepare_load(
        self, path: str | Path, table: str = "src", sheet: str | None = None
    ) -> dict[str, Any]:
        """Read the file: everything a load needs and nothing a widget owns.

        A workbook is read here in full, because that read is what takes the
        time on a large file and it needs no connection and no window. The
        caller may run it on a worker thread; ``apply_load`` then puts what it
        read on screen, on the interface thread.
        """
        target = Path(path)
        if not target.is_file():
            raise FileNotFoundError(str(target))
        kind = detect_kind(target)
        frame = None
        if kind in WORKBOOK_KINDS:
            frame = workbook_table(ImportRequest(target, table, sheet=sheet))
        else:
            # A text file is read by DuckDB itself when it is registered, so the
            # only check that belongs here is the one that explains a broken file.
            preview(ImportRequest(target, table, sheet=sheet), limit=1)
        return {"target": target, "table": table, "sheet": sheet, "frame": frame}

    def apply_load(self, prepared: dict[str, Any]) -> dict[str, Any]:
        """Put what ``prepare_load`` read on screen; runs on the interface thread."""
        target: Path = prepared["target"]
        request = ImportRequest(
            target, self._free_table(prepared["table"]), sheet=prepared["sheet"]
        )
        frame = prepared["frame"]
        connection = self._model.connection
        budget = manager_for()
        folder = state_root() / "storage" / request.table_name
        columnar.configure(
            connection,
            memory_mb=max(256, budget.limit_bytes // (1024 * 1024) // 2),
            spill=state_root() / "spill",
        )
        if frame is not None:
            connection.register(request.table_name, frame)
            rows = int(frame.num_rows)
        else:
            rows = execute(request, connection, storage=folder)
        self._model.attach_budget(budget)
        self._model.reload(request.table_name)
        self._dataset_label = target.name
        self.setWindowTitle(f"OmniAnalyzer — {self._dataset_label}")
        root = self._catalog_root
        if root is not None:
            root.setText(0, self._dataset_label)
            root.takeChildren()
            for column in self._model.columns:
                root.addChild(QTreeWidgetItem([column, "عمود"]))
            root.setExpanded(True)
        if self.shell is not None:
            self.shell.dataset_label = self._dataset_label
            self.shell.home.dataset_label = self._dataset_label
            self.shell.home.project_name.setText(self._dataset_label)
            self.shell.refresh_breadcrumbs()
            self.shell.reload_screens()
        self.statusBar().showMessage(self.status_text())
        return {
            "dataset": self._dataset_label,
            "rows": rows,
            "columns": len(self._model.columns),
            "source": str(target),
        }

    def _free_table(self, base: str) -> str:
        """A table name nothing in this connection is using yet.

        Loading a second file must not drop the first one's table: another panel
        may still be reading it, and a load that silently destroys data is worse
        than one that leaves a spare table behind for the session.
        """
        taken = {
            str(row[0])
            for row in self._model.connection.execute(
                "SELECT table_name FROM information_schema.tables"
            ).fetchall()
        }
        if base not in taken:
            return base
        index = 2
        while f"{base}_{index}" in taken:
            index += 1
        return f"{base}_{index}"

    def _refresh_status(self, *_args: Any) -> None:
        """Put the current row count back on the status bar."""
        self.statusBar().showMessage(self.status_text())
        self._refresh_range_label()

    def visible_row_range(self) -> tuple[int, int]:
        """أول وآخر صف ظاهر على الشاشة، بترقيم يبدأ من ١."""
        rows = self._model.rowCount()
        if rows == 0:
            return 0, 0
        view = self.grid
        first = view.rowAt(0)
        last = view.rowAt(view.viewport().height() - 1)
        first = 0 if first < 0 else first
        last = rows - 1 if last < 0 else last
        return first + 1, min(last + 1, rows)

    def _refresh_range_label(self, *_args: Any) -> None:
        """اكتب مدى الصفوف الظاهرة تحت الشبكة."""
        # الشبكة على تبويب تاني مقفول: `rowAt` بترجع -1 لكل صف، والمدى كان
        # هيقول «عرض 1 إلى 148» وهو مش معروض. السطر بيفضى بدل ما يكدب.
        if not self.grid.isVisible():
            self.range_label.setText("")
            return
        first, last = self.visible_row_range()
        total = self._model.rowCount()
        if total == 0:
            self.range_label.setText("")
            return
        self.range_label.setText(
            label_text(
                "components.table.range",
                first=str(first),
                last=str(last),
                rows=rows_word(total),
            )
        )

    def eventFilter(self, watched: Any, event: Any) -> bool:  # noqa: N802 - Qt API
        """Keep the range line honest when the grid changes size."""
        if event.type() == QEvent.Type.Resize and watched is self.grid.viewport():
            self._refresh_range_label()
        return super().eventFilter(watched, event)

    def dataset_counts(self) -> tuple[int, int]:
        """The rows and columns of the open file, counted once for the whole window.

        عمود الترقيم «#» بيرسمه الجدول عشان القارئ يلاقي مكانه، وهو مش عمود في
        الملف. الشريحة فوق وشريط الحالة تحت كانوا بيعدّوا بطريقتين، فطلعوا ٥ و٦
        على نفس الملف. الاتنين بقوا بياخدوا الرقم من هنا.
        """
        model = self._model
        if model is None:
            return 0, 0
        names = getattr(model, "columns", None)
        columns = len(names) if names else int(model.columnCount())
        return int(model.rowCount()), int(columns)

    def status_text(self) -> str:
        """What the status bar says about the dataset."""
        # عدد واحد للصفوف: اللي بعد الفلترة. الكارت في التبويب هو اللي بيقول
        # المدى الظاهر، فالشريط مايكرّرش المدى ويقول الإجمالي بس.
        filtered = " بعد الفلترة" if getattr(self._model, "filters", {}) else ""
        rows, columns = self.dataset_counts()
        # وقت الجلب مللي ثانية كان بيقعد جنب عدد الصفوف، فالقارئ المحاسب بيقرأ رقم
        # مش بتاعه. التشخيص مكانه السجل، والشريط بيقول اللي القارئ بيسأل عنه بس.
        return f"{rows:,} صفًا{filtered} • {columns} عمودًا"

    def _build_catalog(self, dataset_label: str) -> None:
        """The project and catalog browser."""
        dock = QDockWidget("كتالوج المشروع", self)
        dock.setObjectName("catalogDock")
        self.catalog_filter = QLineEdit(dock)
        self.catalog_filter.setPlaceholderText("ابحث عن عنصر أو عمود…")
        tree = QTreeWidget(dock)
        tree.setHeaderLabels(["العنصر", "النوع"])
        root = QTreeWidgetItem([dataset_label, "مجموعة بيانات"])
        self._catalog_root = root
        for column in self._model.columns:
            root.addChild(QTreeWidgetItem([column, "عمود"]))
        root.setExpanded(True)
        tree.addTopLevelItem(root)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        body = QWidget(dock)
        layout = QVBoxLayout(body)
        layout.addWidget(self.catalog_filter)
        layout.addWidget(tree, 1)
        dock.setWidget(body)
        # Narrow enough to cut the column names in half, which reads as a broken
        # table rather than a narrow one: the two columns need room to be read.
        dock.setMinimumWidth(300)
        header = tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.catalog = tree
        self.catalog_filter.textChanged.connect(self._filter_catalog)

    def _filter_catalog(self, text: str) -> None:
        """Hide catalog entries that do not contain the typed text."""
        needle = text.strip()
        for index in range(self.catalog.topLevelItemCount()):
            root = self.catalog.topLevelItem(index)
            visible_children = 0
            for child in range(root.childCount()):
                item = root.child(child)
                match = not needle or needle in item.text(0)
                item.setHidden(not match)
                visible_children += int(match)
            root.setHidden(bool(needle) and visible_children == 0 and needle not in root.text(0))

    def _build_source_viewer(self) -> None:
        """The panel that names the exact cell behind a value."""
        dock = QDockWidget("عارض المصدر", self)
        dock.setObjectName("sourceDock")
        body = QWidget(dock)
        layout = QVBoxLayout(body)
        self.cell_label = QLabel("اختر خلية لعرض قيمتها ومصدرها.", body)
        self.cell_label.setObjectName("headline")
        self.provenance_label = QLabel("لا يوجد تحديد بعد.", body)
        self.provenance_label.setObjectName("muted")
        self.row_text = QPlainTextEdit(body)
        self.row_text.setReadOnly(True)
        self.row_text.setMaximumHeight(110)
        self.source_image = QLabel("لا يوجد رسم بعد.", body)
        self.source_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.source_image.setMinimumHeight(120)
        layout.addWidget(self.cell_label)
        layout.addWidget(self.provenance_label)
        layout.addWidget(self.row_text)
        layout.addWidget(self.source_image)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        dock.setWidget(body)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        # Nothing to show until a value is chosen, and an empty panel across the
        # bottom of the window is a band of white that reads as a broken layout.
        # ``show_highlight`` brings it back the moment there is an image.
        dock.setVisible(False)
        self.source_dock = dock

    def _build_review_queue(self) -> None:
        """Cells the data leaves empty, with an accept and a reject action."""
        dock = QDockWidget("طابور المراجعة", self)
        dock.setObjectName("reviewDock")
        # The shell hides this dock while the review screen is in front, so one
        # item is never shown twice.
        self.review_dock = dock
        body = QWidget(dock)
        layout = QVBoxLayout(body)
        self.review = QListWidget(body)
        self.review_accept = QPushButton("قبول القيمة", body)
        self.review_accept.clicked.connect(self.accept_review_item)
        self.review_reject = QPushButton("رفض القيمة", body)
        self.review_reject.clicked.connect(self.reject_review_item)
        actions = QHBoxLayout()
        actions.addWidget(self.review_accept)
        actions.addWidget(self.review_reject)
        self.review_confidence = ConfidenceBadge(None, body)
        self.review_empty = QLabel("لا توجد قيم تحتاج مراجعة في هذا الجدول.", body)
        self.review_empty.setObjectName("emptyHint")
        self.review_empty.setWordWrap(True)
        layout.addWidget(self.review_empty)
        layout.addWidget(self.review, 1)
        layout.addWidget(self.review_confidence)
        layout.addLayout(actions)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        dock.setWidget(body)
        dock.setMinimumWidth(260)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        self.review_items: list[tuple[int, str, str]] = []
        self.review_scores: dict[tuple[int, str], Confidence] = {}
        self.accepted_items: list[tuple[int, str, str]] = []
        self.rejected_items: list[tuple[int, str, str]] = []
        self.review.currentRowChanged.connect(self._on_review_row)
        self.refill_review()

    def refill_review(self) -> int:
        """Fill the queue from the data and say how many items it holds."""
        self.review.clear()
        self.review_items = find_review_items(self._model)
        for row, column, reason in self.review_items:
            self.review.addItem(f"صف {row + 1:,} • {column} — {reason}")
        self._sync_review_empty()
        return len(self.review_items)

    def drop_review_item(self, row: int, column: str) -> bool:
        """Remove one item from the dock's queue after another view decided it.

        The dock and the review screen show the same queue; a decision taken on
        the screen has to leave the dock, or the same cell is queued twice.
        """
        for index, item in enumerate(self.review_items):
            if item[0] == row and item[1] == column:
                self.review_items.pop(index)
                self.review.takeItem(index)
                self._sync_review_empty()
                return True
        return False

    def _sync_review_empty(self) -> None:
        """Show the empty sentence instead of a blank list and two dead buttons."""
        has_items = bool(self.review_items)
        self.review_empty.setVisible(not has_items)
        self.review.setVisible(has_items)
        self.review_accept.setVisible(has_items)
        self.review_reject.setVisible(has_items)
        self.review_confidence.setVisible(has_items)

    def set_review_confidence(self, row: int, column: str, confidence: Confidence) -> None:
        """Record a real engine score for one queued item.

        The review queue carries no engine scores today, so this stays empty
        until a real engine supplies one. Nothing fills it with a guess.
        """
        self.review_scores[(row, column)] = confidence
        self._on_review_row(self.review.currentRow())

    def _on_review_row(self, index: int) -> None:
        """Show the selected item's score, or say plainly that there is none."""
        if 0 <= index < len(self.review_items):
            row, column, _reason = self.review_items[index]
            self.review_confidence.set_confidence(self.review_scores.get((row, column)))
        else:
            self.review_confidence.set_confidence(None)

    def _resolve_review(self, accepted: bool) -> None:
        """Take the selected item out of the queue and record the decision."""
        index = self.review.currentRow()
        if index < 0 or index >= len(self.review_items):
            return
        item = self.review_items.pop(index)
        self.review.takeItem(index)
        self._sync_review_empty()
        if accepted:
            self.accepted_items.append(item)
            self.statusBar().showMessage(f"قُبلت: صف {item[0] + 1:,} • {item[1]}")
        else:
            self.rejected_items.append(item)
            self.statusBar().showMessage(f"رُفضت: صف {item[0] + 1:,} • {item[1]}")

    def accept_review_item(self) -> None:
        """Keep the value as it stands."""
        self._resolve_review(True)

    def reject_review_item(self) -> None:
        """Mark the value as rejected."""
        self._resolve_review(False)

    def open_source_viewer(self) -> None:
        """Show the panel that names the exact cell behind a value."""
        self.source_dock.setVisible(True)
        self.source_dock.raise_()

    def show_highlight(self, image_path: str, box: tuple[float, float, float, float]) -> None:
        """Draw the chart with the chosen value's box in the source viewer.

        The panel is filled here but not opened: a highlight can fire while a
        file loads, and a bottom panel that opens by itself takes a third of the
        window from the screen. ``open_source_viewer`` opens it on a user action.
        """
        if self.source_dock.isVisible():
            self.source_dock.setVisible(True)
        pixmap = highlight_pixmap(image_path, box)
        if pixmap.isNull():
            self.source_image.setText("تعذّر تحميل صورة الرسم.")
            return
        self.source_image.setPixmap(
            pixmap.scaled(
                460,
                240,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _build_actions(self) -> None:
        """A toolbar whose every command also has a key."""
        toolbar = self.addToolBar("الأوامر")
        toolbar.setObjectName("commandBar")
        # «متصفح» في العربي معناها براوزر الويب، فالأمر ده كان بيتقرأ كأن التطبيق
        # بيفتح متصفح. الشاشة اللي بيفتحها اسمها كتالوج المشروع، فبقى الأمر باسمها.
        # وكل أمر بياخد جملة كاملة في التلميح، لأن الأسماء قصيرة والكلمة لوحدها
        # مش بتقول على إيه بتعمل.
        for text, shortcut, slot, hint in (
            (
                "تحديث",
                QKeySequence.StandardKey.Refresh,
                self._refresh,
                "يقرأ الملف تاني ويحدّث الأرقام والجدول.",
            ),
            (
                "الانتقال إلى آخر صف",
                QKeySequence("Ctrl+End"),
                self.go_to_last_row,
                "ينزّل الجدول على آخر صف فيه.",
            ),
            ("المظهر", QKeySequence("Ctrl+T"), self.toggle_theme, "يبدّل بين الوضع الفاتح والداكن."),
            (
                "نسخ الخلية",
                QKeySequence("Ctrl+Shift+C"),
                self.copy_cell,
                "ينسخ قيمة الخلية المحددة كنص جاهز للّصق.",
            ),
            (
                "بحث في الكتالوج",
                QKeySequence.StandardKey.Find,
                self.focus_catalog_filter,
                "يحط المؤشر في مربع بحث كتالوج المشروع، مش في بحث الويب.",
            ),
        ):
            action = QAction(text, self)
            action.setShortcut(shortcut)
            action.setToolTip(hint)
            action.setStatusTip(hint)
            action.triggered.connect(slot)
            toolbar.addAction(action)
        # The tabs are a strip of their own across the top of the window, so naming
        # them again as toolbar buttons printed the same six words twice on one
        # screen. The keys stay: they are window actions, not buttons.
        for text, shortcut, slot in (
            ("تبويب البيانات", QKeySequence("Ctrl+1"), lambda: self._show_tab("data")),
            ("تبويب المسار", QKeySequence("Ctrl+2"), lambda: self._show_tab("pipeline")),
            ("تبويب التصميم", QKeySequence("Ctrl+3"), lambda: self._show_tab("design")),
        ):
            action = QAction(text, self)
            action.setShortcut(shortcut)
            action.triggered.connect(slot)
            self.addAction(action)

    def _show_tab(self, role: str) -> None:
        """Switch to a named tab, whichever index it landed on.

        The pipeline tab only exists when a lineage graph was loaded, so the
        keys name the screen rather than a position.
        """
        targets = {
            # The grid sits inside the design card now, so the card is what the
            # tab holds; the grid itself is still a valid thing to ask for.
            "data": getattr(self, "data_card", None) or self.grid,
            "pipeline": self.pipeline,
            "design": self.designer_scroll,
        }
        widget = targets.get(role)
        if widget is None:
            return
        index = self.tabs.indexOf(widget)
        if index < 0:
            parent = widget.parentWidget()
            while index < 0 and parent is not None:
                index = self.tabs.indexOf(parent)
                parent = parent.parentWidget()
        if index >= 0:
            self.tabs.setCurrentIndex(index)

    def focus_catalog_filter(self) -> None:
        """Put the cursor in the catalog search box."""
        self.catalog_filter.setFocus()
        self.catalog_filter.selectAll()

    def copy_cell(self) -> None:
        """Copy the value of the selected cell as text."""
        index = self.grid.currentIndex()
        if not index.isValid():
            return
        value = self._model.raw_value(index.row(), index.column())
        QGuiApplication.clipboard().setText(str(value))
        self.statusBar().showMessage(f"نُسخت القيمة: {value}")

    def _wire(self) -> None:
        """Selecting a cell fills the source viewer."""
        self.grid.selectionModel().currentChanged.connect(self._on_cell_changed)
        # شريط الحالة بيقول عدد الصفوف اللي بعد الفلترة، فلازم يتحدّث مع كل
        # فلتر ومع كل إعادة تحميل؛ الرقم اللي بيفضل على قيمة قديمة أسوأ من
        # إنه ما يبقاش موجود.
        filter_row = getattr(self.grid, "filter_row", None)
        if filter_row is not None:
            filter_row.filter_changed.connect(self._refresh_status)
        self._model.modelReset.connect(self._refresh_status)
        self.grid.verticalScrollBar().valueChanged.connect(self._refresh_range_label)
        # الشبكة بتتغيّر حجمها مع النافذة ومع فتح اللوحات، وعدد الصفوف الظاهرة
        # بيتغيّر معاها، فالسطر بيتحدّث على كل تغيير حجم.
        self.grid.viewport().installEventFilter(self)
        self._refresh_range_label()
        if self.designer is not None:
            self.designer.source_highlighted.connect(self.show_highlight)

    def _on_cell_changed(self, current: Any, _previous: Any) -> None:
        """Show the value, its coordinates and its row."""
        if not current.isValid():
            return
        row, column = current.row(), current.column()
        name = self._model.column_label(column)
        value = self._model.raw_value(row, column)
        if self._model.is_row_number(column):
            self.cell_label.setText(f"رقم الصف = {value:,}")
        else:
            self.cell_label.setText(f"{name} = {value}")
        self.provenance_label.setText(
            f"الخلية: الصف {row + 1:,} • العمود {name} • مجموعة البيانات: {self.windowTitle()}"
        )
        row_values = self._model.row_values(row)
        self.row_text.setPlainText(
            "\n".join(f"{key}: {row_values[key]}" for key in self._model.columns)
        )
        self.statusBar().showMessage(self.status_text())

    def go_to_last_row(self) -> None:
        """Jump to the last row, which is where a virtualized grid earns its keep."""
        last = self._model.rowCount() - 1
        index = self._model.index(last, 0)
        self.grid.setCurrentIndex(index)
        self.grid.scrollTo(index)

    def _refresh(self) -> None:
        """Ask the view to repaint from the model."""
        self.grid.viewport().update()
        self.statusBar().showMessage(self.status_text())

    def toggle_theme(self) -> str:
        """Switch between the light and the dark stylesheet, without a restart."""
        mode = b_theme.toggle(QApplication.instance())
        self._theme_name = mode
        self.statusBar().showMessage(f"المظهر: {b_theme.mode_name_ar(mode)}")
        return mode

    def refresh_data(self) -> int:
        """Drop the pages held in memory and count the rows again."""
        self._model.reload()
        rows = self._model.rowCount()
        self.statusBar().showMessage(f"أُعيد تحميل الجدول: {rows:,} صف")
        return rows
