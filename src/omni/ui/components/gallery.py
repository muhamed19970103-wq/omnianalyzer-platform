"""One screen that shows every component in every state and theme."""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from omni.ui.components.alerts import Alert
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.fields import Field, SelectField, Switch
from omni.ui.components.states import EmptyState, Skeleton


class StyleGallery(QWidget):
    """Every component, grouped by family, painted with one theme."""

    def __init__(self, theme_name: str = "light", parent: QWidget | None = None) -> None:
        """Lay out one card per component family."""
        super().__init__(parent)
        self.setObjectName("styleGallery")
        self.theme_name = theme_name
        self.buttons: list[Button] = []
        self.badges: list[Badge] = []
        self.alerts: list[Alert] = []
        self.fields: list[Field] = []
        grid = QGridLayout(self)
        grid.setSpacing(16)

        buttons = Card("الأزرار", theme_name)
        for kind in ("primary", "secondary", "ghost", "danger"):
            button = Button(f"زر {kind}", kind=kind, parent=buttons)
            self.buttons.append(button)
            buttons.add(button)
        grid.addWidget(buttons, 0, 0)

        badges = Card("الشارات", theme_name)
        for tone in ("neutral", "success", "warning", "danger", "info"):
            badge = Badge(f"حالة {tone}", tone=tone, parent=badges)
            self.badges.append(badge)
            badges.add(badge)
        grid.addWidget(badges, 0, 1)

        alerts = Card("التنبيهات", theme_name)
        for tone in ("info", "success", "warning", "danger"):
            alert = Alert(f"رسالة بنبرة {tone}", tone=tone, theme_name=theme_name, parent=alerts)
            self.alerts.append(alert)
            alerts.add(alert)
        grid.addWidget(alerts, 0, 2)

        form = Card("الحقول", theme_name)
        field = Field("اسم الحساب", "مثال: الصندوق العام", theme_name=theme_name, parent=form)
        field.set_error("الحقل مطلوب")
        self.fields.append(field)
        form.add(field)
        form.add(SelectField("العملة", ["EGP", "USD", "EUR"], theme_name=theme_name, parent=form))
        form.add(Switch("إظهار الأرقام الجدولية", True, form))
        grid.addWidget(form, 1, 0)

        states = Card("الحالات الفارغة", theme_name)
        states.add(
            EmptyState(
                "لا توجد بيانات بعد",
                "استورد ملفاً أو ابدأ بمشروع نموذجي.",
                "استيراد ملف",
                theme_name=theme_name,
                parent=states,
            )
        )
        states.add(Skeleton(3, theme_name=theme_name, parent=states))
        grid.addWidget(states, 1, 1)

        typography = Card("الطباعة", theme_name)
        for key in ("headline", "title", "body", "caption"):
            label = QLabel(f"{key}: المحلل الاحترافي 1,234.56", typography)
            label.setObjectName(f"type-{key}")
            typography.add(label)
        grid.addWidget(typography, 1, 2)
