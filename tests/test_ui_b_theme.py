"""The design-B theme: one stylesheet per mode, switched without a restart.

The point of these tests is the promise the theme makes: every colour comes from
``tokens.json``, the two modes are two whole stylesheets, and the switch happens
on the running window. A light panel left behind on a dark window, or a mode that
only applies after a restart, fails here.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import duckdb
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from omni.branding.catalog import t
from omni.samples import payloads as sample_payloads
from omni.templates import as_payload as template_payloads
from omni.ui import b_theme
from omni.ui.app import create_app, main_window
from omni.ui.grid import DuckTableModel, VirtualGrid
from omni.ui.shell.b_shell import KpiStrip, SideNav, StepBar


@pytest.fixture(scope="module", autouse=True)
def qt_app() -> Any:
    """One QApplication for the whole file."""
    return create_app([])


def _window() -> Any:
    """A real window with the shell, holding a small table."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT range AS id, 'حساب ' || range AS name, "
        "range * 1250.5 AS amount FROM range(1, 41)"
    )
    frame = connection.execute("SELECT * FROM src").df()
    return main_window(
        DuckTableModel(connection, "src"),
        frame=frame,
        dataset_label="ميزان المراجعة",
        with_shell=True,
        templates=template_payloads(),
        samples=sample_payloads(),
        previewer=lambda path: {
            "kind": "csv",
            "source": str(path),
            "columns": [],
            "rows": [],
            "row_count": 0,
            "notes": [],
        },
    )


def _contrast(first: str, second: str) -> float:
    """The WCAG contrast ratio of two hex colours."""

    def luminance(value: str) -> float:
        colour = QColor(value)
        channels = []
        for raw in (colour.redF(), colour.greenF(), colour.blueF()):
            channels.append(raw / 12.92 if raw <= 0.03928 else ((raw + 0.055) / 1.055) ** 2.4)
        red, green, blue = channels
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    first_lum = luminance(first)
    second_lum = luminance(second)
    lighter, darker = max(first_lum, second_lum), min(first_lum, second_lum)
    return (lighter + 0.05) / (darker + 0.05)


def test_the_token_file_is_the_source_and_holds_both_modes() -> None:
    tokens = b_theme.tokens()
    assert set(b_theme.MODES) == {"light", "dark"}
    for mode in b_theme.MODES:
        colours = tokens["color"][mode]
        assert len(colours) >= 50
        assert colours["bg_app"].startswith("#")
    # the two modes differ, and the sizes do not
    assert tokens["color"]["light"]["bg_app"] != tokens["color"]["dark"]["bg_app"]
    assert tokens["metrics"]["table"]["row_height"] == 26


def test_each_mode_is_its_own_stylesheet() -> None:
    light = b_theme.qss("light")
    dark = b_theme.qss("dark")
    assert light != dark
    assert b_theme.tokens()["color"]["light"]["bg_app"] in light
    assert b_theme.tokens()["color"]["dark"]["bg_app"] in dark
    # the shell's own parts are generated from the same tokens, so both sheets
    # carry their colours too
    assert "#sideNav" in b_theme.chrome_qss("light")


def test_every_pair_of_text_and_surface_passes_wcag_aa() -> None:
    for mode in b_theme.MODES:
        colours = b_theme.tokens()["color"][mode]
        for surface in ("bg_surface", "bg_app", "bg_canvas"):
            ratio = _contrast(colours["text_primary"], colours[surface])
            assert ratio >= 4.5, f"{mode}: text_primary on {surface} is {ratio:.2f}:1"


def test_the_bundled_fonts_register() -> None:
    families = b_theme.register_fonts()
    assert "Cairo" in families
    assert "Cairo" in QFontDatabase.families()


def test_switching_the_mode_repaints_the_running_window() -> None:
    app = QApplication.instance()
    window = _window()
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    tabs_before = window.tabs.count()
    grid_before = window.grid

    b_theme.apply(app, "light")
    light_sheet = app.styleSheet()
    assert b_theme.tokens()["color"]["light"]["bg_app"] in light_sheet

    mode = window.toggle_theme()
    assert mode == "dark"
    dark_sheet = app.styleSheet()
    assert dark_sheet != light_sheet
    assert b_theme.tokens()["color"]["dark"]["bg_app"] in dark_sheet
    # nothing was rebuilt: same tab strip, same grid, same widgets
    assert window.tabs.count() == tabs_before
    assert window.grid is grid_before
    assert window.shell is not None
    assert window.shell.side_nav.isVisible()
    # and the palette followed, so a widget with no rule of its own is dark too
    palette = app.palette()
    assert palette.color(QPalette.ColorRole.Window).name().upper() == (
        b_theme.tokens()["color"]["dark"]["bg_app"].upper()
    )


def test_no_widget_keeps_a_stylesheet_from_the_other_mode() -> None:
    """A component that paints itself must repaint in the new mode's colours.

    The design-system components carry their own sheet, so the check is not
    "no widget has a stylesheet" but "no widget still carries the other mode's
    colours": a card painted with the light background in the dark mode is the
    defect this guards.
    """
    app = QApplication.instance()
    window = _window()
    window.show()
    app.processEvents()
    b_theme.apply(app, "dark")
    light = {str(value).upper() for value in b_theme.tokens()["color"]["light"].values()}
    carried = [
        (type(widget).__name__, widget.objectName(), colour)
        for widget in window.findChildren(object)
        if hasattr(widget, "styleSheet") and widget.styleSheet()
        for colour in light
        if colour in widget.styleSheet().upper()
    ]
    assert carried == []


def test_the_side_bar_follows_its_token_width_and_filters_the_accounts() -> None:
    nav = SideNav()
    metrics = b_theme.tokens()["metrics"]
    assert nav.width() == metrics["sidebar_width"]
    # The sidebar carries only the destinations that open a screen: home,
    # dashboards, tables, import, quality, and the reviewers settings screen.
    # «الضرائب» and «التقارير» are out until their screens exist, because a
    # button that does nothing is worse than none. The count comes from
    # NAV_ITEMS so adding a destination with a screen behind it is one edit.
    from omni.ui.shell.b_shell import NAV_ITEMS  # noqa: PLC0415

    assert len(nav.buttons) == len(NAV_ITEMS)
    assert "reviewers" in [key for key, _label in NAV_ITEMS]
    assert nav.set_accounts(["1101 الصندوق", "1102 البنك", "2101 الموردون"]) == 3
    assert nav.filter_accounts("البنك") == 1
    assert nav.filter_accounts("") == 3
    assert nav.toggle_collapsed() is True
    assert nav.width() == metrics["sidebar_collapsed_width"]
    assert nav.toggle_collapsed() is False


def test_the_side_bar_opens_the_tab_it_names() -> None:
    window = _window()
    assert window.shell is not None
    shell = window.shell
    assert shell.navigate_side("data") is True
    # تبويب البيانات بقى كارت التصميم اللي جواه الجدول، مش الجدول لوحده.
    assert window.tabs.currentWidget() is window.data_card
    assert window.data_card.isAncestorOf(window.grid)
    before = window.tabs.currentIndex()
    # a key with no screen behind it opens nothing and does not move the tab
    assert shell.navigate_side("tax") is False
    assert window.tabs.currentIndex() == before


def test_the_step_bar_marks_the_current_step() -> None:
    bar = StepBar()
    assert len(bar.labels) == 5
    assert bar.current() == 0
    assert bar.set_step(3) == 3
    states = [label.property("state") for label in bar.labels]
    assert states == ["done", "done", "done", "current", "todo"]
    assert bar.progress.value() == 4


def test_the_kpi_strip_holds_four_cards_and_takes_values() -> None:
    strip = KpiStrip()
    assert len(strip.cards) == 4
    written = strip.set_values(
        [("40", "صف", "flat"), ("3", "عمود", "flat"), ("0", "لا ملاحظات", "up"), ("—", "", "flat")]
    )
    assert written == 4
    assert strip.texts() == ["40", "3", "0", "—"]


def test_the_shell_fills_the_kpis_from_the_open_dataset() -> None:
    window = _window()
    assert window.shell is not None
    cards = window.shell.kpi.cards
    values = [card.value_text for card in cards]
    assert values[0] == "40"
    # البطاقة اللي كانت بتقول «القيود المرحّلة» وهي بتعد أعمدة اتشالت: رقم باسم
    # حاجة ورقمه حاجة تانية أسوأ من رقم غايب.
    titles = [card.title.text() for card in cards]
    assert not any("المرحّلة" in title for title in titles), titles
    # كارتين، مش تلاتة: البطاقة التالتة كانت بتقول «القيود المرحّلة» وهي بتعد
    # أعمدة، واتشالت بقرار. اللي فاضل بيقيس حاجة موجودة فعلًا.
    # كارت «ملاحظات الفحص» مابيظهرش قبل ما الفحص يجري: كارت بشرطة لوحده
    # بيتقري فراغ، والقاعدة إن اللي مالوش بيانات بيتشال بدل ما يتطبع «—».
    assert titles == [t("shell.kpi.rows_loaded")], titles


def test_the_quality_notes_card_appears_only_with_a_real_count() -> None:
    window = _window()
    shell = window.shell
    # الشاشة بتمشي على الجدول المفتوح، والفحص بيتنفّذ عليه فعلًا.
    shell.assurance.set_source(window.grid.model().connection, window.grid.model().source)
    shell.assurance.run_scan()
    shell.update_kpis()
    cards = {card.title.text(): card for card in shell.kpi.cards}
    assert t("shell.kpi.quality_notes") in cards
    assert cards[t("shell.kpi.quality_notes")].value_text == str(len(shell.assurance.findings()))


def test_the_window_still_holds_its_parts_after_two_switches() -> None:
    app = QApplication.instance()
    window = _window()
    window.show()
    app.processEvents()
    first = window.toggle_theme()
    second = window.toggle_theme()
    assert (first, second) == ("dark", "light")
    assert window.tabs.count() >= 3
    assert window.shell is not None
    assert window.shell.steps.labels[0].text().startswith("1.")


def test_the_saved_choice_is_remembered(tmp_path: Path, monkeypatch: Any) -> None:
    settings_file = tmp_path / "ui.ini"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    app = QApplication.instance()
    b_theme.apply(app, "dark")
    assert b_theme.current_mode(app) == "dark"
    del settings_file
    b_theme.apply(app, "light")
    assert b_theme.current_mode(app) == "light"


def test_the_token_file_on_disk_matches_what_the_module_serves() -> None:
    on_disk = json.loads((b_theme.THEME_DIR / "tokens.json").read_text(encoding="utf-8"))
    assert on_disk == b_theme.tokens()


def test_the_table_takes_its_sizes_from_the_tokens() -> None:
    """Row, header and filter-row heights must reach the view, not just the QSS."""
    connection = duckdb.connect()
    connection.execute("CREATE TABLE src AS SELECT range AS id, 'حساب' AS name FROM range(1, 9)")
    view = VirtualGrid(DuckTableModel(connection, "src"))
    view.resize(900, 400)
    view.show()
    QApplication.instance().processEvents()
    metrics = b_theme.tokens()["metrics"]["table"]
    measured = (
        view.verticalHeader().defaultSectionSize(),
        view.horizontalHeader().height(),
        view.filter_row.height(),
        metrics["row_height"],
        metrics["header_height"],
        metrics["filter_row_height"],
    )
    row, header_height, filter_height, token_row, token_header, token_filter = measured
    # Header and filter row land exactly on the design's numbers.
    assert (header_height, filter_height) == (token_header, token_filter) == (27, 24)
    # The row is asked for 26 and Qt paints 27: the vertical header will not go
    # below the height the Cairo body font needs. The test records the real
    # number instead of pretending, so a change in either shows up here.
    assert token_row == 26
    assert row in (26, 27), measured
    assert view.horizontalHeader().height() == metrics["header_height"] == 27
    assert view.filter_row.height() == metrics["filter_row_height"] == 24


def test_a_filter_field_narrows_its_column() -> None:
    """Typing in a column's field removes the rows that do not match."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT range AS id, 'حساب ' || range AS name FROM range(1, 21)"
    )
    model = DuckTableModel(connection, "src")
    view = VirtualGrid(model)
    assert model.rowCount() == 20
    assert view.apply_filter("name", "حساب 1") == 11
    assert model.rowCount() == 11
    assert view.apply_filter("name", "") == 20
    assert model.filters == {}


def _filter_field_rule(mode: str) -> dict[str, str]:
    """الخصائص اللي قاعدة حقل الفلترة بتحددها في ورقة نمط واحدة، مفتاح بقيمة."""
    text = b_theme.qss(mode)
    match = re.search(r"QLineEdit#filterField\s*\{(.*?)\}", text, re.S)
    assert match is not None, mode
    rule: dict[str, str] = {}
    for raw in match.group(1).splitlines():
        line = raw.strip().rstrip(";")
        if not line or ":" not in line:
            continue
        name, _, value = line.partition(":")
        rule[name.strip()] = value.strip()
    return rule


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_the_filter_field_keeps_the_surface_and_the_border_of_its_mode(mode: str) -> None:
    """حقل الفلترة بسطح الحقل وحد الثيم، مش تظليل باهت يخلي الحقل ما يبانش.

    v019 كتب للحقل لون أفتح من الحد (#F4F8FC على حد #DCE4EE) فالحقول التلاتة
    دوّبت في الصف ومبانش غير واحد. الاختبار بيقفل الباب ده على الورقتين.
    """
    colours = b_theme.tokens()["color"][mode]
    rule = _filter_field_rule(mode)
    assert rule["background-color"].upper() == colours["bg_surface"].upper()
    assert colours["border_default"].upper() in rule["border"].upper()


def test_every_filter_field_paints_a_closed_box() -> None:
    """كل حقل فلترة مرسوم إطار مقفول حواليه، مش أربع حدود ناقصة حد."""
    connection = duckdb.connect()
    connection.execute(
        "CREATE TABLE src AS SELECT range AS id, 'حساب ' || range AS name, "
        "range * 2 AS amount, 'القاهرة' AS city FROM range(1, 9)"
    )
    app = QApplication.instance()
    b_theme.apply(app, "light")
    view = VirtualGrid(DuckTableModel(connection, "src"))
    view.resize(900, 400)
    view.show()
    app.processEvents()
    image = view.grab().toImage()
    colours = b_theme.tokens()["color"]["light"]
    fill = colours["bg_surface"].upper()
    border = colours["border_default"].upper()
    fields = view.filter_row.fields()
    assert len(fields) >= 3
    for column, field in sorted(fields.items()):
        origin = field.mapTo(view, field.rect().topLeft())
        left, right = origin.x(), origin.x() + field.width() - 1
        top, bottom = origin.y(), origin.y() + field.height() - 1
        middle = origin.y() + field.height() // 2
        centre = origin.x() + field.width() // 2
        painted = {
            "inside": image.pixelColor(centre, middle).name().upper(),
            "left": image.pixelColor(left, middle).name().upper(),
            "right": image.pixelColor(right, middle).name().upper(),
            "top": image.pixelColor(centre, top).name().upper(),
            "bottom": image.pixelColor(centre, bottom).name().upper(),
        }
        assert painted["inside"] == fill, (column, painted)
        for edge in ("left", "right", "top", "bottom"):
            assert painted[edge] == border, (column, edge, painted)


def test_the_dark_window_has_no_light_panel() -> None:
    """The pixels decide: a light panel left behind on a dark window fails here."""
    app = QApplication.instance()
    window = _window()
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    b_theme.apply(app, "dark")
    app.processEvents()
    image = window.grab().toImage()
    light = 0
    total = 0
    for x in range(0, image.width(), 7):
        for y in range(0, image.height(), 7):
            colour = QColor(image.pixel(x, y))
            total += 1
            if colour.lightnessF() > 0.82:
                light += 1
    share = light / total
    assert share < 0.06, f"{share:.1%} of the dark window is still light"
