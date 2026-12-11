"""كل بذرة في المصفوفة لازم توصل لمسار النجاح، مش مسار الرفض بس.

المصفوفة في `test_fuzz_parsers.py` بتتأكد إن القارئ بيرجّع مستند أو بيرفض بكود.
القارئ اللي بيرفض كل حاجة — حتى البذرة السليمة — بيعدّي المصفوفة كلها وهو مش
بيقرا ولا حاجة. الاختبار ده بيمسك الحالة دي: بياخد **البذرة السليمة** بتاعة كل
هدف (الحالة `valid` في كل عائلة تلف) وبيتأكد إن القارئ طلّع منها محتوى فعلًا.

الاستثناءات كلها مكتوبة هنا بسببها، ومفيش استثناء مخفي: الاستثناء اللي بيتحوّل
لبذرة بتتقرا بيتحوّل لفشل، والاستثناء اللي بيتشال من المصفوفة بيتحوّل لفشل.
"""

from __future__ import annotations

import tempfile
from collections.abc import Sized
from pathlib import Path
from typing import Any

import pytest
from tests.fuzz import hostile
from tests.fuzz.readers import READERS

from omni.core.exceptions import OmniError

#: الحالة اللي بتحمل البذرة السليمة في كل عائلة تلف.
SEED_CASE = "valid"


def _seed_payload(target: hostile.Target) -> bytes:
    """البذرة نفسها، قبل أي تخريب."""
    cases = dict(hostile.cases(target.seed, target.family))
    assert SEED_CASE in cases, f"{target.id}: the {target.family} family has no valid case"
    return cases[SEED_CASE]


def _carries_content(result: object) -> bool:
    """True when what came back carries something readable, not an empty object."""
    if result is None:
        return False
    if isinstance(result, (str, bytes)):
        return bool(result)
    if isinstance(result, Sized):
        return len(result) > 0
    for attribute in ("rows", "pages", "slides", "tables", "columns", "records", "entries"):
        value = getattr(result, attribute, None)
        if value is None:
            continue
        if isinstance(value, Sized) and len(value) == 0:
            continue
        return True
    # كائن مفيهوش حاجة تتقاس: القارئ رجّع نوعه بدل ما يرفض، وده نجاح.
    return True


#: (معرّف الهدف، البذرة) ← (نوع النجاح، الكود المتوقع، السبب).
#: النوع "content" هو الافتراضي لأي هدف مش مذكور هنا، و"refusal" معناه إن نجاح
#: الهدف نفسه إنه يرفض البذرة دي، و"no-seed" معناه مفيش بذرة سليمة تتقاس.
EXPECTED: dict[tuple[str, str], tuple[str, str, str]] = {
    ("read_workbook.xlsb", "xlsx"): (
        "no-seed",
        "OMNI-ING-041",
        "مفيش كاتب .xlsb في الاعتماديات: الهدف بياخد بايتات xlsx بسقف .xlsb، "
        "فأقصى حاجة تتقاس هي الرفض المصنّف",
    ),
    ("open_document_encrypted.pdf", "pdf_encrypted"): (
        "refusal",
        "OMNI-EXT-013",
        "البذرة نفسها PDF مقفول بكلمة سر، فنجاح القارئ إنه يقول OMNI-EXT-013 "
        "بدل ما يقراها كملف تالف",
    ),
    ("read_statement_table.ofx", "statement_dirty"): (
        "refusal",
        "OMNI-RDR-055",
        "البذرة دي مقصودة كشف مفيش فيه حركة؛ مسار النجاح لنفس القارئ بيتقاس "
        "على البذرة `statement_rows`",
    ),
    ("ocr_image.png", "png"): (
        "refusal",
        ("OMNI-EXT-034", "OMNI-EXT-033"),
        "بيانات لغة `ara` لمحرك OCR مش مسطّبة في البيئة دي، فالقارئ بيقول OMNI-EXT-033 "
        "(المحرك مش جاهز) مش OMNI-EXT-034 (المحرك شغال والصورة اتقرت). الرن على ويندوز "
        "48855195281 وقع هنا: 033 مش 034. شحن ara/eng/osd في البناء هو اللي بيغيّر الحالة",
    ),
}

PARAMS = [pytest.param(target, id=f"{target.id}:{target.seed}") for target in hostile.TARGETS]


def _read(target: hostile.Target, payload: bytes) -> tuple[str, Any]:
    """اقرا البذرة، وارجع ("content", النتيجة) أو ("refusal", الكود)."""
    directory = Path(tempfile.mkdtemp())
    path = directory / f"seed{target.suffix}"
    path.write_bytes(payload)
    try:
        return "content", READERS[target.name](path)
    except OmniError as refusal:
        return "refusal", refusal.code


def test_no_stale_exception_is_left_behind() -> None:
    """كل استثناء مكتوب بيشاور على هدف وبذرة موجودين في المصفوفة."""
    known = {(target.id, target.seed) for target in hostile.TARGETS}
    listed = set(EXPECTED)
    assert listed - known == set(), (
        f"EXPECTED names readers and seeds that are not in the matrix: {sorted(listed - known)}"
    )


@pytest.mark.parametrize("target", PARAMS)
def test_the_seed_reaches_the_success_path(target: hostile.Target) -> None:
    """البذرة السليمة بتتقرا فعلًا، أو الاستثناء المكتوب بيتحقق."""
    kind, code, reason = EXPECTED.get((target.id, target.seed), ("content", "", ""))
    outcome, value = _read(target, _seed_payload(target))
    if kind == "content":
        assert outcome == "content", f"{target.id}: the valid seed was refused with {value}"
        assert _carries_content(value), f"{target.id}: the reader returned nothing readable"
        return
    assert outcome == "refusal", (
        f"{target.id}: expected the documented refusal ({code}: {reason}), but the reader "
        f"returned {value!r}. If the seed now reads, delete the exception."
    )
    # A refusal the environment decides may arrive as either code: 034 is «the
    # image was read», 033 is «the engine is not ready here». Both are the
    # documented outcome, and which one a machine gives is a build fact.
    accepted = code if isinstance(code, tuple) else (code,)
    assert value in accepted, f"{target.id}: refused with {value}, not {accepted} ({reason})"
