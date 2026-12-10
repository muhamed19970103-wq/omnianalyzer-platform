# ruff: noqa: RUF001 - this file is the Arabic rule catalogue: the Arabic comma,
# the decimal separator, the minus sign and the letter alef are the subject
# matter, not typos for Latin characters.
"""Every normalization rule, named, explained in Arabic, and sourced.

A normalization the user cannot read is a silent edit. Each rule here carries an
id that the trace records, one Arabic sentence that says what the rule did and
why it is safe, and the standard or the project decision it comes from, with the
date the source was read. The interface can show the sentence beside the value;
the audit trail can prove which rule changed which character, and a reviewer can
go back to the source and disagree with it.

Two scopes are deliberately separate:

* ``text`` rules run on every value and are visible in ``display`` mode.
* the letter-folding rules (alef, taa marbuta, alef maqsura, hamza carriers)
  produce the matching *key* only. The key is for matching; it never overwrites
  what the user sees, because the original spelling is evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

#: The date every external source below was read. A rule whose source is older
#: than the review cycle is re-read, not assumed.
RETRIEVED_ON: Final[str] = "2026-12-09"

UNICODE_NFKC: Final[str] = (
    "Unicode Standard Annex #15, Normalization Form KC "
    "(https://www.unicode.org/reports/tr15/)"
)
UNICODE_ARABIC: Final[str] = (
    "Unicode Standard, Arabic block U+0600-U+06FF and Arabic Presentation Forms"
)
UNICODE_BIDI: Final[str] = (
    "Unicode Standard Annex #9, Bidirectional Algorithm (explicit formatting characters)"
)
UNICODE_DIGITS: Final[str] = (
    "Unicode Standard, Arabic-Indic digits U+0660-U+0669 and Extended Arabic-Indic "
    "digits U+06F0-U+06F9"
)
ISO_4217: Final[str] = "ISO 4217 currency codes and minor units (list of currency codes)"
ISO_13616: Final[str] = "ISO 13616 IBAN and the SWIFT IBAN registry (country lengths)"
CLDR_AR: Final[str] = "Unicode CLDR, Arabic (ar) calendar and number formats"
PROJECT_DECISION: Final[str] = (
    "docs/normalization-model.md, project decision recorded in the repository"
)


@dataclass(frozen=True, slots=True)
class NormalizationRule:
    """One rule: what it changes, why, and where the rule comes from."""

    id: str
    key: str
    scope: str
    title_ar: str
    why_ar: str
    source: str
    example_before: str
    example_after: str
    affects_display: bool = True
    #: A reading rule decides what the value means and leaves the characters
    #: alone; its example shows the reading, not a rewrite.
    example_is_a_reading: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialise the rule for a report or the interface."""
        return {
            "id": self.id,
            "key": self.key,
            "scope": self.scope,
            "title_ar": self.title_ar,
            "why_ar": self.why_ar,
            "source": self.source,
            "source_retrieved_on": RETRIEVED_ON,
            "example_before": self.example_before,
            "example_after": self.example_after,
            "affects_display": self.affects_display,
            "example_is_a_reading": self.example_is_a_reading,
        }

    def explain_ar(self) -> str:
        """One Arabic sentence a user can read beside the value."""
        return f"{self.id} — {self.title_ar}: {self.why_ar} (المصدر: {self.source})"


class UnknownRuleError(KeyError):
    """Raised when a trace names a rule the catalogue does not define."""

    def __init__(self, rule_id: str) -> None:
        """Keep the id in the message, which is all a caller needs."""
        super().__init__(f"no normalization rule with id {rule_id!r}")
        self.rule_id = rule_id


_RULES: Final[tuple[NormalizationRule, ...]] = (
    # ------------------------------------------------------------ Arabic text
    NormalizationRule(
        id="N-AR-01",
        key="unicode_nfkc",
        scope="text",
        title_ar="توحيد صور العرض إلى حروفها الأصلية",
        why_ar=(
            "بعض الملفات تكتب الحرف في صورته المعروضة (ﻻ، ﻷ) بدل حروفه؛ "
            "التوحيد القياسي NFKC يرجّعها إلى الحروف الأصلية فيقارن النظام حرفًا بحرف"
        ),
        source=UNICODE_NFKC,
        example_before="ﻻ",
        example_after="لا",
    ),
    NormalizationRule(
        id="N-AR-02",
        key="invisible_marks",
        scope="text",
        title_ar="حذف المحارف غير المرئية",
        why_ar=(
            "علامات الاتجاه وصفر العرض و BOM لا يراها المستخدم ولا معنى لها في القيمة، "
            "وبقاؤها يجعل نصين متطابقين يبدوان مختلفين"
        ),
        source=UNICODE_BIDI,
        example_before="محمد\u200f",
        example_after="محمد",
    ),
    NormalizationRule(
        id="N-AR-03",
        key="tatweel",
        scope="text",
        title_ar="حذف الكشيدة (التطويل)",
        why_ar="الكشيدة تمدّ الحرف للزينة فقط، وحذفها يجعل «محمـــد» و«محمد» كلمة واحدة",
        source=UNICODE_ARABIC,
        example_before="محمـــد",
        example_after="محمد",
    ),
    NormalizationRule(
        id="N-AR-04",
        key="diacritics",
        scope="text",
        title_ar="حذف التشكيل",
        why_ar=(
            "الفتحة والضمة والكسرة والسكون والشدة والتنوين والألف الخنجرية "
            "تُكتب أحيانًا وأحيانًا تُترك، "
            "وحذفها من المفتاح لا يُلغي رسم الكلمة"
        ),
        source=UNICODE_ARABIC,
        example_before="مُحَمَّد",
        example_after="محمد",
    ),
    NormalizationRule(
        id="N-AR-05",
        key="alef_forms",
        scope="text",
        title_ar="توحيد الألف",
        why_ar="أ وإ وآ وٱ كلها ألف في المفتاح، والكاتب يختار صورتها بحسب الهمزة لا بحسب الاسم",
        source=PROJECT_DECISION,
        example_before="أحمد",
        example_after="احمد",
        affects_display=False,
    ),
    NormalizationRule(
        id="N-AR-06",
        key="taa_marbuta",
        scope="text",
        title_ar="توحيد التاء المربوطة",
        why_ar="«فاطمة» و«فاطمه» اسم واحد، والفرق في رسم التاء المربوطة عند الوقف فقط",
        source=PROJECT_DECISION,
        example_before="فاطمة",
        example_after="فاطمه",
        affects_display=False,
    ),
    NormalizationRule(
        id="N-AR-07",
        key="alef_maqsura",
        scope="text",
        title_ar="توحيد الألف المقصورة",
        why_ar="«مصطفى» و«مصطفي» اسم واحد، والرسمان مستعملان في المصادر المصرية",
        source=PROJECT_DECISION,
        example_before="مصطفى",
        example_after="مصطفي",
        affects_display=False,
    ),
    NormalizationRule(
        id="N-AR-08",
        key="hamza_carriers",
        scope="text",
        title_ar="توحيد الهمزة على النبرة والواو",
        why_ar="«مؤمن» و«مومن» و«مسؤول» و«مسوول» مفتاح واحد، لأن لوحة المفاتيح تحذف الهمزة كثيرًا",
        source=PROJECT_DECISION,
        example_before="مؤمن",
        example_after="مومن",
        affects_display=False,
    ),
    NormalizationRule(
        id="N-AR-09",
        key="lam_alef",
        scope="text",
        title_ar="فكّ رابطة لام ألف",
        why_ar="الرابطة محرف واحد في بعض الملفات، وفكّها يجعل «لا» كلمة واحدة في كل المصادر",
        source=UNICODE_ARABIC,
        example_before="ﻻ",
        example_after="لا",
    ),
    NormalizationRule(
        id="N-AR-10",
        key="arabic_digits",
        scope="text",
        title_ar="تحويل الأرقام الهندية إلى لاتينية",
        why_ar=(
            "المصادر العربية تكتب ٠١٢٣ والفارسية ۰۱۲۳ واللاتينية 0123 للرقم نفسه؛ "
            "التوحيد ضروري لقراءة المبالغ والأرقام الضريبية"
        ),
        source=UNICODE_DIGITS,
        example_before="١٢٣",
        example_after="123",
    ),
    NormalizationRule(
        id="N-AR-13",
        key="persian_letters",
        scope="text",
        title_ar="توحيد الحروف الفارسية إلى العربية",
        why_ar=(
            "لوحة المفاتيح الفارسية تكتب الياء والكاف بالرمز الفارسي، وهو في العربية نفس الحرف؛ "
            "بدون التوحيد يصير الاسم الواحد مفتاحين مختلفين"
        ),
        source=UNICODE_ARABIC,
        example_before="\u06cc\u0627\u0633\u0631",
        example_after="\u064a\u0627\u0633\u0631",
        affects_display=False,
    ),
    NormalizationRule(
        id="N-AR-11",
        key="arabic_punctuation",
        scope="text",
        title_ar="توحيد علامات الترقيم العربية",
        why_ar=(
            "الفاصلة العربية «،» والفاصلة المنقوطة «؛» وعلامة الاستفهام «؟» وعلامة النسبة «٪» "
            "والفاصلة العشرية «٫» وفاصلة الآلاف «٬» لها نظير لاتيني واحد"
        ),
        source=UNICODE_ARABIC,
        example_before="١٢٪",
        example_after="12%",
    ),
    NormalizationRule(
        id="N-AR-12",
        key="whitespace",
        scope="text",
        title_ar="ضغط المسافات",
        why_ar="المسافات المتكررة ومسافات الأطراف لا تعني شيئًا في القيمة وتُربك المطابقة",
        source=PROJECT_DECISION,
        example_before="محمد   علي ",
        example_after="محمد علي",
    ),
    # --------------------------------------------------------------- numbers
    NormalizationRule(
        id="N-NUM-01",
        key="separators",
        scope="number",
        title_ar="فصل الآلاف عن العلامة العشرية",
        why_ar=(
            "الفاصلة قد تكون آلافًا في 1,234.56 وعشرية في 1.234,56؛ "
            "القاعدة: الفاصل الذي يظهر أخيرًا هو العشري، وإلا فالتلميح المعلن للملف"
        ),
        source=CLDR_AR,
        example_before="1.234,56",
        example_after="1234.56",
    ),
    NormalizationRule(
        id="N-NUM-02",
        key="parentheses_negative",
        scope="number",
        title_ar="قراءة القوسين كسالب",
        why_ar=(
            "المحاسبة تكتب السالب بين قوسين: (1,234.56) تعني −1234.56، "
            "وقراءتها موجبة خطأ في الرصيد"
        ),
        source=PROJECT_DECISION,
        example_before="(1,234.56)",
        example_after="-1234.56",
    ),
    NormalizationRule(
        id="N-NUM-03",
        key="trailing_minus",
        scope="number",
        title_ar="قراءة السالب في آخر الرقم",
        why_ar="بعض أنظمة الرواتب والبنوك تكتب الإشارة بعد الرقم (1,234.56-) ومعناها سالب",
        source=PROJECT_DECISION,
        example_before="1234.56-",
        example_after="-1234.56",
    ),
    NormalizationRule(
        id="N-NUM-04",
        key="percent",
        scope="number",
        title_ar="فصل علامة النسبة عن الرقم",
        why_ar=(
            "«14٪» تُقرأ 14 مع علامة نسبة، ولا تُقسم على 100 تلقائيًا: "
            "القسمة قرار حسابي يعلنه المستخدم، لا أثر جانبي للتطبيع"
        ),
        source=PROJECT_DECISION,
        example_before="14٪",
        example_after="14",
    ),
    NormalizationRule(
        id="N-NUM-05",
        key="currency_token",
        scope="number",
        title_ar="استخراج رمز العملة من النص",
        why_ar="«1,234.56 ج.م» تحمل عملتها معها؛ استخراجها يمنع مقارنة مبلغين بعملتين مختلفتين",
        source=ISO_4217,
        example_before="1,234.56 ج.م",
        example_after="EGP",
    ),
    NormalizationRule(
        id="N-NUM-06",
        key="minor_units",
        scope="money",
        title_ar="التقريب إلى المنازل القانونية للعملة",
        why_ar=(
            "كل عملة لها عدد منازل معلن في ISO 4217 "
            "(الجنيه منزلان، الدينار الكويتي ثلاثة، الين صفر)، "
            "والتقريب إلى غيرها يخترع دقة غير موجودة"
        ),
        source=ISO_4217,
        example_before="1234.5678",
        example_after="1234.57",
    ),
    NormalizationRule(
        id="N-NUM-07",
        key="visual_order_digits",
        scope="number",
        title_ar="الأرقام العربية المكتوبة بترتيب بصري معكوس",
        why_ar=(
            "بعض مولّدات الـPDF بتخرج الأرقام العربية بترتيب الرسم مش بترتيب القراءة، "
            "فـ٤١٠.٤٠ توصل ٠٤.٠١٤؛ العكس مقبول فقط لما القراءة المباشرة 3 منازل عشرية "
            "أو أكتر (مستحيلة كشكل مبلغ) والقراءة المعكوسة منزلتين بالظبط. "
            "قراءة مباشرة بمنزلة أو منزلتين أو بلا منازل مبتتعكشش أبدًا، "
            "ولو الاتنين مستحيلتين القيمة تترفض"
        ),
        source=UNICODE_BIDI,
        example_before="٠٤.٠١٤",
        example_after="410.40",
    ),
    NormalizationRule(
        id="N-NUM-08",
        key="line_orientation",
        scope="number",
        title_ar="ترتيب السطر يحدد هل الرقم يتعكس",
        why_ar=(
            "الرقم لوحده مش بيقول ترتيبه، فالكلمات هي الإشارة: السطر اللي كلماته "
            "معكوسة بيتعكس كل أرقامه، والسطر اللي كلماته سليمة أرقامه تتقرا مباشر. "
            "ولو الكلمات مش حاكمة أو مفيش كلمات، المبلغ بيتعلّم «محتاج تأكيد» "
            "بالقراءتين بدل التخمين"
        ),
        source=UNICODE_BIDI,
        example_before="ﻢﻗﺭ ٠٤.٠١٤",
        example_after="رقم 410.40",
    ),
    # ----------------------------------------------------------------- dates
    NormalizationRule(
        id="N-DT-01",
        key="iso_date",
        scope="date",
        title_ar="قراءة التاريخ بصيغة ISO",
        why_ar="الصيغة YYYY-MM-DD لا تحتمل قراءتين، فتُقرأ كما هي",
        source="ISO 8601",
        example_before="2026-01-02",
        example_after="2026-01-02",
        example_is_a_reading=True,
    ),
    NormalizationRule(
        id="N-DT-02",
        key="named_month",
        scope="date",
        title_ar="قراءة الشهر بالاسم",
        why_ar=(
            "«٢ يناير ٢٠٢٦» و«2 January 2026» و«Jan 2, 2026» تاريخ واحد، "
            "والأرقام الهندية تُحوَّل أولًا"
        ),
        source=CLDR_AR,
        example_before="٢ يناير ٢٠٢٦",
        example_after="2026-01-02",
    ),
    NormalizationRule(
        id="N-DT-03",
        key="day_first",
        scope="date",
        title_ar="ترتيب اليوم قبل الشهر",
        why_ar=(
            "«25/01/2026» لا تصلح إلا يومًا/شهرًا لأن 25 ليست شهرًا؛ "
            "وعند صلاحية القراءتين لا يُختار أحدهما بلا سياسة معلنة للملف"
        ),
        source=CLDR_AR,
        example_before="25/01/2026",
        example_after="2026-01-25",
    ),
    NormalizationRule(
        id="N-DT-04",
        key="ambiguous_date",
        scope="date",
        title_ar="الإبلاغ عن التاريخ الملتبس",
        why_ar=(
            "«02/01/2026» تاريخان: 2 يناير و1 فبراير؛ النظام يعيد القراءتين ويسجّل الالتباس، "
            "ولا يختار واحدة بالنيابة عن المستخدم"
        ),
        source=PROJECT_DECISION,
        example_before="02/01/2026",
        example_after="2 يناير أو 1 فبراير",
    ),
    NormalizationRule(
        id="N-DT-05",
        key="hijri_display",
        scope="date",
        title_ar="التاريخ الهجري للعرض",
        why_ar=(
            "التاريخ الهجري يُحسب بتقويم أم القرى عبر مكتبة hijridate ويُعرض بجانب الميلادي؛ "
            "ولا يُستخدم في الحساب، لأن الشهر الهجري يختلف باختلاف الرؤية"
        ),
        source="hijridate, Umm al-Qura calendar (via omni.values.temporal)",
        example_before="2026-01-02",
        example_after="13 رجب 1447",
        affects_display=True,
    ),
    # ----------------------------------------------------------------- names
    NormalizationRule(
        id="N-NM-01",
        key="honorific",
        scope="name",
        title_ar="فصل اللقب عن الاسم",
        why_ar=(
            "«السيد/أحمد» و«أحمد» اسم واحد؛ اللقب يُفصل ويُحفظ بجانب الاسم "
            "ولا يُحذف من السجل، لأن اللقب نفسه بيانات"
        ),
        source=PROJECT_DECISION,
        example_before="السيد أحمد",
        example_after="أحمد",
    ),
    NormalizationRule(
        id="N-NM-02",
        key="name_key",
        scope="name",
        title_ar="مفتاح مطابقة الاسم",
        why_ar=(
            "المفتاح يُبنى بقواعد النص العربي كلها؛ ولا يخمّن النظام الجنس ولا الديانة ولا الجنسية "
            "ولا يعيد ترتيب الاسم الأول والأخير"
        ),
        source=PROJECT_DECISION,
        example_before="السيد أحمد",
        example_after="احمد",
        affects_display=False,
    ),
    # ------------------------------------------------------------- addresses
    NormalizationRule(
        id="N-AD-01",
        key="address_abbreviation",
        scope="address",
        title_ar="فكّ اختصارات العنوان",
        why_ar=(
            "«ش» و«ش.» تعني شارع، و«ميد» ميدان؛ "
            "فكّها يجعل عنوانين مكتوبين بطريقتين قابلين للمقارنة"
        ),
        source=PROJECT_DECISION,
        example_before="ش. النيل",
        example_after="شارع النيل",
    ),
    NormalizationRule(
        id="N-AD-02",
        key="building_number",
        scope="address",
        title_ar="استخراج رقم المبنى",
        why_ar="رقم المبنى يُفصل ليُقارن وحده، ويُحفظ في حقله بدل أن يذوب في نص العنوان",
        source=PROJECT_DECISION,
        example_before="شارع النيل رقم 12",
        example_after="12",
    ),
    # ------------------------------------------------------------- currencies
    NormalizationRule(
        id="N-CUR-01",
        key="iso_currency",
        scope="currency",
        title_ar="التحقق من رمز العملة في ISO 4217",
        why_ar=(
            "رمز من ثلاثة حروف ليس بالضرورة عملة؛ «ABC» ليست عملة، وقبولها يجعل "
            "مبلغًا بلا معنى يدخل حسابًا"
        ),
        source=ISO_4217,
        example_before="ABC",
        example_after="مرفوض: ليست عملة في ISO 4217",
    ),
    # ---------------------------------------------------------------- checks
    NormalizationRule(
        id="N-VAL-01",
        key="iban_layout",
        scope="checksum",
        title_ar="بنية الـIBAN وطول الدولة",
        why_ar=(
            "الـIBAN يحمل رمز الدولة وطولًا معلنًا لها وبصمة mod-97؛ "
            "التحقق من الثلاثة معًا هو ما يمنع رقمًا مقبولًا شكله ومرفوضًا بصمته"
        ),
        source=ISO_13616,
        example_before="EG380019000500000000263180002",
        example_after="صالح",
    ),
)

RULES: Final[dict[str, NormalizationRule]] = {item.id: item for item in _RULES}


def rule(rule_id: str) -> NormalizationRule:
    """Return one rule by id, or raise :class:`UnknownRuleError`."""
    found = RULES.get(rule_id)
    if found is None:
        raise UnknownRuleError(rule_id)
    return found


def rules_for(scope: str) -> tuple[NormalizationRule, ...]:
    """Every rule of one scope, in catalogue order."""
    return tuple(item for item in _RULES if item.scope == scope)


def all_rules() -> tuple[NormalizationRule, ...]:
    """The whole catalogue, in the order the pipeline applies it."""
    return _RULES


def explain(rule_id: str) -> str:
    """The Arabic sentence for one rule."""
    return rule(rule_id).explain_ar()


def catalogue_ar() -> str:
    """The whole catalogue as Arabic text, one rule per line."""
    return "\n".join(item.explain_ar() for item in _RULES)


def catalogue_dict() -> list[dict[str, Any]]:
    """The whole catalogue as data, for the interface and the report appendix."""
    return [item.to_dict() for item in _RULES]
