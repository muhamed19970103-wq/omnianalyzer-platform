"""شاشة التحليل: ما في الجدول المفتوح فعلًا، لا نسخة من اللوحة.

اللوحة تعرض أرقامًا مختارة ومخططًا يُضغط عليه. هذه الشاشة تعرض الجدول نفسه:
صفوفه كما هي، في جدول يُقرأ ويُمرَّر، وفوقه سطر الحصيلة. وتحت الجدول لوحة
«تفاصيل الصف والمصدر»: لكل عمود نوعه، ونسبة الفراغ فيه، وعدد قيمه المختلفة،
وأكثر قيمه تكرارًا. ثم ارتباط أقوى عمودين رقميين، ثم الشواذ على حدود Tukey، ثم
ترتيب أكثر القيم ظهورًا في أول عمود نصي.

كل رقم هنا محسوب من `omni.analysis.profile.profile_frame` و
`omni.analysis.anomaly.iqr_flags` على نفس الإطار المعروض. لا رقم مكتوب بيد، ولا
صورة ملصقة: لو تغيّر الجدول تغيّر كل سطر في الشاشة.
"""

from __future__ import annotations

from typing import Any

import polars as pl
from PySide6.QtWidgets import (
    QLabel,
    QVBoxLayout,
)

from omni.analysis.anomaly import iqr_flags
from omni.analysis.profile import profile_frame
from omni.branding.catalog import t
from omni.ui.components.base import TokenWidget
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable

__all__ = ["AnalysisScreen"]

#: أقل عدد قيم يسمح بحساب حدود IQR؛ أقل من ذلك لا يكفي لحكم على شاذ.
MIN_FENCE_VALUES = 4

#: أقل عدد أعمدة رقمية يسمح بحساب ارتباط.
MIN_CORRELATION_COLUMNS = 2

#: مفاتيح كتالوج أعمدة جدول الأعمدة، بالترتيب الذي تُعرض به.
COLUMN_HEADER_KEYS = (
    "shell.analysis.columns.column",
    "shell.analysis.columns.kind",
    "shell.analysis.columns.nulls",
    "shell.analysis.columns.distinct",
    "shell.analysis.columns.top",
)

#: كم قيمة تُعرض في ترتيب أكثر القيم ظهورًا.
RANKING_SIZE = 5

#: كم شاذًا يُسمّى في الشاشة؛ الباقي يُعدّ فقط.
NAMED_ANOMALIES = 3


#: مفتاح عمود الترقيم في جدول الشاشة؛ مش عمود في الملف.
INDEX_COLUMN = "index"

class AnalysisScreen(TokenWidget):
    """تحليل الجدول المفتوح: توزيعات، ارتباط، شواذ، وترتيب."""

    def __init__(self, frame: Any = None, theme_name: str = "light", parent: Any = None) -> None:
        """شاشة فارغة تقول إنها تنتظر جدولًا، ثم تُملأ بـ`set_frame`."""
        super().__init__(theme_name, parent)
        self.setObjectName("analysisScreen")
        self._theme = theme_name
        self._frame = frame
        self._rows: list[tuple[str, str, str, str, str]] = []
        self._kinds: dict[str, str] = {}
        self._data_columns: list[str] = []
        self._anomalies: list[str] = []
        self._summary = ""
        self._correlation = ""

        # الجسم هو الجدول: stretch=False بتخلّي الكارت يسلّم المساحة للجسم.
        self._card = Card(t("shell.analysis.title"), theme_name, self, stretch=False)
        self._summary_label = QLabel(t("shell.analysis.empty"), self._card)
        self._summary_label.setObjectName("CardSub")

        # الجدول في وسط الشاشة هو بيانات الجدول المفتوح: صف لكل صف، زي التصميم.
        # تعريف الأعمدة مكانه لوحة «تفاصيل الصف والمصدر» تحت، مش هنا.
        self._table = DataTable(
            columns=[
                Column(
                    INDEX_COLUMN,
                    t("shell.analysis.columns.index"),
                    kind="number",
                    align="end",
                )
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
        )
        # الترقيم في التصميم عمود «#»، فرأس الجدول الرأسي بتاع Qt هيكرره.
        self._table.view.verticalHeader().setVisible(False)
        self._profile = DataTable(
            columns=[
                Column("column", t(COLUMN_HEADER_KEYS[0]), kind="text", align="start"),
                Column("kind", t(COLUMN_HEADER_KEYS[1]), kind="text", align="start"),
                Column("nulls", t(COLUMN_HEADER_KEYS[2]), kind="number"),
                Column("distinct", t(COLUMN_HEADER_KEYS[3]), kind="number", decimals=0),
                Column("top", t(COLUMN_HEADER_KEYS[4]), kind="text", align="start"),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=None,
        )
        self._correlation_label = QLabel("", self._card)
        self._correlation_label.setObjectName("CardSub")
        self._anomaly_label = QLabel("", self._card)
        self._anomaly_label.setObjectName("CardSub")
        self._ranking_label = QLabel("", self._card)
        self._ranking_label.setObjectName("CardSub")
        for label in (self._correlation_label, self._anomaly_label, self._ranking_label):
            label.setWordWrap(True)

        self._card.add(self._summary_label)
        self._card.add(self._table)

        # القراءة التحليلية (الارتباط والشواذ والترتيب) مكانها مع تفاصيل الأعمدة،
        # عشان الجدول ياخد الارتفاع كله زي التصميم.
        self._details = Card(t("shell.analysis.details.title"), theme_name, self, stretch=True)
        self._details.add(self._profile)
        self._details.add(self._correlation_label)
        self._details.add(self._anomaly_label)
        self._details.add(self._ranking_label)

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
        )
        self._layout.addWidget(self._card, 1)
        # لوحة التعريف بتاخد حد أقصى معروف، عشان جدول البيانات ياخد الباقي.
        self._details.setMaximumHeight(self.tokens.space["xl"] * 12)
        self._layout.addWidget(self._details, 0)

        if frame is not None:
            self.set_frame(frame)

    # -- ما تعرضه الشاشة، للاختبار وللقراءة -------------------------------

    def rows(self) -> list[tuple[str, str, str, str, str]]:
        """سطر لكل عمود: الاسم، النوع، نسبة الفراغ، القيم المختلفة، أكثر قيمة."""
        return list(self._rows)

    def data_rows(self) -> int:
        """كم صف بيانات مرسوم في جدول الشاشة الآن."""
        return self._table.view.model().rowCount() if self._table.view.model() else 0

    def data_columns(self) -> list[str]:
        """أعمدة الجدول المفتوح كما تُعرض في جدول الشاشة."""
        return list(self._data_columns)

    def anomalies(self) -> list[str]:
        """الشواذ المسمّاة، بوصف كل واحد منها."""
        return list(self._anomalies)

    def summary(self) -> str:
        """سطر الحصيلة: عدد الصفوف والأعمدة والتكرار."""
        return self._summary

    def correlation(self) -> str:
        """سطر الارتباط بين أقوى عمودين رقميين، أو سبب غيابه."""
        return self._correlation

    def ranking(self) -> str:
        """سطر ترتيب أكثر القيم ظهورًا في أول عمود نصي."""
        return self._ranking_label.text()

    def set_source(self, connection: Any, source: str) -> int:
        """اقرأ الجدول المفتوح من اتصاله، ثم احسب عليه.

        هذا هو مسار الشاشة الحقيقي: نفس الاتصال ونفس العرض الذي يقرأ منه
        الجدول المعروض، فلا يمكن أن تعرض الشاشة رقمًا عن جدول آخر.
        """
        frame = connection.execute(f"SELECT * FROM {source}").pl()  # noqa: S608 - source is an identifier
        return self.set_frame(frame)

    # -- الحساب ----------------------------------------------------------

    def set_frame(self, frame: Any) -> int:
        """أعد حساب كل سطر من الإطار المعطى، وأرجع عدد أسطر الأعمدة."""
        self._frame = frame
        if frame is None:
            self._rows, self._anomalies = [], []
            self._summary, self._correlation = "", ""
            self._summary_label.setText(t("shell.analysis.empty"))
            self._correlation_label.setText("")
            self._anomaly_label.setText("")
            self._ranking_label.setText("")
            self._rebuild_table()
            return 0

        profile = profile_frame(frame)
        self._kinds = {column.name: column.kind for column in profile.profiles}
        self._summary = t(
            "shell.analysis.summary",
            rows=f"{profile.rows:,}",
            columns=profile.columns,
            duplicates=f"{profile.duplicate_rows:,}",
        )
        self._rows = [
            (
                column.name,
                column.kind,
                f"{column.null_share:.0%}",
                str(column.distinct),
                column.top_values[0][0] if column.top_values else "—",
            )
            for column in profile.profiles
        ]
        self._correlation = self._correlate(frame, profile)
        self._anomalies = self._find_anomalies(frame, profile)

        self._summary_label.setText(self._summary)
        self._correlation_label.setText(self._correlation)
        self._anomaly_label.setText(
            " · ".join(self._anomalies)
            if self._anomalies
            else t("shell.analysis.anomalies.none")
        )
        self._ranking_label.setText(self._rank(profile))
        self._rebuild_table()
        return len(self._rows)

    def _numeric_columns(self, profile: Any) -> list[str]:
        """أسماء الأعمدة الرقمية، بترتيب ظهورها في الجدول."""
        return [
            column.name
            for column in profile.profiles
            if column.kind in {"numeric", "money"}
        ]

    def _correlate(self, frame: Any, profile: Any) -> str:
        """أقوى ارتباط بين عمودين رقميين، بالأسماء لا بالأرقام فقط."""
        numeric = self._numeric_columns(profile)
        if len(numeric) < MIN_CORRELATION_COLUMNS:
            return t("shell.analysis.correlation.needs_two")
        best: tuple[float, str, str] | None = None
        for index, first in enumerate(numeric):
            for second in numeric[index + 1 :]:
                try:
                    value = frame.select(
                        pl.corr(frame[first].cast(float), frame[second].cast(float))
                    ).item()
                except (pl.exceptions.ComputeError, pl.exceptions.InvalidOperationError):
                    # عمود لا يقبل التحويل إلى رقم لا يدخل في الارتباط.
                    continue
                if value is None:
                    continue
                strength = abs(float(value))
                if best is None or strength > abs(best[0]):
                    best = (float(value), first, second)
        if best is None:
            return t("shell.analysis.correlation.not_enough")
        value, first, second = best
        return t(
            "shell.analysis.correlation.value",
            first=first,
            second=second,
            value=f"{value:+.2f}",
        )

    def _find_anomalies(self, frame: Any, profile: Any) -> list[str]:
        """شواذ IQR لكل عمود رقمي، مع اسم العمود."""
        found: list[str] = []
        for name in self._numeric_columns(profile):
            values = [float(value) for value in frame[name].drop_nulls().to_list()]
            if len(values) < MIN_FENCE_VALUES:
                continue
            try:
                flags = iqr_flags(values)
            except ValueError:
                continue
            for flag in flags[:NAMED_ANOMALIES]:
                # جملة عربية، لا نص الاستثناء الإنجليزي: القارئ يقرأ «القيمة 900
                # خارج الحد» لا `value 900 is 885.812 outside the fence`.
                found.append(
                    t(
                        "shell.analysis.anomaly",
                        name=name,
                        value=f"{flag.value:g}",
                        distance=f"{flag.score:.2f}",
                    )
                )
        return found

    def _rank(self, profile: Any) -> str:
        """أكثر القيم ظهورًا في أول عمود نصي، بعددها."""
        for column in profile.profiles:
            if column.kind != "text" or not column.top_values:
                continue
            ranked = " · ".join(
                f"{value} ({count})" for value, count in column.top_values[:RANKING_SIZE]
            )
            return t("shell.analysis.ranking", column=column.name, ranked=ranked)
        return t("shell.analysis.ranking.none")

    def _rebuild_table(self) -> None:
        """ارسم بيانات الجدول المفتوح، واملأ لوحة تفاصيل الأعمدة."""
        self._rebuild_data()
        keys = ("column", "kind", "nulls", "distinct", "top")
        self._profile.set_rows(
            [
                dict(zip(keys, cells, strict=False))
                for cells in self._rows
            ]
        )

    def _rebuild_data(self) -> None:
        """جدول الشاشة: صف لكل صف في الجدول المفتوح، وعمود لكل عمود فيه."""
        frame = self._frame
        if frame is None or not len(frame):
            self._data_columns = []
            self._table.set_columns(
                [
                    Column(
                        INDEX_COLUMN,
                        t("shell.analysis.columns.index"),
                        kind="number",
                        align="end",
                    )
                ]
            )
            self._table.set_rows([])
            return
        numeric = {
            name for name, kind in self._kinds.items() if kind in {"numeric", "money"}
        }
        columns = [Column(INDEX_COLUMN, t("shell.analysis.columns.index"), kind="index")]
        for position, name in enumerate(frame.columns):
            columns.append(
                Column(
                    f"c{position}",
                    str(name),
                    kind="number" if name in numeric else "text",
                    align="end" if name in numeric else "start",
                )
            )
        self._data_columns = [str(name) for name in frame.columns]
        self._table.set_columns(columns)
        self._table.set_rows(
            [
                [row_number, *list(values)]
                for row_number, values in enumerate(frame.rows(), start=1)
            ]
        )
