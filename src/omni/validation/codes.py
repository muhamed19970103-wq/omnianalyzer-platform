"""The validation finding codes, their Arabic text and their source.

A finding is what the platform tells a person about data it read: what is wrong,
where, how much, and what to do about it. The code is stable, the Arabic
sentence is the one the user reads, and the source is the rule or the standard
the check comes from, so a finding can be defended in an audit.

The codes sit in the ``OMNI-VAL`` range the error taxonomy reserves for values.
``omni.core.errors`` holds the two codes the core already registers; this module
holds the validation layer's own, and a test proves the two lists do not collide.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from omni.core.errors import Severity

#: Where a finding's rule comes from when the rule is this layer's own decision.
PROJECT_RULES: Final[str] = "docs/phase6-spec.md and docs/normalization-model.md"
ISO_13616: Final[str] = "ISO 13616 IBAN, SWIFT IBAN registry"
ISO_4217: Final[str] = "ISO 4217 currency codes and minor units"
ISO_7064: Final[str] = "ISO/IEC 7064 mod 97-10 and mod 10 checks"


@dataclass(frozen=True, slots=True)
class FindingSpec:
    """One code: what it means, how bad it is, and what the user should do."""

    code: str
    severity: Severity
    message_ar: str
    message_en: str
    remediation_ar: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the report and the appendix."""
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message_ar": self.message_ar,
            "message_en": self.message_en,
            "remediation_ar": self.remediation_ar,
            "source": self.source,
        }


_SPECS: Final[tuple[FindingSpec, ...]] = (
    FindingSpec(
        "OMNI-VAL-020",
        Severity.ERROR,
        "القيمة غير مقروءة: {detail}",
        "the value cannot be read: {detail}",
        "راجع تنسيق الأرقام في الخلية أو أصلح النص",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-021",
        Severity.ERROR,
        "العملة «{currency}» غير معروفة في جدول ISO 4217",
        "the currency {currency} is not an ISO 4217 code",
        "صحّح رمز العملة أو أضفه إلى جدول العملات المعتمد",
        ISO_4217,
    ),
    FindingSpec(
        "OMNI-VAL-022",
        Severity.ERROR,
        "المبلغ بلا عملة معلنة، والمقارنة بين عملتين مختلفتين ممنوعة",
        "the amount carries no currency, and two currencies are never compared",
        "أعلن عملة العمود في إعدادات المشروع",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-023",
        Severity.WARNING,
        "التاريخ ملتبس: «{text}» يقرأ {first} أو {second}",
        "the date {text} reads as {first} or {second}",
        "أعلن ترتيب اليوم والشهر للملف، ثم أعد القراءة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-024",
        Severity.ERROR,
        "النص «{text}» لا يحمل تاريخًا صالحًا",
        "the text {text} holds no valid date",
        "راجع صيغة التاريخ في المصدر",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-025",
        Severity.WARNING,
        "دقة العملة «{currency}» غير معلنة، فالمبلغ لم يُقرَّب",
        "the precision of {currency} is not declared, so the amount was not rounded",
        "أضف دقة العملة إلى جدول ISO 4217 المستخدم",
        ISO_4217,
    ),
    FindingSpec(
        "OMNI-VAL-026",
        Severity.WARNING,
        "الفاصل في «{text}» يصلح آلافًا ويصلح كسورًا، والقيمة قُرئت {value}",
        "the separator in {text} reads as thousands or as decimals; the value was read as {value}",
        "أعلن العلامة العشرية لهذا الملف",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-027",
        Severity.ERROR,
        "القيمة ليست نصًا، ولا يمكن تطبيعها",
        "the value is not text and cannot be normalized",
        "راجع نوع العمود في الملف",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-030",
        Severity.ERROR,
        "مجموع البنود {actual} لا يساوي الإجمالي الفرعي {expected}، والفرق {difference}",
        "the line items sum to {actual}, the subtotal says {expected}, "
        "a difference of {difference}",
        "راجع البنود والإجمالي الفرعي في المستند؛ لم يُعدَّل أي رقم",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-031",
        Severity.ERROR,
        "البند {line}: الكمية {quantity} × السعر {price} = {computed}، والمكتوب {written}",  # noqa: RUF001 - the Arabic template uses the multiplication sign
        "line {line}: {quantity} x {price} = {computed}, the document says {written}",
        "راجع الكمية أو السعر أو إجمالي البند",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-032",
        Severity.ERROR,
        "الضريبة {actual} لا تساوي الوعاء {base} × النسبة {rate} = {expected}",  # noqa: RUF001 - the Arabic template uses the multiplication sign
        "the tax {actual} is not {base} x {rate} = {expected}",
        "راجع النسبة أو الوعاء أو مبلغ الضريبة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-033",
        Severity.ERROR,
        "الصافي {net} + الضريبة {tax} = {computed}، والإجمالي المكتوب {total}",
        "{net} + {tax} = {computed}, the document says {total}",
        "راجع الإجمالي أو الضريبة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-034",
        Severity.ERROR,
        "مجموع الأعمدة {actual} لا يساوي الإجمالي {expected}، والفرق {difference}",
        "the column totals add to {actual}, the grand total says {expected}",
        "راجع الإجمالي العام أو عمودًا من أعمدة التفصيل",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-035",
        Severity.FATAL,
        "قيمة عشرية عائمة في مسار المال: {detail}",
        "a binary float reached the money path: {detail}",
        "استخدم Decimal؛ العائم الثنائي لا يمثل القروش بدقة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-036",
        Severity.ERROR,
        "نسبة الضريبة {rate} خارج النطاق المسموح (0 إلى 1)",
        "the tax rate {rate} is outside the allowed range 0 to 1",
        "اكتب النسبة ككسر (14% = 0.14)",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-040",
        Severity.ERROR,
        "الرقم «{value}» لا يجتاز تحقق {kind}: {detail}",
        "the number {value} fails the {kind} check: {detail}",
        "راجع الرقم في المصدر؛ الرقم لا يُصحَّح تلقائيًا",
        ISO_7064,
    ),
    FindingSpec(
        "OMNI-VAL-041",
        Severity.WARNING,
        "الرقم «{value}» لا يمكن التحقق منه كنوع {kind}: {detail}",
        "the number {value} cannot be verified as {kind}: {detail}",
        "تحقق يدويًا، أو أضف الدولة أو الصيغة إلى جدول التحقق",
        ISO_13616,
    ),
    FindingSpec(
        "OMNI-VAL-043",
        Severity.INFO,
        "الرقم «{value}» تحقق من شكله فقط كنوع {kind}: {detail}",
        "the number {value} passed a shape check only as {kind}: {detail}",
        "تحقق من الرقم عند جهة الإصدار إن أمكن؛ الشكل لا يثبت الصحة",
        ISO_13616,
    ),
    FindingSpec(
        "OMNI-VAL-042",
        Severity.ERROR,
        "لا يوجد تحقق باسم «{kind}»",
        "there is no validator named {kind}",
        "استخدم أحد أنواع التحقق المعلنة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-050",
        Severity.ERROR,
        "الحقل «{field}» إلزامي وهو فارغ في السجل {row}",
        "the field {field} is required and is empty in row {row}",
        "أكمل القيمة في المصدر",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-051",
        Severity.ERROR,
        "قيمة «{field}» في السجل {row} هي {value}، خارج النطاق {low} إلى {high}",
        "the value of {field} in row {row} is {value}, outside {low} to {high}",
        "راجع القيمة في المصدر",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-052",
        Severity.ERROR,
        "قيمة «{field}» في السجل {row} هي «{value}»، وليست من القيم المسموح بها",
        "the value of {field} in row {row} is {value}, which is not an allowed value",
        "راجع القيمة أو أضفها إلى القائمة المعتمدة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-053",
        Severity.ERROR,
        "قيمة «{field}» في السجل {row} لا تطابق النمط المعلن: {pattern}",
        "the value of {field} in row {row} does not match the declared pattern {pattern}",
        "راجع تنسيق القيمة",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-054",
        Severity.ERROR,
        "قيمة «{field}» مكررة في السجلات {rows}",
        "the value of {field} repeats in rows {rows}",
        "راجع السجلات المكررة؛ لا يُحذف سجل تلقائيًا",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-055",
        Severity.ERROR,
        "«{start_field}» بعد «{end_field}» في السجل {row}: {start} > {end}",
        "{start_field} is after {end_field} in row {row}: {start} > {end}",
        "راجع التاريخين في المصدر",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-056",
        Severity.ERROR,
        "مجموع {fields} = {actual}، والحقل «{target}» يقول {expected}",
        "the sum of {fields} is {actual}, the field {target} says {expected}",
        "راجع التفصيل والمجموع",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-057",
        Severity.WARNING,
        "القيمة «{field}» بثقة {confidence} وهي تحت الحد {threshold}، فتحتاج مراجعة بشرية",
        "the value of {field} has confidence {confidence}, below {threshold}, so it needs review",
        "راجع القيمة في شاشة المراجعة قبل اعتمادها",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-060",
        Severity.ERROR,
        "الملف «{file}» وصل بلا صفوف، ومفيش حاجة تتحلل",
        "the file {file} arrived with no rows, so there is nothing to analyse",
        "افتح الملف وتأكد إن فيه صفوف بيانات، أو اختار ملف تاني",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-061",
        Severity.ERROR,
        "الملف «{file}» طلع عمود واحد بس، وفي {rows} صف الفاصل «{delimiter}» جوّه القيمة، "
        "يعني الفاصل المختار مش فاصل الملف",
        "the file {file} came out as one column while {rows} rows contain the delimiter "
        "{delimiter} inside the value, so the chosen delimiter is not the file's",
        "غيّر الفاصل أو سيب الاكتشاف التلقائي يختاره، وبعدين استورد تاني",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-062",
        Severity.ERROR,
        "اسم العمود «{column}» متكرر {count} مرات، والتحليل هيلخبط بينهم",
        "the column name {column} appears {count} times, and the analysis cannot tell them apart",
        "أعِد تسمية الأعمدة المتكررة في الملف الأصلي قبل الاستيراد",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-063",
        Severity.WARNING,
        "العمود رقم {position} بلا اسم، وهيتسمّى «{column}»",
        "column {position} has no name and will be called {column}",
        "سمّي العمود في الملف الأصلي لو التحليل بيعتمد عليه",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-064",
        Severity.WARNING,
        "الصف الأول شكله بيانات مش عناوين: {sample}",
        "the first row looks like data, not headers: {sample}",
        "حدّد رقم صف العناوين الصح، أو أضِف صف عناوين للملف",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-065",
        Severity.ERROR,
        "العمود «{column}» عمود فلوس وفيه {count} قيمة مش مقروءة، أولها «{cell}» "
        "في الصف {row}: {reason}",
        "the money column {column} holds {count} unreadable values, the first at row {row}: "
        "{cell} ({reason})",
        "صحّح الخانات دي في الملف الأصلي؛ مفيش رقم اتغيّر ولا هيتغيّر من غير قرار",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-066",
        Severity.WARNING,
        "العمود «{column}» عمود تواريخ وفيه {count} قيمة مش مقروءة، أولها «{cell}» "
        "في الصف {row}: {reason}",
        "the date column {column} holds {count} unreadable values, the first at row {row}: "
        "{cell} ({reason})",
        "راجع صيغة التاريخ في الملف الأصلي قبل ما تعتمد التحليل الزمني",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-067",
        Severity.WARNING,
        "العمود «{column}» فاضي في كل الصفوف",
        "the column {column} is empty in every row",
        "اشيل العمود أو املأه؛ العمود الفاضي بيدخل التحليل كصفر كدب",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-068",
        Severity.WARNING,
        "الملف فيه {count} صف مكرر بالحرف، أولهم الصف {first}",
        "the file holds {count} duplicate rows, the first at row {first}",
        "راجع التكرار قبل التحليل؛ التكرار بيضاعف أي مجموع",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-069",
        Severity.ERROR,
        "الملف فيه {count} خانة بحرف بديل (�)، يعني الترميز اللي اتقرأ بيه غلط",
        "the file holds {count} cells with a replacement character, so the encoding is wrong",
        "غيّر الترميز (UTF-8 أو Windows-1256) واستورد تاني",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-070",
        Severity.ERROR,
        "امتداد الملف بيقول «{declared}» واللي جوّاه «{detected}»",
        "the file's extension says {declared} while its content is {detected}",
        "تأكد إن الملف هو النوع الصح قبل ما تدخل التحليل",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-071",
        Severity.INFO,
        "الملف «{file}» عدّى {checks} فحص قبل التحليل، ومفيش ملاحظة",
        "the file {file} passed {checks} checks before analysis with no remark",
        "مفيش حاجة تعملها",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-072",
        Severity.WARNING,
        "الملف «{file}» محتاج مراجعة بشرية قبل التحليل: {reasons}",
        "the file {file} needs a human review before analysis: {reasons}",
        "راجع الملاحظات دي، وصحّحها في الملف الأصلي أو اعتمدها صريح",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-073",
        Severity.WARNING,
        "الرقم «{text}» اتقرأ {value}، بس تجميعه مش شكل آلاف صحيح (مجموعة فيها مش 3 أرقام)",
        "the number {text} was read as {value}, but its grouping is not a valid thousands "
        "shape: a group holds other than three digits",
        "راجع الفواصل في الملف الأصلي قبل ما تعتمد الرقم",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-074",
        Severity.WARNING,
        "أرقام «{text}» مكتوبة بترتيب بصري معكوس، والقيمة المأخوذة {value} بعد العكس",
        "the digits of {text} are laid out in visual order; the value taken is {value}, "
        "read after reversing them",
        "راجع الرقم في الملف الأصلي قبل ما تعتمده",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-075",
        Severity.ERROR,
        "الرقم «{text}» يقرأ قراءتين متعاكستين كلتاهما شكل مبلغ، ولا دليل يرجّح واحدة",
        "the number {text} reads two opposite ways, both money shapes, and nothing decides "
        "between them",
        "أدخل الرقم يدويًا من المستند، أو أعلن ترتيب الأرقام لهذا الملف",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-076",
        Severity.WARNING,
        "المبلغ «{text}» محتاج تأكيد: ترتيب السطر مش حاكم، والقراءتين {first} و{second}",
        "the amount {text} needs confirmation: the line's order is not settled and it "
        "reads {first} or {second}",
        "اعرض القراءتين على المستخدم واعتمد واحدة، أو أعلن ترتيب الأرقام للملف",
        PROJECT_RULES,
    ),
    FindingSpec(
        "OMNI-VAL-058",
        Severity.WARNING,
        "القيمة «{field}» بلا درجة ثقة معلنة، ولا تُقبل بلا مراجعة",
        "the value of {field} carries no confidence score and is not accepted without review",
        "احسب درجة الثقة أو ارفع القيمة للمراجعة",
        PROJECT_RULES,
    ),
)

CODES: Final[dict[str, FindingSpec]] = {item.code: item for item in _SPECS}

#: How a normalization refusal becomes a validation finding.
NORMALIZATION_CODES: Final[dict[str, str]] = {
    "OMNI-NRM-001": "OMNI-VAL-027",
    "OMNI-NRM-010": "OMNI-VAL-020",
    "OMNI-NRM-011": "OMNI-VAL-021",
    "OMNI-NRM-012": "OMNI-VAL-022",
    "OMNI-NRM-013": "OMNI-VAL-024",
    "OMNI-NRM-014": "OMNI-VAL-023",
    "OMNI-NRM-015": "OMNI-VAL-020",
    "OMNI-NRM-016": "OMNI-VAL-036",
    "OMNI-NRM-017": "OMNI-VAL-025",
    "OMNI-NRM-018": "OMNI-VAL-026",
    "OMNI-NRM-019": "OMNI-VAL-073",
    "OMNI-NRM-020": "OMNI-VAL-074",
    "OMNI-NRM-021": "OMNI-VAL-075",
    "OMNI-NRM-022": "OMNI-VAL-076",
}


def spec(code: str) -> FindingSpec:
    """Return one finding spec, or raise ``KeyError`` naming the code."""
    found = CODES.get(code)
    if found is None:
        raise KeyError(f"no validation finding code {code!r}")
    return found


def catalogue() -> list[dict[str, Any]]:
    """Every code as data, for the report appendix and the interface."""
    return [item.to_dict() for item in _SPECS]
