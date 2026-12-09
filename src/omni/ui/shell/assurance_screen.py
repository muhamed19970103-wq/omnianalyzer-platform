"""شاشة الفحص والضمان: محرك الضمان على الجدول المفتوح، بنتائجه ومراجعه.

المحرك (`omni.assurance.engine.run_assurance`) بياخد اتصال DuckDB و`View` بيقول
كل عمود بيلعب أي دور. الشاشة دي بتقرأ أعمدة الجدول المفتوح، وتبني `View` من
الأسماء اللي تعرفها، وتنادي المحرك، وتعرض كل نتيجة بشدّتها ومرجعها.

العمود اللي مش معروف دوره ما بيتخمّنش: القاعدة اللي محتاجاه بتتخطى، والشاشة
بتقول كم قاعدة اشتغلت وكم اتخطت — لأن نتيجة «مفيش مشاكل» على قاعدة ما اشتغلتش
كذبة، مش نتيجة.
"""

from __future__ import annotations

from dataclasses import replace

from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from omni.assurance.engine import Finding, Severity, View, run_assurance, summarise
from omni.assurance.sampling import random_sample
from omni.branding.catalog import t
from omni.ui.components.base import TokenWidget
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable

__all__ = ["AssuranceScreen", "view_for"]

#: أسماء الأدوار بالإنجليزي، والأسماء العربية بتجي من الكتالوج (`t`) — نص الشاشة
#: كله من مكان واحد، ومفيش حرف عربي مكتوب بالإيد في الشاشة.
COLUMN_ROLES: dict[str, set[str]] = {
    "row": {"row"},
    "entry": {"entry", "journal"},
    "debit": {"debit"},
    "credit": {"credit"},
    "amount": {"amount", "value"},
    "account": {"account"},
    "document": {"document", "doc"},
    "document_date": {"document_date", "doc_date"},
    "posting_date": {"posting_date", "date"},
    "sequence": {"sequence", "seq", "serial"},
    "group": {"group"},
    "total": {"total"},
    "detail": {"detail"},
}


def role_aliases(role: str) -> set[str]:
    """أسماء العمود المقبولة للدور: الإنجليزي + اللي في الكتالوج."""
    names = set(COLUMN_ROLES.get(role, ()))
    listed = t(f"shell.assurance.roles.{role}")
    if listed and listed != f"shell.assurance.roles.{role}":
        names |= {part.strip() for part in listed.split(",") if part.strip()}
    return names


#: اسم العرض المؤقت اللي بيحمل أعمدة الجدول بأسماء لاتينية للمحرك.
ALIAS_VIEW = "omni_assurance_src"

#: حالة الشارة في مكتبة المكوّنات لكل شدّة: نفس كلمات المحرك، بلا ترجمة.
SEVERITY_STATES: dict[str, str] = {
    str(Severity.ERROR): "error",
    str(Severity.WARNING): "warning",
    str(Severity.NOTE): "note",
}

#: أعمدة جدول النتائج.
RESULT_HEADER_KEYS = (
    "shell.assurance.columns.severity",
    "shell.assurance.columns.rule",
    "shell.assurance.columns.title",
    "shell.assurance.columns.reference",
)


def view_for(columns: list[str] | tuple[str, ...], name: str = "src") -> View:
    """`View` من أسماء الأعمدة: كل دور بياخد أول عمود اسمه معروف."""
    found: dict[str, str] = {}
    for role in COLUMN_ROLES:
        names = {name.strip().lower() for name in role_aliases(role)}
        for column in columns:
            if str(column).strip().lower() in names:
                found[f"{role}_column"] = str(column)
                break
    return View(name=name, **found)


def _in_readers_words(finding: Any, aliases: dict[str, str]) -> Any:
    """One finding, with every role name replaced by the column it stands for."""
    text = finding.detail_ar
    for role, column in aliases.items():
        if column and column != role:
            text = text.replace(f"«{role}»", f"«{column}»")
    return replace(finding, detail_ar=text)


class AssuranceScreen(TokenWidget):
    """نتائج محرك الضمان على الجدول المفتوح، في كارت وجدول من نظام التصميم."""

    #: عدد النتائج بعد كل فحص، حتى تُحدَّث بطاقات الأرقام في الشِل.
    scan_finished = Signal(int)

    #: حجم العينة الافتراضي، والبذرة اللي بتتكتب على الشاشة — العينة من غير بذرة
    #: مكتوبة مش عينة: محدش يقدر يعيدها ولا يراجعها.
    SAMPLE_SIZE = 50
    SAMPLE_SEED = 20261209

    def __init__(self, theme_name: str = "light", parent: Any = None) -> None:
        """شاشة فارغة تقول إنها تنتظر جدولًا، ثم تُملأ بـ`set_source`."""
        super().__init__(theme_name, parent)
        self.setObjectName("assuranceScreen")
        self._findings: list[Finding] = []
        self._summary = ""
        self._rules_run = 0
        # «لم يُشغَّل» و«اتشغّل ومفيش ملاحظات» حالتان مختلفتان، وخلطهما يكذب على
        # القارئ: جدول فاضي بلون هادي يعني «كله تمام» وهو مش كذلك.
        self._ran = False
        self._source: tuple[Any, str] | None = None
        self._sample_indexes: tuple[int, ...] = ()
        self._sample_summary = ""

        self._card = Card(t("shell.assurance.title"), theme_name, self, stretch=False)
        self._summary_label = QLabel(t("shell.assurance.empty"), self._card)
        self._summary_label.setObjectName("CardSub")

        self._table = DataTable(
            columns=[
                Column("index", "", kind="index", align="center"),
                Column("severity", t("shell.assurance.columns.severity"), kind="status"),
                Column("rule", t("shell.assurance.columns.rule"), kind="text", align="start"),
                Column("title", t("shell.assurance.columns.title"), kind="text", align="start"),
                Column(
                    "reference", t("shell.assurance.columns.reference"), kind="text", align="start"
                ),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
        )

        self._run = Button(t("shell.assurance.run"), "primary", parent=self._card)
        self._run.clicked.connect(self.run_scan)

        # العينة: المحرك (`omni.assurance.sampling`) كان موجود ومفيش زرار بينده
        # عليه. الزرار ده بيسحب عينة عشوائية بالبذرة المكتوبة، ويعرض صفوفها.
        self._sample_button = Button(
            t("shell.assurance.sample.draw"), "secondary", parent=self._card
        )
        self._sample_button.setObjectName("AssuranceSample")
        self._sample_button.setEnabled(False)
        self._sample_button.clicked.connect(self.draw_sample)

        tools = QWidget(self._card)
        tools_row = QHBoxLayout(tools)
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(self.tokens.space["sm"])
        tools_row.addWidget(self._summary_label)
        tools_row.addStretch(1)
        tools_row.addWidget(self._sample_button)
        tools_row.addWidget(self._run)

        # الأدوات فوق والجدول بياخد الباقي: زرار فوق وسط الشاشة بيضيع.
        self._sample_table = DataTable(
            columns=[
                Column("index", t("shell.assurance.sample.columns.index"), kind="index", align="center"),
                Column("row", t("shell.assurance.sample.columns.row"), kind="text", align="center"),
                Column("key", t("shell.assurance.sample.columns.key"), kind="text", align="start"),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
        )
        self._sample_table.setVisible(False)

        # الأدوات فوق والجدول بياخد الباقي: زرار فوق وسط الشاشة بيضيع.
        self._card.body.addWidget(tools, 0)
        self._card.body.addWidget(self._table, 1)
        self._card.body.addWidget(self._sample_table, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
        )
        layout.addWidget(self._card)

    def has_run(self) -> bool:
        """Has a scan run against the table that is open now?

        The four cards above the table read the scan's own counts. Before a scan
        they showed four zeros, which reads as "the audit found nothing" when the
        truth is that it never ran.
        """
        return bool(self._ran)

    def findings(self) -> list[Finding]:
        """النتائج كما عرضتها الشاشة."""
        return list(self._findings)

    def roles_read(self) -> int:
        """كم دور عمود الشاشة عرفته على الجدول المفتوح (مش عدد القواعد)."""
        return self._rules_run

    def summary(self) -> str:
        """سطر الحصيلة: عدد النتائج بعدد الشدّات، وكم قاعدة اشتغلت."""
        return self._summary

    def set_source(self, connection: Any, source: str) -> int:
        """اربط الشاشة بالجدول المفتوح، وخلّي الفحص لحد ما المستخدم يطلبه.

        الفحص مش بيتشغّل لوحده: شاشة بتفتح على جدول فاضي شكلها «مفيش ملاحظات»،
        والحقيقة إن مفيش فحص اتشغّل. الحالتين دول بيتقالوا بكلمتين مختلفتين.
        """
        self._source = (connection, source)
        self._sample_button.setEnabled(True)
        self._sample_indexes = ()
        self._sample_summary = ""
        self._sample_table.set_rows([])
        self._sample_table.setVisible(False)
        self._ran = False
        self._findings = []
        self._rules_run = 0
        self._fill()
        return 0

    def sample_indexes(self) -> tuple[int, ...]:
        """أرقام الصفوف اللي اتسحبت في آخر عينة (من صفر)، زي ما الشاشة عرضتها."""
        return self._sample_indexes

    def sample_summary(self) -> str:
        """سطر العينة: حجمها، وطريقتها، وبذرتها، وبصمتها."""
        return self._sample_summary

    def draw_sample(self) -> int:
        """اسحب عينة عشوائية من الجدول المفتوح، واعرض صفوفها بالبذرة اللي اتسحبت بيها.

        العينة اللي مش مكتوب عليها طريقة وبذرة مش دليل: المراجع التاني ما يقدرش
        يعيدها. الشاشة بتكتب الطريقة والبذرة والبصمة في نفس السطر.
        """
        if self._source is None:
            self._sample_indexes = ()
            self._sample_summary = t("shell.assurance.empty")
            self._summary_label.setText(self._sample_summary)
            return 0
        connection, source = self._source
        population = int(connection.execute(f'SELECT count(*) FROM "{source}"').fetchone()[0])
        if population == 0:
            self._sample_indexes = ()
            self._sample_summary = t("shell.assurance.sample.empty")
            self._summary_label.setText(self._sample_summary)
            self._sample_table.setVisible(False)
            return 0
        size = min(self.SAMPLE_SIZE, population)
        sample = random_sample(size, population, seed=self.SAMPLE_SEED)
        columns = [str(row[0]) for row in connection.execute(f"DESCRIBE {source}").fetchall()]
        key = f'"{columns[0]}"' if columns else "NULL"
        wanted = ", ".join(str(index) for index in sample.indexes)
        rows = connection.execute(
            f"SELECT __rn, __key FROM (SELECT row_number() OVER () - 1 AS __rn, "
            f'{key} AS __key FROM "{source}") WHERE __rn IN ({wanted}) ORDER BY __rn'  # noqa: S608
        ).fetchall()
        self._sample_indexes = sample.indexes
        self._sample_summary = t(
            "shell.assurance.sample.summary",
            size=sample.size,
            population=population,
            seed=sample.seed,
            fingerprint=sample.fingerprint()[:12],
        )
        self._summary_label.setText(self._sample_summary)
        self._sample_table.set_rows(
            [
                {"index": position, "row": int(rn) + 1, "key": "" if value is None else str(value)}
                for position, (rn, value) in enumerate(rows, start=1)
            ]
        )
        self._sample_table.setVisible(True)
        return len(rows)

    def run_scan(self) -> int:
        """نفّذ المحرك على الجدول المفتوح، وأرجع عدد النتائج."""
        if self._source is None:
            self._summary = t("shell.assurance.empty")
            self._summary_label.setText(self._summary)
            return 0
        connection, source = self._source
        columns = [str(row[0]) for row in connection.execute(f"DESCRIBE {source}").fetchall()]
        view = view_for(columns, name=ALIAS_VIEW)
        aliases = {role.removesuffix("_column"): column for role, column in view.named().items()}
        if aliases:
            select = ", ".join(f'"{column}" AS {role}' for role, column in aliases.items())
            connection.execute(
                f"CREATE OR REPLACE TEMP VIEW {ALIAS_VIEW} AS "  # noqa: S608
                f'SELECT {select} FROM "{source}"'
            )
        aliased = View(name=ALIAS_VIEW, **{f"{role}_column": role for role in aliases})
        self._rules_run = len(aliases)
        try:
            findings = run_assurance(connection, aliased)
        except Exception:
            # A scan that cannot run used to leave the button doing nothing at
            # all, which reads as a broken button. The screen says what happened
            # and keeps the last good state off the table.
            self._ran = False
            self._findings = []
            self._summary = t("shell.assurance.scan_failed")
            self._summary_label.setText(self._summary)
            self.scan_finished.emit(0)
            return 0
        # The rules report the role they read ("amount"); the reader named that
        # column «المبلغ». Every finding is shown in the reader's own words.
        self._findings = [_in_readers_words(finding, aliases) for finding in findings]
        self._ran = True
        self._fill()
        self.scan_finished.emit(len(self._findings))
        return len(self._findings)

    def _fill(self) -> None:
        """اكتب الحصيلة واملأ الجدول."""
        counts = summarise(self._findings)
        self._table.setVisible(self._ran)
        self._run.setVisible(not self._ran)
        if not self._ran:
            self._summary = t("shell.assurance.not_run")
        elif self._findings:
            self._summary = t(
                "shell.assurance.summary",
                total=len(self._findings),
                errors=counts[Severity.ERROR],
                warnings=counts[Severity.WARNING],
                notes=counts[Severity.NOTE],
            )
        else:
            self._summary = t("shell.assurance.clean", roles=self._rules_run)
        self._summary_label.setText(self._summary)

        rows: list[dict[str, Any]] = []
        for index, finding in enumerate(self._findings, start=1):
            reference = finding.reference
            where = " · ".join(
                part
                for part in (
                    t("shell.assurance.reference.row", number=f"{reference.row + 1:,}")
                    if reference.row is not None
                    else "",
                    reference.column,
                    reference.key,
                    reference.amount,
                )
                if part
            )
            rows.append(
                {
                    "index": index,
                    "severity": SEVERITY_STATES.get(str(finding.severity), "note"),
                    "rule": finding.rule_id,
                    "title": finding.title_ar,
                    "reference": where or t("shell.assurance.reference.unknown"),
                }
            )
        self._table.set_rows(rows)
