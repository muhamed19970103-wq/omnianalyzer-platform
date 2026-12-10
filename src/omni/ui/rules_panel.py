"""سطح عرض نتائج تقييم القواعد، ووسم «غير معتمد» على أي نتيجة قاعدة لم تُراجع.

الحالة بتيجي من المحرك جاهزة (`RuleOutcome.approval` و`approval_flag`)، والشاشة
مابتحسبهاش: قاعدة اسمها `reviewed_by` فاضي معناها إن القاعدة نفسها ماتراجعتش،
والرقم اللي طالع منها مش رقم معتمد. الشاشة بتقرا الوسم من
`omni.rules.approval` زي ما التقرير بيقراه، فالاتنين بيقولوا نفس الكلمة.

حزم `fiscal` مالهاش نتيجة لكل قاعدة (بترجّع `Decimal`)، فعندها البانر على
مستوى الحزمة بس — `is_approved` و`approval_flag` على الحزمة نفسها.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from omni.branding.catalog import t
from omni.rules.approval import NOT_APPROVED_AR
from omni.rules.engine import PackEvaluation, RuleOutcome

__all__ = ["RulesPanel", "outcome_line"]

#: حالة القاعدة بالعربي. دي تسميات عرض، مش نص المنتج: نص «غير معتمد» نفسه بييجي
#: من `omni.rules.approval` ومش مكتوب هنا.
STATUS_AR: dict[str, str] = {
    "passed": "عدّت",
    "violated": "مخالفة",
    "skipped": "خارج السريان",
    "error": "تعذّر التقييم",
}

SEVERITY_AR: dict[str, str] = {
    "low": "منخفضة",
    "medium": "متوسطة",
    "high": "عالية",
    "critical": "حرجة",
}


def outcome_line(outcome: RuleOutcome) -> str:
    """سطر واحد لقاعدة واحدة: اسمها، وحالتها، ورسالتها، ووسمها لو مش معتمدة."""
    parts = [outcome.rule_id, STATUS_AR.get(str(outcome.status), str(outcome.status))]
    if outcome.severity is not None:
        parts.append(SEVERITY_AR.get(outcome.severity.value, outcome.severity.value))
    if outcome.message_ar:
        parts.append(outcome.message_ar)
    line = " · ".join(parts)
    # الوسم على أي نتيجة قاعدة لم تُراجع، مهما كانت حالتها: اللي عدّت برضه مش
    # معتمدة لو القاعدة نفسها ماتراجعتش.
    flag = outcome.approval_flag
    return f"{line} · {flag}" if flag else line


class RulesPanel(QFrame):
    """نتائج تقييم القواعد لسجل واحد، وبانر «غير معتمد» فوقها لما يلزم."""

    #: الارتفاع اللي السطور محتاجاه على العرض الحالي. الحاوية اللي حوالين اللوحة
    #: بتسمعه عشان تاخد قدّه بالظبط، ما تسيبش فراغ وما تقصّش سطر.
    height_needed = Signal(int)

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """An empty panel that fills itself from one evaluation."""
        super().__init__(parent)
        del theme_name  # الشكل من الورقة العامة؛ الويدجت مش بيحمل ثيم لوحده
        self.setObjectName("rulesPanel")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        # عنوان القسم: اللوحة بتتحط جوه كارت الفحص، والقارئ لازم يعرف إن السطور
        # اللي تحت مش نتايج الفحص نفسه.
        self.title = QLabel(t("shell.assurance.rules.title"), self)
        self.title.setObjectName("rulePanelTitle")
        self.banner = QLabel("", self)
        self.banner.setObjectName("ruleApprovalBanner")
        self.banner.setWordWrap(True)
        self.banner.setVisible(False)
        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(4)
        # الفراغ الزيادة بيتحط آخر اللوحة، مش بين السطور: السطور بتتقري كقايمة
        # واحدة، ولو الفراغ اتوزّع بينها بتتباعد وتبان مش قايمة.
        self.body_layout.addStretch(1)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        column.addWidget(self.title)
        column.addWidget(self.banner)
        column.addWidget(self.body, 1)
        self._rows: list[QLabel] = []

    # -- what the reader sees --------------------------------------------------

    def banner_text(self) -> str:
        """The words on the banner, empty when nothing is unapproved."""
        return self.banner.text()

    def is_banner_visible(self) -> bool:
        """Whether the banner is switched on.

        ``isHidden`` وليس ``isVisible``: البانر جوه بانل لسه ما اتحطش في نافذة،
        و``isVisible`` بيرجّع False لحد ما النافذة تظهر — والحالة دي بتخص
        البانر نفسه مش النافذة اللي شايلاه.
        """
        return not self.banner.isHidden()

    def row_texts(self) -> list[str]:
        """The line under each rule, in the order the engine reported it."""
        return [label.text() for label in self._rows]

    # -- filling it ------------------------------------------------------------

    def show_evaluation(self, evaluation: PackEvaluation) -> int:
        """Put one pack's outcomes on screen and hand back how many rules it showed.

        كل النتائج بتتعرض من ``evaluation.outcomes`` — اللي عدّت واللي وقعت —
        لأن ``RecordReport.to_dict()`` بيرجّع المخالفات والأخطاء بس، والقارئ
        محتاج يشوف اللي عدّت برضه عشان يعرف إن القاعدة اشتغلت.
        """
        self._set_banner(evaluation.approval_flag if not evaluation.is_approved else "")
        self._clear_rows()
        for outcome in evaluation.outcomes:
            self._add_row(outcome_line(outcome))
        self._fit_height()
        return len(evaluation.outcomes)

    def show_pack(self, pack: Any) -> int:
        """حزمة `fiscal`: بانر على مستوى الحزمة، ومفيش سطر لكل قاعدة.

        الحزم دي بترجّع `Decimal` مش كائنات نتيجة، فوسم لكل رقم مش موجود؛
        اللي موجود إن الحزمة نفسها معتمدة ولا لأ.
        """
        approved = bool(getattr(pack, "is_approved", True))
        self._set_banner("" if approved else str(getattr(pack, "approval_flag", NOT_APPROVED_AR)))
        self._clear_rows()
        self._fit_height()
        return 0

    def clear(self) -> None:
        """Take everything off the panel."""
        self._set_banner("")
        self._clear_rows()
        self.setMinimumHeight(0)

    def _fit_height(self) -> None:
        """الارتفاع على قد السطور.

        السطور ملفوفة (`setWordWrap`)، فأقل ارتفاع ليها قريب من الصفر والكارت
        بيضغطها ويقصّها. البانل بيقول ارتفاعه الحقيقي، والحاوية اللي حواليه
        (شاشة الضمان) هي اللي بتسكرول لو ماوسعش.
        """
        column = self.layout()
        if column is None:
            return
        column.activate()
        # الارتفاع بيتحسب على عرض اللوحة الحالي: السطور ملفوفة، فالعرض الضيّق
        # بيطوّلها. `sizeHint` بيفترض عرضًا واحد، وده اللي كان بيخلّي أقل ارتفاع
        # أكبر من الطول الحقيقي على شاشة واسعة.
        needed = column.heightForWidth(self.width()) if column.hasHeightForWidth() else None
        if not needed or needed <= 0:
            needed = self.sizeHint().height()
        self.setMinimumHeight(needed)
        self.height_needed.emit(needed)

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt's name
        """أعد حساب الارتفاع لما العرض يتغيّر، لأن السطور بتلف على العرض."""
        super().resizeEvent(event)
        self._fit_height()

    def _set_banner(self, text: str) -> None:
        self.banner.setText(text)
        self.banner.setVisible(bool(text))

    def _clear_rows(self) -> None:
        for label in self._rows:
            self.body_layout.removeWidget(label)
            # السطر بيتشال من الشجرة على طول قبل الحذف المؤجّل: `deleteLater`
            # لوحده بيسيبه مرسوم في مكانه لحد ما دورة الأحداث تلف، فالسطور
            # القديمة كانت بتتراكب مع الجديدة لما يتعرض تقييم ورا تقييم.
            label.hide()
            label.setParent(None)
            label.deleteLater()
        self._rows.clear()

    def _add_row(self, text: str) -> QLabel:
        label = QLabel(text, self.body)
        label.setObjectName("ruleOutcomeRow")
        label.setWordWrap(True)
        self.body_layout.insertWidget(self.body_layout.count() - 1, label)
        self._rows.append(label)
        return label
