"""شاشة الفحص والضمان: محرك الضمان على الجدول المفتوح، بنتائجه ومراجعه.

المحرك (`omni.assurance.engine.run_assurance`) بياخد اتصال DuckDB و`View` بيقول
كل عمود بيلعب أي دور. الشاشة دي بتقرأ أعمدة الجدول المفتوح، وتبني `View` من
الأسماء اللي تعرفها، وتنادي المحرك، وتعرض كل نتيجة بشدّتها ومرجعها.

العمود اللي مش معروف دوره ما بيتخمّنش: القاعدة اللي محتاجاه بتتخطى، والشاشة
بتقول كم قاعدة اشتغلت وكم اتخطت — لأن نتيجة «مفيش مشاكل» على قاعدة ما اشتغلتش
كذبة، مش نتيجة.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from decimal import Decimal
from typing import Any, Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from omni.assurance.engine import (
    MAX_FINDINGS_PER_RULE,
    Finding,
    Severity,
    View,
    run_assurance,
    summarise,
)
from omni.assurance.sampling import random_sample
from omni.assurance.signoff import SignoffError, is_reviewed
from omni.branding.catalog import t
from omni.branding.counts import count_of
from omni.branding.money import money_text
from omni.core.sql_ident import quote_name
from omni.fiscal.money import as_decimal
from omni.fiscal.vat import INVOICES, LEDGER, RETURN, ThreeWayVat, VatDoc, reconcile_three_way
from omni.fiscal.vat_sources import SourceChoice, VatProposal, detect_sources
from omni.format.numbers import number_text
from omni.ui.components.base import TokenWidget
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable
from omni.ui.components.fields import SelectField
from omni.ui.rules_panel import RulesPanel

__all__ = ["AssuranceScreen", "VatSource", "view_for"]

#: أسماء الأدوار بالعربي، من الكتالوج — نفس أسماء أعمدة الجدول.
VAT_ROLE_KEYS: Final[dict[str, str]] = {
    "ledger": "shell.assurance.vat.columns.ledger",
    "return": "shell.assurance.vat.columns.filed",
    "invoices": "shell.assurance.vat.columns.invoices",
}


@dataclass(frozen=True)
class VatSource:
    """مصدر واحد من التلاتة: العرض اللي فيه الأرقام، وأعمدة الفترة والضريبة."""

    #: اسم العرض (جدول أو استعلام) اللي بيتقرأ منه.
    view: str
    #: عمود الفترة اللي بيتجمّع عليه (`2026-01`، `Q1`، إلخ).
    period_column: str
    #: عمود قيمة الضريبة.
    vat_column: str
    #: عمود الصافي — اختياري، وما بيأثرش على المطابقة (اللي بتقارن الضريبة).
    net_column: str | None = None
    #: عمود الفترة تاريخ كامل؟ بيتجمّع على الشهر، وإلا على قيمته زي ما هي.
    period_is_date: bool = False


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

#: أدوار المحرك: أسماء الحقول اللي القواعد بتقراها، من غير لاحقة `_column`.
#: الدور الداخلي بيتحوّل لاسم العمود اللي القارئ شايفه؛ الاسم اللي القارئ كتبه
#: بنفسه مش دور، فبيفضل زي ما هو.
ROLE_NAMES: Final[frozenset[str]] = frozenset(
    field.name.removesuffix("_column") for field in fields(View)
)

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
    found: dict[str, Any] = {}
    for role in COLUMN_ROLES:
        names = {name.strip().lower() for name in role_aliases(role)}
        for column in columns:
            if str(column).strip().lower() in names:
                found[f"{role}_column"] = str(column)
                break
    return View(name=name, **found)


def _in_readers_words(finding: Any, aliases: dict[str, str]) -> Any:
    """One finding, with every role name replaced by the column it stands for.

    The reference line carries a role too ("amount", "posting_date"), and it
    used to be printed exactly as the rule wrote it: an English key the reader
    never typed, next to a number without the thousands separator every other
    number in the program has. Both now come out the way the reader sees them.
    """
    text = finding.detail_ar
    for role, column in aliases.items():
        if column and column != role:
            text = text.replace(f"«{role}»", f"«{column}»")
    reference = getattr(finding, "reference", None)
    if reference is None:
        return replace(finding, detail_ar=text)
    column = _reference_column(reference.column, aliases)
    # The engine writes money and nothing else into `amount`, always with two
    # decimals, so the money shape is the right one even when the reader's own
    # name for the column carries no money word.
    amount = (
        money_text(reference.amount, column=column or t("shell.cross_source.amount_column_default"))
        if reference.amount
        else ""
    )
    return replace(
        finding, detail_ar=text, reference=replace(reference, column=column, amount=amount)
    )


def _rule_words(finding: Any) -> str:
    """اسم القاعدة بالعربي، مش الكود اللي بيكتبه المطوّر.

    العمود ده كان بيطبع `SINGLE_SIDED_ENTRY` و`UNBALANCED_ENTRY` للقارئ. الكود
    مالوش معنى برّه الكود، والاسم العربي موجود في النتيجة نفسها. كود مالوش اسم
    بيتشال بدل ما يتطبع بالإنجليزي.
    """
    title = str(getattr(finding, "title_ar", "") or "").strip()
    if title:
        return title
    rule_id = str(getattr(finding, "rule_id", "") or "")
    return "" if rule_id.isascii() else rule_id


def _note_words(finding: Any) -> str:
    """الملاحظة نفسها: اللي القاعدة كتبته عن الصف.

    كانت بتعيد اسم القاعدة، فلما الاسم بقى عربي كان هيظهر مرتين في صف واحد.
    الشرح هو اللي بيتكتب، والاسم لو الشرح فاضي.
    """
    detail = str(getattr(finding, "detail_ar", "") or "").strip()
    return detail or _rule_words(finding)


def _reference_column(column: str, aliases: dict[str, str]) -> str:
    """اسم العمود اللي القارئ سمّاه، أو لا شيء.

    القاعدة بتشير للدور اللي قراه («amount»، «posting_date») والقارئ عمره ما
    كتب الكلمات دي: الدور الداخلي بيتحوّل لاسم العمود اللي القارئ شايفه، ولو
    مالوش اسم بيتشال بدل ما يظهر بالإنجليزي. الاسم اللي القارئ كتبه بنفسه —
    عربي أو إنجليزي — بيفضل زي ما هو، لأنه مش دور من أدوار المحرك.
    """
    if not column:
        return ""
    if column in ROLE_NAMES:
        return aliases.get(column, "")
    return column


#: أطول ارتفاع لحاوية نتايج القواعد جوه كارت الفحص. اللي أطول منها بيتسكرول.
RULES_MAX_HEIGHT = 240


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
                Column("severity", t("shell.assurance.columns.severity"), kind="status", width=96),
                Column(
                    "rule", t("shell.assurance.columns.rule"), kind="text", align="start", width=150
                ),
                # الملاحظة هي اللي فيها الأرقام، فبتاخد اللي فاضل من العرض. لما
                # كانت بتتساوى مع الأعمدة التانية كان المبلغ بيتقصّ عند حدّها.
                Column(
                    "title",
                    t("shell.assurance.columns.title"),
                    kind="text",
                    align="start",
                    prose=True,
                ),
                Column(
                    "reference",
                    t("shell.assurance.columns.reference"),
                    kind="text",
                    align="start",
                    width=220,
                ),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
            label=t("shell.assurance.title"),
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
                Column(
                    "index", t("shell.assurance.sample.columns.index"), kind="index", align="center"
                ),
                Column("row", t("shell.assurance.sample.columns.row"), kind="text", align="center"),
                Column("key", t("shell.assurance.sample.columns.key"), kind="text", align="start"),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._card,
            label=t("shell.assurance.sample.title"),
        )
        self._sample_table.setVisible(False)

        # الأدوات فوق والجدول بياخد الباقي: زرار فوق وسط الشاشة بيضيع.
        # نتايج تقييم القواعد بتتحط جوه كارت الفحص نفسه، تحت النتايج وفوق جدول
        # العينة: كارت تالت كان بياخد مساحة من كارت ض.ق.م على الشاشات القصيرة
        # (عنوانه بيتقصّ). الحاوية بتسكرول جواها بس، عشان الحزمة الطويلة ما
        # تبلعش الشاشة كلها.
        self.rules = RulesPanel(theme_name, self._card)
        self.rules_host = QScrollArea(self._card)
        self.rules_host.setObjectName("rulesHost")
        self.rules_host.setWidgetResizable(True)
        self.rules_host.setWidget(self.rules)
        self.rules_host.setVisible(False)
        # الحاوية بتاخد قدّ السطور بالظبط، وبسقف لما الحزمة تطول.
        self.rules.height_needed.connect(self._fit_rules_host)

        self._card.body.addWidget(tools, 0)
        self._card.body.addWidget(self._table, 1)
        self._card.body.addWidget(self.rules_host, 0)
        self._card.body.addWidget(self._sample_table, 1)

        self._build_vat_card(theme_name)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
            self.tokens.space["md"],
        )
        layout.addWidget(self._card)
        layout.addWidget(self._vat_card)

    def show_signoff_note(self) -> None:
        """سطر هادي على كارت ض.ق.م لما تسجيل الحزمة لسه ما اتراجعش من خبير.

        المصدر سجل `docs/signoff/tax-eg-vat.md` عن طريق `omni.assurance.signoff`؛
        الشاشة ما بتخترعش الحالة، وبتسيب السطر ظاهر لو التسجيل مش مقروء.
        """
        try:
            reviewed = is_reviewed("tax-eg-vat")
        except SignoffError:
            reviewed = False
        self._vat_signoff.setText("" if reviewed else t("shell.signoff.unreviewed"))
        self._vat_signoff.setVisible(not reviewed)

    def show_rules(self, evaluation: Any) -> int:
        """اعرض نتائج تقييم القواعد لسجل واحد، وارجّع عدد النتايج اللي اتعرضت.

        الوسم على كل نتيجة قاعدة لم تُراجع بييجي من المحرك
        (`RuleOutcome.approval_flag`)، والشاشة مش بتحسبه.
        """
        count = self.rules.show_evaluation(evaluation)
        self._fit_rules_host(self.rules.minimumHeight())
        self.rules_host.setVisible(True)
        return count

    def _fit_rules_host(self, needed: int = 0) -> None:
        """الحاوية على قد سطور اللوحة، وبسقف: اللي أطول منه بيتسكرول جواها."""
        if not needed:
            needed = self.rules.minimumHeight() or self.rules.sizeHint().height()
        self.rules_host.setFixedHeight(min(max(needed, 0), RULES_MAX_HEIGHT))

    def _build_vat_card(self, theme_name: str) -> None:
        """كارت مطابقة ض.ق.م الثلاثية: تلات مصادر، جدول فترات، وزرار «طابق»."""
        # مطابقة ض.ق.م الثلاثية: `fiscal.vat.reconcile_three_way` كان مكتوب
        # ومفيش حد بينده عليه. الكارت ده بياخد تلات مصادر (دفاتر، إقرار، فواتير)
        # ويوري الفرق فترة بفترة، أو يقول «مطابق» لما مفيش فرق.
        self._vat_sources: tuple[VatSource, VatSource, VatSource] | None = None
        self._vat_result: ThreeWayVat | None = None
        self._vat_card = Card(t("shell.assurance.vat.title"), theme_name, self, stretch=False)
        self._vat_summary = QLabel(t("shell.assurance.vat.empty"), self._vat_card)
        self._vat_summary.setObjectName("CardSub")
        self._vat_signoff = QLabel("", self._vat_card)
        self._vat_signoff.setObjectName("CardSub")
        self._vat_signoff.setWordWrap(True)

        self._vat_table = DataTable(
            columns=[
                Column(
                    "period",
                    t("shell.assurance.vat.columns.period"),
                    kind="text",
                    align="start",
                ),
                Column(
                    "ledger",
                    t("shell.assurance.vat.columns.ledger"),
                    kind="text",
                    align="end",
                ),
                Column(
                    "filed",
                    t("shell.assurance.vat.columns.filed"),
                    kind="text",
                    align="end",
                ),
                Column(
                    "invoices",
                    t("shell.assurance.vat.columns.invoices"),
                    kind="text",
                    align="end",
                ),
                Column(
                    "difference",
                    t("shell.assurance.vat.columns.difference"),
                    kind="text",
                    align="end",
                ),
                # كلمة مش شارة: `kind="status"` بيرسم شارات التطبيق المعروفة بس،
                # وأي حالة تانية بتطلع خانة فاضية — «مطابق» و«فرق» مش منهم.
                Column(
                    "state",
                    t("shell.assurance.vat.columns.state"),
                    kind="text",
                    align="center",
                ),
            ],
            rows=[],
            mode=theme_name,
            page_size=50,
            parent=self._vat_card,
            label=t("shell.assurance.vat.title"),
        )
        self._vat_table.setObjectName("AssuranceVatTable")
        self._vat_table.setVisible(False)

        # سطر بيقول اختار إيه بالاسم، وتلات قوائم يغيّر منها. من غير شاشة
        # جديدة: القرار جوه الكارت اللي بيعرض نتيجته.
        self._vat_choice = QLabel(t("shell.assurance.vat.empty"), self._vat_card)
        self._vat_choice.setObjectName("CardSub")
        self._vat_choice.setWordWrap(True)
        self._vat_proposal: VatProposal | None = None
        #: الأدوار الناقصة من آخر قراءة للقوائم — الرسالة بتفضل تقولها بالاسم.
        self._vat_missing: list[str] = []
        self._vat_choices: dict[str, SelectField] = {}
        self._vat_candidates: dict[str, dict[str, SourceChoice]] = {}
        self._vat_selects = QWidget(self._vat_card)
        selects_row = QHBoxLayout(self._vat_selects)
        selects_row.setContentsMargins(0, 0, 0, 0)
        selects_row.setSpacing(self.tokens.space["sm"])
        for role in ("ledger", "return", "invoices"):
            field = SelectField(
                t(VAT_ROLE_KEYS[role]),
                [t("shell.assurance.vat.none")],
                theme_name,
                parent=self._vat_selects,
            )
            field.setObjectName(f"AssuranceVatSelect_{role}")
            field.combo.currentIndexChanged.connect(self._apply_vat_choices)
            self._vat_choices[role] = field
            selects_row.addWidget(field, 1)

        self._vat_run = Button(t("shell.assurance.vat.run"), "secondary", parent=self._vat_card)
        self._vat_run.setObjectName("AssuranceVatRun")
        # قبل ما تتحط المصادر التلاتة، الزرار ما بيعملش حاجة — و«مطابق» على
        # مصدر ناقص أسوأ من زرار مقفول.
        self._vat_run.setEnabled(False)
        self._vat_run.clicked.connect(self.run_vat_three_way)

        vat_tools = QWidget(self._vat_card)
        vat_row = QHBoxLayout(vat_tools)
        vat_row.setContentsMargins(0, 0, 0, 0)
        vat_row.setSpacing(self.tokens.space["sm"])
        vat_row.addWidget(self._vat_summary)
        vat_row.addStretch(1)
        vat_row.addWidget(self._vat_run)

        self._vat_card.body.addWidget(vat_tools, 0)
        self._vat_card.body.addWidget(self._vat_signoff, 0)
        self._vat_card.body.addWidget(self._vat_selects, 0)
        self._vat_card.body.addWidget(self._vat_choice, 0)
        self._vat_card.body.addWidget(self._vat_table, 1)
        self.show_signoff_note()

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
        # المشروع بيتفتح على جدوله، والمصادر التلاتة بتتكتشف من جداوله كلها.
        self.detect_vat_sources()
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
        # The table name is the one this screen loaded from its own model, never a
        # string typed by a reader.
        counted = connection.execute(f"SELECT count(*) FROM {quote_name(source)}")  # noqa: S608
        population = int(counted.fetchone()[0])
        if population == 0:
            self._sample_indexes = ()
            self._sample_summary = t("shell.assurance.sample.empty")
            self._summary_label.setText(self._sample_summary)
            self._sample_table.setVisible(False)
            return 0
        size = min(self.SAMPLE_SIZE, population)
        sample = random_sample(size, population, seed=self.SAMPLE_SEED)
        described = connection.execute(f"DESCRIBE {quote_name(source)}").fetchall()
        columns = [str(row[0]) for row in described]
        key = quote_name(columns[0]) if columns else "NULL"
        wanted = ", ".join(str(index) for index in sample.indexes)
        rows = connection.execute(
            # The table name comes from the model and the row numbers are integers
            # this screen computed; nothing typed by a reader reaches the statement.
            f"SELECT __rn, __key FROM (SELECT row_number() OVER () - 1 AS __rn, "  # noqa: S608
            f"{key} AS __key FROM {quote_name(source)}) WHERE __rn IN ({wanted}) ORDER BY __rn"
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
        described = connection.execute(f"DESCRIBE {quote_name(source)}").fetchall()
        columns = [str(row[0]) for row in described]
        view = view_for(columns, name=ALIAS_VIEW)
        aliases = {role.removesuffix("_column"): column for role, column in view.named().items()}
        if aliases:
            select = ", ".join(
                f"{quote_name(column)} AS {role}" for role, column in aliases.items()
            )
            connection.execute(
                f"CREATE OR REPLACE TEMP VIEW {ALIAS_VIEW} AS "  # noqa: S608
                f"SELECT {select} FROM {quote_name(source)}"
            )
        aliased_fields: dict[str, Any] = {f"{role}_column": role for role in aliases}
        aliased = View(name=ALIAS_VIEW, **aliased_fields)
        self._rules_run = len(aliases)
        if not self._rules_run:
            # Not one column of the open table matched a role the rules know, so
            # nothing was read. This used to run the rules against nothing and then
            # report «check complete, no findings (read 0 roles)», which an
            # accountant reads as «the file is clean».
            self._ran = False
            self._findings = []
            self._summary = t("shell.assurance.no_columns")
            self._summary_label.setText(self._summary)
            self.scan_finished.emit(0)
            return 0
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
            # A rule stops at MAX_FINDINGS_PER_RULE, so a total that reaches the cap
            # is a floor, not a count. The screen used to print it as the total, and
            # on a table with 500 duplicate groups it said «200 findings».
            per_rule: dict[str, int] = {}
            for finding in self._findings:
                key = str(getattr(finding, "rule_id", ""))
                per_rule[key] = per_rule.get(key, 0) + 1
            capped = [key for key, seen in per_rule.items() if seen >= MAX_FINDINGS_PER_RULE]
            parts = _counts_in_words(counts, total=len(self._findings))
            if capped:
                self._summary = t(
                    "shell.assurance.summary_capped",
                    total=parts["total"],
                    rules=t(
                        "shell.assurance.summary_capped.rules",
                        rules=count_of(len(capped), "shell.assurance.noun.rule", latin=True),
                        cap=MAX_FINDINGS_PER_RULE,
                    ),
                    errors=parts["errors"],
                    warnings=parts["warnings"],
                    notes=parts["notes"],
                )
            else:
                self._summary = t("shell.assurance.summary", **parts)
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
                    "rule": _rule_words(finding),
                    "title": _note_words(finding),
                    "reference": where or t("shell.assurance.reference.unknown"),
                }
            )
        self._table.set_rows(rows)

    # ------------------------------------------------------------------ ض.ق.م
    def set_vat_sources(self, ledger: VatSource, filed: VatSource, invoices: VatSource) -> None:
        """حدّد المصادر التلاتة من برّه الاكتشاف (اختبار، أو نداء مباشر)."""
        self._vat_sources = (ledger, filed, invoices)
        self._vat_run.setEnabled(True)
        self._vat_summary.setText(t("shell.assurance.vat.ready"))

    def detect_vat_sources(self) -> VatProposal | None:
        """اكتشف المصادر من جداول المشروع، واملأ القوائم والسطر بالأسماء."""
        if self._source is None:
            return None
        connection, _ = self._source
        try:
            proposal = detect_sources(connection, exclude=(ALIAS_VIEW,))
        except Exception:
            proposal = None
        self._vat_proposal = proposal
        self._fill_vat_choices(proposal)
        return proposal

    def _fill_vat_choices(self, proposal: VatProposal | None) -> None:
        """املأ تلات القوائم بالمرشحين، وحدّد المختار، وقل اللي ناقص بالاسم."""
        self._vat_candidates = {role: {} for role in VAT_ROLE_KEYS}
        for role in VAT_ROLE_KEYS:
            field = self._vat_choices[role]
            field.combo.blockSignals(True)
            field.combo.clear()
            field.combo.addItem(t("shell.assurance.vat.none"))
            chosen = proposal.choice(role) if proposal is not None else None
            if proposal is not None:
                for candidate in proposal.candidates_for(role):
                    label = candidate.label()
                    self._vat_candidates[role][label] = candidate
                    field.combo.addItem(label)
            if chosen is not None:
                index = field.combo.findText(chosen.label())
                field.combo.setCurrentIndex(max(index, 0))
            field.combo.blockSignals(False)
        self._apply_vat_choices()

    def _vat_roles_sentence(self, roles: list[str]) -> str:
        """قايمة أدوار بالعربي الطبيعي: «الدفاتر والإقرار والفواتير» مش «الدفاتر، الإقرار»."""
        if not roles:
            return ""
        sentence = roles[0]
        for role in roles[1:]:
            sentence = t("shell.assurance.vat.list_last", left=sentence, right=role)
        return sentence

    def _vat_not_ready(self, missing: list[str] | None = None) -> str:
        """نص «مش جاهزة»: بيسمّي الناقص لو الاكتشاف شغّل، وإلا بيطلب الاختيار."""
        if missing is None:
            missing = self._vat_missing
        if not missing:
            return t("shell.assurance.vat.empty")
        separator = t("shell.assurance.vat.list_separator")
        return t("shell.assurance.vat.incomplete", roles=separator.join(missing))

    def _apply_vat_choices(self) -> None:
        """اقرا القوائم التلاتة: كمّل المصادر لو التلاتة متحددين، وإلا اقفل الزرار."""
        picked: list[VatSource] = []
        lines: list[str] = []
        missing: list[str] = []
        notes: list[str] = []
        for role, key in VAT_ROLE_KEYS.items():
            label = self._vat_choices[role].value
            choice = self._vat_candidates.get(role, {}).get(label)
            if choice is None:
                missing.append(t(key))
                # «مش موجود» مش تشخيص للمستخدم: بيقول له إن فيه جدول ناقص، مرة واحدة،
                # في سطر الحالة. اللي بيستاهل يتكرر هو حالة «أكتر من جدول ينفع»،
                # لأنها بتطلب اختيار مختلف لكل دور.
                ambiguous = (
                    self._vat_proposal is not None
                    and self._vat_proposal.problem(role) == "ambiguous"
                )
                if ambiguous:
                    notes.append(t("shell.assurance.vat.ambiguous", role=t(key)))
                continue
            picked.append(
                VatSource(
                    view=choice.table,
                    period_column=choice.period_column,
                    vat_column=choice.vat_column,
                    period_is_date=choice.period_is_date,
                )
            )
            lines.append(
                t(
                    "shell.assurance.vat.pick",
                    role=t(key),
                    table=choice.table,
                    column=choice.vat_column,
                )
            )
        # سطر واحد بيقول المطلوب: الأدوار الناقصة بس، مرة واحدة. المصادر
        # المتظبطة بتفضل معروضة زي ما هي.
        head: list[str] = []
        if missing:
            head.append(t("shell.assurance.vat.needs", roles=self._vat_roles_sentence(missing)))
        self._vat_choice.setText(" · ".join(head + notes + lines))
        self._vat_missing = list(missing)
        if missing:
            # مصدر ناقص = مفيش مطابقة. الزرار مقفول والنتيجة القديمة بتتشال.
            self._vat_sources = None
            self._vat_result = None
            self._vat_table.set_rows([])
            self._vat_table.setVisible(False)
            self._vat_run.setEnabled(False)
            self._vat_summary.setText(self._vat_not_ready(missing))
            return
        self._vat_sources = (picked[0], picked[1], picked[2])
        self._vat_run.setEnabled(True)
        if self._vat_result is None:
            self._vat_summary.setText(t("shell.assurance.vat.ready"))

    def vat_docs(self, source: VatSource) -> list[VatDoc]:
        """اقرأ مصدر واحد كـ`VatDoc` لكل فترة: مجموع الضريبة وعدد الصفوف."""
        if self._source is None:
            return []
        connection, _ = self._source
        # الأسماء جاية من `VatSource` اللي بيعملها البرنامج، مش نص محمد.
        net = f"SUM({quote_name(source.net_column)})" if source.net_column else "0"
        # عمود تاريخ بيتجمّع على الشهر: مطابقة يوم بيوم مش مطابقة ض.ق.م.
        period = (
            f"strftime({quote_name(source.period_column)}, '%Y-%m')"
            if source.period_is_date
            else quote_name(source.period_column)
        )
        query = (
            f"SELECT {period}, SUM({quote_name(source.vat_column)}), {net}, COUNT(*) "  # noqa: S608
            f"FROM {quote_name(source.view)} GROUP BY 1 ORDER BY 1"
        )
        docs: list[VatDoc] = []
        for row in connection.execute(query).fetchall():
            if row[0] is None:
                continue
            docs.append(
                VatDoc(
                    period=str(row[0]),
                    net=as_decimal(str(row[2] if row[2] is not None else 0)),
                    vat=as_decimal(str(row[1] if row[1] is not None else 0)),
                    count=int(row[3]),
                )
            )
        return docs

    def run_vat_three_way(self) -> ThreeWayVat | None:
        """طابق التلات مصادر، واملأ الجدول، وأرجع النتيجة."""
        if self._vat_sources is None:
            # «اختار المصادر» مشكلة تانية غير «مفيش جدول إقرار»: الرسالة لازم
            # تفضل اللي بتقول الناقص بالاسم، مش ترجع لنص البداية.
            self._vat_summary.setText(self._vat_not_ready())
            return None
        ledger, filed, invoices = self._vat_sources
        try:
            result = reconcile_three_way(
                self.vat_docs(ledger), self.vat_docs(filed), self.vat_docs(invoices)
            )
        except Exception:
            # مطابقة ما اشتغلتش غير لما تقول إنها ما اشتغلتش — «مطابق» هنا كذبة.
            self._vat_result = None
            self._vat_table.setVisible(False)
            self._vat_summary.setText(t("shell.assurance.vat.failed"))
            return None
        self._vat_result = result
        self._fill_vat(result)
        return result

    def _fill_vat(self, result: ThreeWayVat) -> None:
        """اكتب حصيلة المطابقة وجدول الفترات."""
        if result.is_reconciled:
            self._vat_summary.setText(
                t(
                    "shell.assurance.vat.clean",
                    periods=count_of(
                        len(result.periods), "shell.assurance.vat.periods", latin=True
                    ),
                )
            )
        else:
            # العدد بعدد الفترات اللي فيها فرق، مش بعدد أزواج المصادر: فترة
            # واحدة بتخالف فيها الدفاتر مصدرين بتطلع زوجين، واللي بيهم محمد فترة.
            differing = sum(1 for period in result.periods if not period.agrees)
            self._vat_summary.setText(
                t(
                    "shell.assurance.vat.mismatches",
                    differs=count_of(differing, "shell.assurance.vat.periods", latin=True),
                    periods=count_of(
                        len(result.periods), "shell.assurance.vat.periods", latin=True
                    ),
                )
            )
        rows: list[dict[str, Any]] = []
        for period in result.periods:
            # الفرق = أكبر فرق بين أي مصدرين، مش مجموع الفروق: لما الدفاتر
            # تخالف الإقرار والفواتير في نفس الوقت، الفرق واحد بيتحسب مرتين.
            difference = max(
                (
                    abs(mismatch.difference)
                    for mismatch in result.mismatches
                    if mismatch.period == period.period
                ),
                default=Decimal("0"),
            )
            rows.append(
                {
                    "period": period.period,
                    "ledger": number_text(period.totals.get(LEDGER, Decimal("0")), "money"),
                    "filed": number_text(period.totals.get(RETURN, Decimal("0")), "money"),
                    "invoices": number_text(period.totals.get(INVOICES, Decimal("0")), "money"),
                    "difference": number_text(difference, "money"),
                    "state": t("shell.assurance.vat.ok")
                    if period.agrees
                    else t("shell.assurance.vat.diff"),
                }
            )
        self._vat_table.set_rows(rows)
        self._vat_table.setVisible(bool(rows))


def _counts_in_words(counts: Mapping[str, int], *, total: int) -> dict[str, str]:
    """أسماء الأعداد بصيغتها الصح: «قاعدة واحدة»، «قاعدتان»، «3 قواعد»، «11 قاعدة».

    القالب القديم كان بيحط الرقم جنب الاسم المفرد: «3 قاعدة» و«5 خطأ» قدام العميل.
    """
    return {
        "total": count_of(total, "shell.assurance.noun.result", latin=True),
        "errors": count_of(counts[str(Severity.ERROR)], "shell.assurance.noun.error", latin=True),
        "warnings": count_of(
            counts[str(Severity.WARNING)], "shell.assurance.noun.warning", latin=True
        ),
        "notes": count_of(counts[str(Severity.NOTE)], "shell.assurance.noun.note", latin=True),
    }
