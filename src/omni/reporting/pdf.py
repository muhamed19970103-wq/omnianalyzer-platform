"""PDF export through the same document the reader would open in Word.

Arabic shaping and bidirectional reordering are a text-layout job, so the PDF
is produced by converting the Word export with LibreOffice rather than by
drawing glyphs here. The converter is run headless with a private profile, and
its output is checked before the path is returned.

Both the profile and the intermediate document live in that private folder and
are removed when the export is done: the reader asked for a PDF, so a PDF is
what lands beside their files.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from omni.reporting.model import Report, ReportError
from omni.reporting.word import APPENDIX_HEADING, to_docx

__all__ = ["to_pdf"]

PROFILE_PREFIX = "omni-libreoffice-"

#: How long one conversion may take before it is given up on.
CONVERSION_TIMEOUT_SECONDS = 300

#: أقصر تقرير يستحق صفحة فهرس. تقرير من صفحة أو صفحتين، صفحة الفهرس بتاخد
#: نصه، والقارئ بيقلب صفحة عشان يقرا فهرس صفحتين.
TOC_MINIMUM_PAGES = 4


def _user_installation(profile: Path) -> str:
    r"""The ``-env:UserInstallation`` argument: a real file URI, on every platform.

    على لينكس المسار المطلق بيطلع نفس الشكل (`file:///tmp/...`)، فالتغيير ساكت
    هناك. على ويندوز `file://C:\...` مش URI صالح: لازم `file:///C:/...`. من
    غيرها LibreOffice بيتجاهل البروفايل اللي إحنا عاملينه ويكتب في بروفايل
    المستخدم، فتحويلين في نفس الوقت بيتخانقوا على نفس الملف، والتحويل بيفشل
    برسالة مالهاش علاقة بالسبب.
    """
    return f"-env:UserInstallation={profile.as_uri()}"


def _convert(converter: str, docx: Path, profile: Path) -> Path:
    """Run LibreOffice over one document and hand back the PDF it wrote."""
    command = [
        converter,
        _user_installation(profile),
        "--headless",
        "--norestore",
        "--convert-to",
        "pdf",
        "--outdir",
        str(profile),
        str(docx),
    ]
    done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
        command,
        capture_output=True,
        text=True,
        timeout=CONVERSION_TIMEOUT_SECONDS,
        check=False,
    )
    produced = profile / (docx.stem + ".pdf")
    if done.returncode != 0 or not produced.exists():
        raise ReportError(f"PDF conversion failed: {done.stderr.strip()[:400]}")
    if produced.stat().st_size == 0:
        raise ReportError("PDF conversion produced an empty file")
    return produced


def _squash(text: str) -> str:
    """الحروف بس: مستخرج الـPDF بيرتّب الأرقام والعلامات في مكان تاني في السطر."""
    return "".join(character for character in text if character.isalpha())


def _page_count(pdf: Path) -> int:
    """عدد صفحات الملف اللي اتولد، عشان الفهرس يتقرر على الورق مش على التوقع."""
    import pymupdf  # noqa: PLC0415 - a reading dependency of the PDF pass

    return pymupdf.open(pdf).page_count


def _headings(report: Report, lang: str) -> list[str]:
    """عناوين الفهرس: أقسام التقرير، وبعدهم ملحق المصادر لو التقرير له مصادر.

    الملحق بيتطبع بعد آخر قسم ومش قسم في ``report.sections``، فكان بيتطبع صفحة
    لوحده وبيغيب عن الفهرس.
    """
    headings = [
        section.heading_ar if lang == "ar" else section.heading_en for section in report.sections
    ]
    if report.sources():
        headings.append(APPENDIX_HEADING[lang])
    return headings


def _heading_pages(pdf: Path, headings: Sequence[str], skip: int) -> dict[str, int]:
    """الصفحة اللي كل عنوان بيبدأ فيها فعليًا في الـPDF."""
    import pymupdf  # noqa: PLC0415 - a reading dependency of the PDF pass

    document = pymupdf.open(pdf)
    texts = [_squash(page.get_text()) for page in document]
    found: dict[str, int] = {}
    for heading in headings:
        needle = _squash(heading)
        for index in range(min(skip, len(texts)), len(texts)):
            if needle and needle in texts[index]:
                found[heading] = index + 1
                break
    return found


def _toc_pages(pdf: Path, lang: str) -> int:
    """كام صفحة فهرس في أول الملف، عشان البحث عن العناوين ما يلاقيهاش في الفهرس.

    الفهرس نفسه فيه كل العناوين، فمن غير ما نتخطاه أول عنوان بيتلاقى في صفحة
    الفهرس ورقمه يطلع غلط.
    """
    import pymupdf  # noqa: PLC0415 - a reading dependency of the PDF pass

    needle = _squash("الفهرس" if lang == "ar" else "Contents")
    count = 0
    for page in pymupdf.open(pdf):
        if needle and needle in _squash(page.get_text()):
            count += 1
        else:
            break
    return count or 1


def to_pdf(report: Report, path: str | Path, *, lang: str = "ar") -> Path:
    """Write the report to a PDF, or refuse with the reason."""
    converter = shutil.which("soffice") or shutil.which("libreoffice")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if converter is None:
        # No converter on this machine: a reader who asked for a PDF still gets
        # one, drawn here rather than converted. The order, the tables, the page
        # numbers and the figures are the same — the *text layer* is not: Arabic
        # is stored as its shaped forms, so searching or copying it does not find
        # the original letters (Latin and digits copy normally). The limit is in
        # pdf_arabic's docstring and in docs/user/guide-ar.md, where the reader
        # meets it.
        from omni.reporting.pdf_arabic import write_arabic_report  # noqa: PLC0415 - the fallback

        try:
            write_arabic_report(report, target, lang=lang)
        except Exception as exc:  # a broken fallback must say why, not crash
            raise ReportError(f"PDF export failed: {exc}") from exc
        return target
    profile = Path(tempfile.mkdtemp(prefix=PROFILE_PREFIX))
    try:
        # The Word document is written inside the private folder, not beside the
        # PDF: a reader who asked for report.pdf should not find report.docx there
        # too, and the copy that was converted is the copy that is removed.
        stem = target.stem
        first = _convert(converter, to_docx(report, profile / f"{stem}.docx", lang=lang), profile)
        if _page_count(first) < TOC_MINIMUM_PAGES:
            shutil.move(str(first), str(target))
            return target
        headings = _headings(report, lang)
        # الفهرس بيتكتب بأرقام نائبة (٠)، والرندر بيقرا الصفحات الحقيقية من الورق،
        # وبعدين يتكتب تاني بالأرقام المقاسة ويتأكد إنها مطابقة. مش بنخمّن إزاحة:
        # الفهرس ممكن ياخد صفحة جديدة وممكن يحل مكان صفحة فاضية، والحالتين
        # حصلوا فعلًا.
        entries = [(heading, 0) for heading in headings]
        for _ in range(4):
            docx = to_docx(report, profile / f"{stem}-toc.docx", lang=lang, toc=entries)
            produced = _convert(converter, docx, profile)
            measured = _heading_pages(produced, headings, skip=_toc_pages(produced, lang))
            if len(measured) == len(headings) and all(
                measured.get(heading) == page for heading, page in entries
            ):
                shutil.move(str(produced), str(target))
                return target
            if len(measured) < len(headings):
                break
            entries = [(heading, measured.get(heading, page)) for heading, page in entries]
        # الفهرس مش بيستقر: التقرير بيتنشر من غير فهرس بدل ما يفشل. ورقة كاملة
        # بلا فهرس أنفع من ورقة مش موجودة.
        shutil.move(str(first), str(target))
        return target
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return target
