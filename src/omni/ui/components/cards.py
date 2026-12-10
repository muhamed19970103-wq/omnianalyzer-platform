"""A titled surface that groups related content."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from omni.ui import b_theme
from omni.ui.components import design
from omni.ui.components.base import TokenFrame


class Card(TokenFrame):
    """A frame with an optional title and a body layout to fill."""

    def __init__(
        self,
        title: str = "",
        theme_name: str = "light",
        parent: QWidget | None = None,
        stretch: bool = True,
        header: bool = False,
    ) -> None:
        """Build an empty card with an optional title.

        `stretch` keeps the trailing spacer that pins the body to the top; a card
        whose body is a table that should fill the height passes False.

        `header` gives the card the design's own header row: a band as tall as
        ``card_header_h`` with the title at the right, room for tools at the
        left, and a hairline under it. Screens that have not been merged yet
        keep the plain title so their layout does not move under them.
        """
        super().__init__(theme_name, parent)
        self.setObjectName("Card")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._has_header = header
        self.heading = QLabel(title, self)
        self.heading.setObjectName("CardTitle")
        self.heading.setVisible(bool(title))
        # سطر العنوان مايتضغطش: ارتفاعه على قد خطه. الكارت المضغوط كان بيعصّر
        # السطر، فحروف العربي اللي بتطلع فوق سطر الأسماء بتتقصّ من فوق.
        self.heading.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.head_left: QHBoxLayout | None = None
        self.header_band: QFrame | None = None

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        if header:
            column.addWidget(self._build_header())
            pad = design.space("2_5")
            # ظل الكارت من توكن `shadow.card`. الستايل شيت مابيرسمش ظل،
            # فبيترسم بتأثير Qt وبيتحفظ على الكارت عشان مايتجمّعش.
            effect = b_theme.shadow("card")
            if effect is not None:
                self.card_shadow = effect
                self.setGraphicsEffect(effect)
        else:
            pad = self.tokens.space["md"]
            # عنوان الكارت من غير رأس: كان ملزوق في الحد العلوي بالظبط، وخط
            # عربي بيطلع فوق سطر الأسماء فبيتقصّ نصّه، وأول عنصر في الجسم
            # بيلمسه. البادينج هنا نفس بادينج الجسم أفقيًا، وأقل شوية فوق.
            self.heading.setContentsMargins(pad, design.space("2_5"), pad, 0)
            # العنوان كان ابن للكارت بس **مش في التخطيط**: بيترسم في (0، 0) و
            # الجسم بيبدأ فوقه، فأول عنصر جواه بيلمسه وبيغطّي حروفه. دلوقتي ليه
            # سطره فوق الجسم.
            column.addWidget(self.heading)
        self._body_widget = QWidget(self)
        self.body = QVBoxLayout(self._body_widget)
        self.body.setContentsMargins(pad, pad, pad, pad)
        self.body.setSpacing(self.tokens.space["sm"])
        # جسم الكارت بياخد المساحة الزيادة لما الكارت نفسه مخصّص إنه يتمدد؛
        # من غير كده الجدول جواه بيقعد على ارتفاع محتواه ويسيب فراغ تحته.
        # الجسم بياخد المساحة الزيادة عشان الكارت يتمدد؛ الفراغ اللي جوه الجسم
        # هو اللي بيثبّت المحتوى فوق، مش جسم بارتفاع محتواه.
        column.addWidget(self._body_widget, 1)
        # الفراغ بيتحط آخر الجسم، والودجات بتتحط قبله: لو اتحط في البداية
        # بيزق المحتوى لتحت ويبان الكارت فاضي من فوق.
        self._top_pinned = stretch
        if stretch:
            self.body.addStretch(1)

    def _build_header(self) -> QFrame:
        """The design's header row: tools at the left, the title at the right."""
        band = QFrame(self)
        band.setObjectName("CardHeader")
        band.setFixedHeight(design.metric("card_header_h"))
        head = QHBoxLayout(band)
        pad = design.space("2_5")
        head.setContentsMargins(pad, 0, pad, 0)
        head.setSpacing(design.space("1_5"))
        self.head_left = QHBoxLayout()
        self.head_left.setContentsMargins(0, 0, 0, 0)
        self.head_left.setSpacing(design.space("1_5"))
        # العنوان بيتنقل من الجذر للرأس؛ اللي بيتبني على طول الشاشة بيقرا
        # `card.heading` في الحالتين.
        self.heading.setParent(band)
        # الترتيب بيتبع اتجاه الكارت: في العربي العنوان أول (فيتحط على اليمين)
        # والأدوات آخر، وفي الإنجليزي العكس. تبديل ثابت كان هيكسر واجهة منهم.
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            head.addWidget(self.heading)
            head.addStretch(1)
            head.addLayout(self.head_left)
        else:
            head.addLayout(self.head_left)
            head.addStretch(1)
            head.addWidget(self.heading)
        self.header_band = band
        return band

    def set_title(self, title: str) -> None:
        """غيّر عنوان الكارت بعد بنائه، وأخفِه لو بقى فاضيًا."""
        self.heading.setText(title)
        self.heading.setVisible(bool(title))

    def add_header_widget(self, widget: QWidget) -> QWidget:
        """Put a control at the left end of the header and hand it back."""
        if self.head_left is None:
            raise RuntimeError("this card has no header row; pass header=True")
        self.head_left.addWidget(widget)
        return widget

    def add(self, widget: QWidget) -> QWidget:
        """Put one widget in the card body and hand it back."""
        if self._top_pinned:
            self.body.insertWidget(self.body.count() - 1, widget)
        else:
            self.body.addWidget(widget)
        return widget
