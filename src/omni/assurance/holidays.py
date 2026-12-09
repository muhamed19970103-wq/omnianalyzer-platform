"""Egypt's official holidays, exactly as a published source states them.

No date here comes from memory. Every year is a stored document, with the URL it
came from, the day it was retrieved and the SHA-256 of the bytes that were kept,
so a reader can re-download the page and compare. A year with no stored document
is reported as "غير مغطاة" rather than filled in from a guess: the Egyptian
calendar depends on moon sighting, and a holiday list for a year nobody has
published yet cannot be derived from the year before.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

__all__ = [
    "GAZETTE",
    "GRADE_GAZETTE",
    "GRADE_PRESIDENCY",
    "HOLIDAY_YEARS",
    "GazetteDecision",
    "Holiday",
    "coverage",
    "decision_for",
    "grade_for",
    "grades",
    "official_holidays",
    "source_sha256_matches",
]

DATA = Path(__file__).with_name("data")

#: Where each year's list was read from, and the digest of the stored copy.
SOURCES: dict[int, dict[str, str]] = {
    2026: {
        "url": (
            "https://www.presidency.eg/ar/"
            "%D9%85%D8%B5%D8%B1/%D8%A7%D9%84%D8%B9%D8%B7%D9%84%D8%A7%D8%AA-"
            "%D8%A7%D9%84%D8%B1%D8%B3%D9%85%D9%8A%D8%A9/"
        ),
        "publisher_ar": "رئاسة الجمهورية — جمهورية مصر العربية",
        "retrieved": "2026-12-09",
        "file": "egypt-holidays-2026-presidency.txt",
        "sha256": "616168d447c273ac7a8dc2ee55dedcf10228179b8af612d9a999700c85d3ee01",
    },
}


@dataclass(frozen=True, slots=True)
class GazetteDecision:
    """One cabinet decision, as the Official Gazette printed it."""

    year: int
    number: int
    day: date
    issue_ar: str
    url: str
    name_ar: str

    @property
    def citation_ar(self) -> str:
        """How the decision is named in a report."""
        return f"قرار رئيس مجلس الوزراء رقم {self.number} لسنة {self.year}، {self.issue_ar}"


#: The stored gazette pages, one digest per year of issues retrieved.
GAZETTE: dict[int, dict[str, str]] = {
    2026: {
        "publisher_ar": "المطابع الأميرية — الجريدة الرسمية",
        "retrieved": "2026-12-09",
        "file": "egypt-gazette-2026-two-issues.txt",
        "sha256": "12cb7e3036741d5c8e80966f9eac19ca0cde83a1a944497c6e6b31be04e93be2",
    },
}

#: The decisions retrieved so far, keyed by the day each one closes.
_GAZETTE_DECISIONS_2026: tuple[GazetteDecision, ...] = (
    GazetteDecision(
        year=2026,
        number=33,
        day=date(2026, 1, 7),
        issue_ar="العدد الأول مكرر (أ)، 4 يناير 2026",
        url="https://dspace.id.com.eg/items/16136e79-df23-4797-a0d1-75cc5843168b",
        name_ar="عيد الميلاد المجيد",
    ),
    GazetteDecision(
        year=2026,
        number=1262,
        day=date(2026, 4, 25),
        issue_ar="العدد 16 مكرر، 19 أبريل 2026",
        url="https://dspace.id.com.eg/items/1af1ddc6-39bc-4c7d-812a-bcda2a1474d6/full",
        name_ar="عيد تحرير سيناء",
    ),
)

DECISIONS: dict[int, tuple[GazetteDecision, ...]] = {2026: _GAZETTE_DECISIONS_2026}

#: A decision whose existence is documented but whose printed copy was not retrieved.
#: "لم يُعثر على نسخة مخزّنة" is not the same statement as "غير مغطاة": the first says
#: a document exists and is missing here, the second says nothing is known.
KNOWN: dict[int, tuple[dict[str, str], ...]] = {
    2025: (
        {
            "number": "294",
            "issuer_ar": "وزارة العمل، الجريدة الرسمية",
            "covers_ar": "المناسبات التي تُعدّ إجازات مدفوعة الأجر (من غير تواريخ الأعياد القمرية)",
            "status_ar": "مخزّن",
            "url": "https://dspace.id.com.eg/items/f66386dd-dcb6-4ba9-b231-23f3f5a0c68f/full",
            "file": "egypt-decree-294-2025-labour.txt",
            "sha256": "d2bb2380a48e4ffb4ff4fcaec4279f1291bcfb4c452a70c6b43b6db21fae09a1",
        },
        {
            "number": "1378",
            "issuer_ar": "رئيس مجلس الوزراء، الجريدة الرسمية العدد 15 مكرر (أ) 2025",
            "covers_ar": "شم النسيم 21 أبريل 2025",
            "status_ar": "لم يُعثر على نسخة مخزّنة",
            "url": "",
            "file": "",
            "sha256": "",
        },
        {
            "number": "1379",
            "issuer_ar": "رئيس مجلس الوزراء، الجريدة الرسمية العدد 15 مكرر (أ) 2025",
            "covers_ar": "عيد تحرير سيناء 24 أبريل 2025 (بدل 25)",
            "status_ar": "لم يُعثر على نسخة مخزّنة",
            "url": "",
            "file": "",
            "sha256": "",
        },
        {
            "number": "1380",
            "issuer_ar": "رئيس مجلس الوزراء، الجريدة الرسمية العدد 15 مكرر (أ) 2025",
            "covers_ar": "عيد العمال 1 مايو 2025",
            "status_ar": "لم يُعثر على نسخة مخزّنة",
            "url": "",
            "file": "",
            "sha256": "",
        },
    ),
    2024: (
        {
            "number": "1922",
            "issuer_ar": "رئيس مجلس الوزراء، الجريدة الرسمية العدد 23 مكرر (ب) 10 يونيو 2024",
            "covers_ar": "عيد الأضحى 15 إلى 20 يونيو 2024",
            "status_ar": "لم يُعثر على نسخة مخزّنة",
            "url": "",
            "file": "",
            "sha256": "",
        },
    ),
}

#: Two grades, and the accountant is told which one a day rests on.
GRADE_GAZETTE = "قرار في الجريدة الرسمية"
GRADE_PRESIDENCY = "صفحة رئاسة الجمهورية (مصدر أدنى درجة)"


@dataclass(frozen=True, slots=True)
class Holiday:
    """One day the state closed on, and the words it used for it."""

    day: date
    name_ar: str
    year: int

    @property
    def source_url(self) -> str:
        """The page this day was read from."""
        return SOURCES[self.year]["url"]


def _range(year: int, first: tuple[int, int], last: tuple[int, int], name_ar: str) -> list[Holiday]:
    """A holiday the source states as a run of days, expanded to one row per day."""
    start = date(year, *first)
    stop = date(year, *last)
    return [
        Holiday(date.fromordinal(ordinal), name_ar, year)
        for ordinal in range(start.toordinal(), stop.toordinal() + 1)
    ]


#: 2026, from رئاسة الجمهورية. Two entries are runs of days in the source
#: (عيد الفطر 19 to 23 مارس, عيد الأضحى 27 to 31 مايو); they are stored day by day so a
#: posting can be matched to a single date.
_HOLIDAYS_2026: tuple[Holiday, ...] = (
    Holiday(date(2026, 1, 7), "عيد الميلاد المجيد", 2026),
    Holiday(date(2026, 1, 29), "ثورة ٢٥ يناير وعيد الشرطة", 2026),
    *_range(2026, (3, 19), (3, 23), "عيد الفطر المبارك"),
    Holiday(date(2026, 4, 13), "عيد شم النسيم", 2026),
    Holiday(date(2026, 4, 25), "عيد تحرير سيناء", 2026),
    Holiday(date(2026, 5, 7), "عيد العمال", 2026),
    Holiday(date(2026, 5, 26), "وقفة عيد الأضحى المبارك", 2026),
    *_range(2026, (5, 27), (5, 31), "عيد الأضحى المبارك"),
    Holiday(date(2026, 6, 18), "رأس السنة الهجرية", 2026),
    Holiday(date(2026, 7, 2), "ثورة ٣٠ يونيو", 2026),
    Holiday(date(2026, 7, 23), "ثورة ٢٣ يوليو", 2026),
    Holiday(date(2026, 8, 27), "المولد النبوي الشريف", 2026),
    Holiday(date(2026, 10, 6), "عيد القوات المسلحة", 2026),
)

#: Every year with a stored source, and nothing else.
HOLIDAY_YEARS: dict[int, tuple[Holiday, ...]] = {2026: _HOLIDAYS_2026}


def decision_for(day: date) -> GazetteDecision | None:
    """The gazette decision closing that day, when one was retrieved."""
    for decision in DECISIONS.get(day.year, ()):
        if decision.day == day:
            return decision
    return None


def grade_for(day: date) -> str:
    """Which kind of source stands behind one day."""
    return GRADE_GAZETTE if decision_for(day) else GRADE_PRESIDENCY


def grades(year: int) -> dict[str, int]:
    """How many days of the year rest on each grade."""
    counted: dict[str, int] = {}
    for holiday in official_holidays(year):
        grade = grade_for(holiday.day)
        counted[grade] = counted.get(grade, 0) + 1
    return counted


def official_holidays(year: int) -> tuple[Holiday, ...]:
    """The holidays stored for one year, or an empty tuple when the year is uncovered."""
    return HOLIDAY_YEARS.get(year, ())


def coverage(year: int) -> str:
    """What kind of source this year's holidays rest on, in words a report can print.

    Three answers, not two: a year with stored dates, a year where a decision is
    known but its printed copy is missing, and a year nothing is known about.
    """
    if year not in HOLIDAY_YEARS:
        known = KNOWN.get(year, ())
        if not known:
            return "غير مغطاة — مفيش أي قرار معروف بالسنة دي"
        parts = [
            f"القرار رقم {item['number']} لسنة {year} — {item['status_ar']}"
            + (f" ({item['covers_ar']})" if item["covers_ar"] else "")
            for item in known
        ]
        stored = sum(1 for item in known if item["status_ar"] == "مخزّن")
        head = (
            f"مغطاة جزئيًا — {stored} قرار مخزّن من {len(known)} معروف"
            if stored
            else "غير مغطاة بالتواريخ — القرارات معروفة ومش مخزّنة"
        )
        return head + ". " + "؛ ".join(parts)
    counted = grades(year)
    from_gazette = counted.get(GRADE_GAZETTE, 0)
    total = sum(counted.values())
    if from_gazette == total:
        return "مغطاة بقرارات في الجريدة الرسمية"
    if from_gazette:
        return f"مغطاة جزئيًا — {from_gazette} من {total} بقرار في الجريدة، والباقي بمصدر أدنى درجة"
    return "مغطاة بمصدر أدنى درجة فقط (صفحة رئاسة الجمهورية)"


def by_day(year: int) -> dict[date, Holiday]:
    """Look one day up by date."""
    return {holiday.day: holiday for holiday in official_holidays(year)}


def source_sha256_matches(year: int) -> bool:
    """Whether every stored page for the year still hashes to its recorded digest."""
    records = [record for record in (SOURCES.get(year), GAZETTE.get(year)) if record]
    records += [item for item in KNOWN.get(year, ()) if item.get("file") and item.get("sha256")]
    if not records:
        return False
    for record in records:
        path = DATA / record["file"]
        if not path.exists():
            return False
        if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
            return False
    return True
