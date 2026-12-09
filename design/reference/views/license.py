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

import json
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
    LICENSE_NAV,
    NAV_ENTRIES,
    SearchField,
    SectionTabs,
    SideNav,
    StatusStrip,
    TitleBar,
    chrome_qss,
    metrics,
)
from omni.ui.widgets.license import (
    ActivationCard,
    DemoCard,
    EditionFlagsCard,
    LicenseCard,
    LicenseInfo,
    SupportCard,
    UpdatesCard,
)

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["LicenseScreen", "read_licence_file"]

#: How much of the content width the activation column takes.
COLUMN_SHARE = 0.27

#: The two chips the tab strip carries, as the design words them.
LOCAL_CHIP = "مرخّص محليًا ✓"
DEMO_CHIP = "وضع العرض مقفول"

#: What a licence file's check can answer.
ACTIVATED = "activated"
BAD_SIGNATURE = "bad_signature"
MACHINE_MISMATCH = "machine_mismatch"
SEATS_FULL = "seats_full"
UNREADABLE = "unreadable"

#: The sentence each refusal shows, so the user knows which file to ask for.
REFUSAL_TEXT = {
    BAD_SIGNATURE: "الملف مش موقّع أو اتعدّل — اطلب ملف جديد من الموزّد",
    MACHINE_MISMATCH: "الملف اتعمل لجهاز تاني — ابعت البصمة الحالية للمورّد",
    SEATS_FULL: "كل المقاعد مشغولة (3/3) — حرّر مقعد من جهاز تاني",
    UNREADABLE: "الملف مش مقروء — تأكد إنه ملف .lic سليم",
}


def read_licence_file(path: str | Path, fingerprint: str) -> tuple[str, str]:
    """Read a licence file and say whether it may be activated on this machine.

    This is the screen's own check: it reads the document, refuses one that has
    no signature or no claims, refuses one issued to another machine, and
    accepts the rest. The shipped application passes
    :func:`omni.licensing.read_licence_file` here instead, which verifies the
    Ed25519 signature as well; the shape of the answer is the same.
    """
    target = Path(path)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return UNREADABLE, REFUSAL_TEXT[UNREADABLE]
    if not isinstance(document, dict) or not document.get("signature"):
        return BAD_SIGNATURE, REFUSAL_TEXT[BAD_SIGNATURE]
    claims = document.get("payload") or document.get("claims") or {}
    issued_for = str(claims.get("machine_fingerprint", fingerprint))
    if issued_for != fingerprint:
        return MACHINE_MISMATCH, REFUSAL_TEXT[MACHINE_MISMATCH]
    return ACTIVATED, "تم التنشيط — الترخيص ساري لحد 12/09/2027"


def check_manifest() -> dict[str, Any] | None:
    """Read the signed manifest, when this machine can reach one.

    The screen takes this function by default. A machine with no manifest on
    disk is a machine that could not check, which the screen shows as the
    neutral "we will try tomorrow" line rather than as an error.
    """
    return None


class LicenseScreen(QWidget):
    """Both columns of the licence screen, wired to each other."""

    activated = Signal(object)
    update_found = Signal(object)
    support_built = Signal(object)

    def __init__(  # noqa: PLR0917 - one named hook per outside world
        self,
        info: LicenseInfo | None = None,
        activator: Callable[[str], tuple[str, str]] | None = None,
        manifest: Callable[[], dict[str, Any] | None] | None = None,
        installer: Callable[[dict[str, Any]], tuple[bool, str]] | None = None,
        packer: Callable[[], tuple[str, str]] | None = None,
        confirm: Callable[[str], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Build the screen and fill it with the design's licence."""
        super().__init__(parent)
        self.setObjectName("Canvas")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.info = info or LicenseInfo()
        self._activator = activator or (
            lambda path: read_licence_file(path, self.info.machine_fingerprint)
        )
        self._manifest = manifest or check_manifest
        self._installer = installer or (lambda _manifest: (False, "التوقيع مش مطابق"))
        self._packer = packer or (lambda: ("diag-2026-12-09.zip", "4.2 MB"))
        self._confirm = confirm
        self._mode = "light"
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.title_bar = TitleBar("الترخيص والدعم — الحساب", self)
        column.addWidget(self.title_bar)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        entries = (*NAV_ENTRIES, LICENSE_NAV)
        self.sidebar = SideNav(entries, "license", parent=self)
        body.addWidget(self.sidebar)
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.project = self._project_bar()
        main.addWidget(self.project)
        self.tabs = SectionTabs(("الترخيص", "التنشيط", "التحديثات", "الدعم"), 0, self)
        self.tabs.add_chip(LOCAL_CHIP)
        self.demo_chip = self.tabs.add_chip(DEMO_CHIP)
        main.addWidget(self.tabs)
        self.content = self._content()
        main.addWidget(self.content, 1)
        self.status = StatusStrip(
            (
                "التحقق محلي — مفيش اتصال مطلوب",
                "آخر فحص تحديث 13:20",
                "الأجهزة 2/3",
                "الترخيص: Professional · فعّال",
            ),
            self,
        )
        main.addWidget(self.status)
        body.addLayout(main, 1)
        column.addLayout(body, 1)
        self.sidebar.set_active_account("الاصول")
        self.show_licence(self.info)

    # ---------- the bars ----------
    def _project_bar(self) -> QWidget:
        """The bar that names the screen, the licence and its two commands."""
        from omni.ui.widgets.chrome import ProjectBar  # noqa: PLC0415 - one builder

        bar = ProjectBar(
            "الترخيص والدعم",
            f"Professional · مرخّص لـ {self.info.licensee} · جهازان من ثلاثة",
            "shield",
            self,
        )
        self.state_chip = bar.add_chip("فعّال", "ok")
        self.update_chip = bar.add_chip("إصدار 2.1.0 متاح", "warn")
        self.search = SearchField("⌕ ابحث في الإعدادات", bar)
        bar.add_left(self.search)
        self.check_button = QPushButton("فحص التحديثات", bar)
        self.check_button.setProperty("kind", "primary")
        self.check_button.clicked.connect(lambda _checked=False: self.check_updates())
        bar.add_left(self.check_button)
        self.support_button = QPushButton("حزمة الدعم", bar)
        self.support_button.clicked.connect(lambda _checked=False: self.build_support())
        bar.add_left(self.support_button)
        return bar

    def _content(self) -> QWidget:
        """The narrow column that acts and the wide column that states."""
        host = QWidget(self)
        row = QHBoxLayout(host)
        pad = metrics()["pad"]
        gap = metrics()["gap"]
        row.setContentsMargins(pad, pad, pad, pad)
        row.setSpacing(gap)
        narrow = QWidget(host)
        narrow.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.narrow_column = narrow
        left = QVBoxLayout(narrow)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(gap)
        self.activation = ActivationCard(self.info, narrow)
        self.activation.file_chosen.connect(self.activate)
        left.addWidget(self.activation)
        self.support = SupportCard(narrow)
        self.support.build_requested.connect(self.build_support)
        left.addWidget(self.support)
        self.demo = DemoCard(narrow)
        self.demo.toggled.connect(self.set_demo)
        left.addWidget(self.demo, 1)
        wide = QVBoxLayout()
        wide.setContentsMargins(0, 0, 0, 0)
        wide.setSpacing(gap)
        self.licence = LicenseCard(self.info, host)
        wide.addWidget(self.licence)
        self.flags = EditionFlagsCard(host)
        wide.addWidget(self.flags, 1)
        self.updates = UpdatesCard(host)
        self.updates.check_requested.connect(self.check_updates)
        self.updates.install_requested.connect(self.install_update)
        wide.addWidget(self.updates)
        row.addLayout(wide, 1)
        row.addWidget(narrow)
        return host

    def resizeEvent(self, event: object) -> None:  # noqa: N802 - Qt's event
        """Keep the activation column at the share of the width the design gives it."""
        width = self.content.width() - 2 * metrics()["pad"] - metrics()["gap"]
        self.narrow_column.setFixedWidth(max(240, int(width * COLUMN_SHARE)))
        super().resizeEvent(event)  # type: ignore[arg-type]

    # ---------- the licence ----------
    def show_licence(self, info: LicenseInfo) -> LicenseInfo:
        """Show one licence everywhere it appears on the screen."""
        self.info = info
        self.licence.set_info(info)
        self.state_chip.setText(
            {"licensed": "فعّال", "trial": "تجربة", "expired": "منتهي", "grace": "سماح"}.get(
                info.state, "غير معروف"
            )
        )
        self.state_chip.set_tone("ok" if info.state == "licensed" else "warn")
        self.status.set_facts(
            (
                "التحقق محلي — مفيش اتصال مطلوب",
                "آخر فحص تحديث 13:20",
                f"الأجهزة {info.seats_text()}",
                f"الترخيص: {info.edition} · {info.state_text()}",
            )
        )
        return info

    def set_state(self, state: str) -> LicenseInfo:
        """Put the licence in one of its states and hand the licence back."""
        info = LicenseInfo(**{**self.info.__dict__, "state": state})
        return self.show_licence(info)

    def days_left(self, today: date | None = None) -> int:
        """How many days of updates and support are left."""
        return self.info.days_left(today)

    # ---------- activation ----------
    def activate(self, path: str) -> str:
        """Check one licence file and show what the check answered."""
        code, message = self._activator(path)
        if code == ACTIVATED:
            renewed = LicenseInfo(**{**self.info.__dict__, "state": "licensed"})
            self.show_licence(renewed)
            self.activation.show_result("ok", message, Path(path).name)
            self.activated.emit(renewed)
            return code
        self.activation.show_result("bad", REFUSAL_TEXT.get(code, message), Path(path).name)
        return code

    def copy_fingerprint(self) -> str:
        """Put the fingerprint on the clipboard and hand it back."""
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415 - only on a click

        application = QApplication.instance()
        if application is not None:
            application.clipboard().setText(self.info.machine_fingerprint)
        return self.info.machine_fingerprint

    # ---------- updates ----------
    def check_updates(self) -> str:
        """Read the manifest once and show what it said."""
        manifest = self._manifest()
        if manifest is None:
            self.updates.show_state("offline")
            self.updates.set_last_check("آخر فحص: اليوم 13:20 · تعذّر")
            self.update_chip.setVisible(False)
            return "offline"
        latest = str(manifest.get("version", ""))
        if not latest or latest == "2.0.3":
            self.updates.show_state("current")
            self.update_chip.setVisible(False)
            return "current"
        lines = [str(item) for item in manifest.get("highlights", [])]
        self.updates.show_update(latest, int(manifest.get("size_mb", 0)), lines)
        self.update_chip.setText(f"إصدار {latest} متاح")
        self.update_chip.setVisible(True)
        self.update_found.emit(manifest)
        return "available"

    def install_update(self) -> str:
        """Verify and install the release the banner offers."""
        manifest = self._manifest() or {}
        ok, message = self._installer(manifest)
        if ok:
            self.updates.show_state("current", "اتثبّت التحديث — البرنامج هيعيد التشغيل")
            self.status.set_ready("التحديث اتثبّت")
            return "installed"
        self.updates.show_state("refused", message or "التوقيع مش مطابق")
        self.status.set_ready("التحديث اترفض")
        return "refused"

    # ---------- support ----------
    def build_support(self) -> str:
        """Build the support pack, then say what it holds."""
        self.support.set_building(True)
        try:
            name, size = self._packer()
        except OSError as error:
            self.support.set_building(False)
            self.support.set_error(f"تعذّر إنشاء الحزمة: {error}")
            return "error"
        self.support.set_building(False)
        self.support.set_last(name, size)
        self.status.set_ready("حزمة الدعم جاهزة")
        self.support_built.emit({"name": name, "size": size})
        return "built"

    # ---------- demo ----------
    def set_demo(self, on: bool) -> bool:
        """Turn demo mode on, asking first when the design asks."""
        if on and self._confirm is not None and not self._confirm("وضع العرض بيغيّر أسماء العملاء"):
            self.demo.set_demo(False)
            return False
        self.demo.set_demo(on)
        self.demo_chip.setText("وضع العرض مفعّل" if on else DEMO_CHIP)
        self.status.set_ready("وضع العرض مفعّل" if on else "جاهز")
        return on

    def demo_on(self) -> bool:
        """Whether demo mode is on now."""
        return self.demo.is_demo()

    # ---------- the theme ----------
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


def paint(screen: LicenseScreen, mode: str) -> LicenseScreen:
    """Paint one screen in one mode the way the application does."""
    screen.set_theme(mode)
    b_theme.repaint(screen)
    return screen
