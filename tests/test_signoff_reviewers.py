"""قائمة الخبراء: بيانات يقراها البرنامج ويحفظها، والمعرّف مش الاسم.

محمد قال «خلي اسم الخبير قابل للتعديل»، وهو مش مبرمج. الاختبارات دي بتثبت إن
الاسم بيانات في ملف البرنامج بيقراه، إن التعديل بيمشي من غير ما يتغيّر المعرّف،
وإن أي تسجيل بيشاور على معرّف موجود ونشط — مش على اسم مكتوب بالكلام.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from omni.assurance.reviewers import (
<<<<<<< HEAD
    FILE_NAME,
=======
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)
    REVIEWER_ID,
    ReviewerError,
    ReviewerList,
    default_path,
    load_reviewers,
    parse_reviewers,
    save_reviewers,
<<<<<<< HEAD
    shipped_path,
    user_path,
=======
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)
)

ROOT = Path(__file__).resolve().parents[1]
SIGNOFF = ROOT / "docs" / "signoff"
RECORDS = sorted(path for path in SIGNOFF.glob("*.md") if path.name != "README.md")

#: القايمة اللي محمد قالها بالاسم في 2026-12-10.
EXPECTED_NAMES = ("محمد حسين", "خبير مثال ب", "خبير مثال ج")
EXPECTED_IDS = ("reviewer-example-one", "reviewer-example-two", "reviewer-example-three")


def _copy(tmp_path: Path) -> Path:
<<<<<<< HEAD
    """نسخة من الملف المسلَّم في مجلد مؤقت، عشان الاختبار ما يلمسش الشجرة."""
    target = tmp_path / "reviewers.json"
    shutil.copy(shipped_path(), target)
=======
    """نسخة من الملف الأصلي في مجلد مؤقت، عشان الاختبار ما يلمسش الشجرة."""
    target = tmp_path / "reviewers.json"
    shutil.copy(default_path(), target)
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)
    return target


def test_the_shipped_list_is_the_three_people_the_user_named() -> None:
    """الملف اللي بيقراه البرنامج فيه التلات أسماء بمعرّفات ثابتة."""
    reviewers = load_reviewers()
    assert reviewers.names() == EXPECTED_NAMES
    assert tuple(entry.id for entry in reviewers.reviewers) == EXPECTED_IDS
    assert all(entry.active for entry in reviewers.reviewers)


<<<<<<< HEAD
def test_the_shipped_copy_is_the_config_file_in_the_tree() -> None:
    """النسخة المسلَّمة هي `config/reviewers.json`، مش ملف في مجلد الوثائق."""
    assert shipped_path() == ROOT / "config" / "reviewers.json"
    assert shipped_path().is_file()


def test_the_app_reads_and_writes_the_users_own_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """التعديل بيتكتب في مجلد حالة المستخدم، والقراءة بتفضّله على النسخة المسلَّمة."""
    monkeypatch.setenv("OMNI_STATE_DIR", str(tmp_path / "state"))
    mine = user_path()
    assert mine == tmp_path / "state" / FILE_NAME
    assert default_path() == shipped_path()  # لسه مفيش نسخة للمستخدم
    updated, _ = load_reviewers().with_added("أحمد فتحي")
    assert save_reviewers(updated) == mine
    assert mine.is_file()
    assert default_path() == mine
    assert load_reviewers().names()[-1] == "أحمد فتحي"
    assert shipped_path().read_text(encoding="utf-8") != mine.read_text(encoding="utf-8")
=======
def test_the_default_path_is_the_config_file_the_program_reads() -> None:
    """المكان هو `config/reviewers.json`، مش مجلد الوثائق."""
    assert default_path() == ROOT / "config" / "reviewers.json"
    assert default_path().is_file()
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)


def test_a_new_reviewer_is_saved_and_read_back(tmp_path: Path) -> None:
    """إضافة خبير: بيتكتب على القرص، والقارئ بيرجّعه بنفس الاسم."""
    path = _copy(tmp_path)
    reviewers = load_reviewers(path)
    updated, entry = reviewers.with_added("أحمد فتحي", "Ahmed Fathy")
    save_reviewers(updated, path)
    reloaded = load_reviewers(path)
    assert reloaded.get(entry.id) is not None
    assert reloaded.get(entry.id).name_ar == "أحمد فتحي"  # type: ignore[union-attr]
    assert reloaded.names() == (*EXPECTED_NAMES, "أحمد فتحي")
    assert REVIEWER_ID.match(entry.id)


def test_a_renamed_reviewer_keeps_the_id_a_signature_points_at(tmp_path: Path) -> None:
    """تعديل الاسم ما بيلمسش المعرّف، فالتسجيل الموقّع قبله يفضل مربوطًا بنفس الشخص."""
    path = _copy(tmp_path)
    updated = load_reviewers(path).with_renamed("reviewer-example-three", name_ar="خبير مثال ج محمد")
    save_reviewers(updated, path)
    reloaded = load_reviewers(path)
    assert reloaded.require("reviewer-example-three").name_ar == "خبير مثال ج محمد"
    assert reloaded.require("reviewer-example-three").id == "reviewer-example-three"


def test_deactivating_keeps_the_name_and_drops_it_from_the_active_list(tmp_path: Path) -> None:
    """الإيقاف مش مسح: الخبير بيفضل معروفًا، بس مايتقبلش توقيع جديد."""
    path = _copy(tmp_path)
    updated = load_reviewers(path).with_active("reviewer-example-two", False)
    save_reviewers(updated, path)
    reloaded = load_reviewers(path)
    assert reloaded.require("reviewer-example-two").active is False
    assert "reviewer-example-two" not in {entry.id for entry in reloaded.active()}
    assert reloaded.names() == EXPECTED_NAMES


def test_a_name_typed_into_the_id_field_is_refused() -> None:
    """اسم بالكلام في خانة المعرّف بيترفض: الربط بالمعرّف، مش بالنص."""
    payload = {"schema": 1, "reviewers": [{"id": "محمد حسين", "name_ar": "محمد حسين"}]}
    with pytest.raises(ReviewerError, match="معرّف مراجع غير صالح"):
        parse_reviewers(payload)


def test_two_reviewers_cannot_share_one_id() -> None:
    """معرّف مكرر بيترفض، وإلا تسجيل واحد بيبقى بيشاور على شخصين."""
    payload = {
        "schema": 1,
        "reviewers": [
            {"id": "reviewer-a", "name_ar": "أحمد"},
            {"id": "reviewer-a", "name_ar": "محمود"},
        ],
    }
    with pytest.raises(ReviewerError, match="مكرر"):
        parse_reviewers(payload)


def test_an_unknown_id_is_a_named_failure(tmp_path: Path) -> None:
    """معرّف مش في القائمة بيرمي خطأ باسمه، مش بيرجّع لا شيء بهدوء."""
    with pytest.raises(ReviewerError, match="reviewer-nobody"):
        load_reviewers(_copy(tmp_path)).require("reviewer-nobody")


def test_a_file_of_another_schema_is_refused() -> None:
    """ملف بنسخة أعلى من اللي القارئ بيفهمها بيترفض بدل ما يتقرأ ناقص."""
    with pytest.raises(ReviewerError, match="نسخة ملف غير معروفة"):
        parse_reviewers({"schema": 99, "reviewers": []})


def test_a_blank_name_is_refused() -> None:
    """اسم فاضي أو حرف واحد مش اسم خبير."""
    with pytest.raises(ReviewerError, match="أقصر من"):
        ReviewerList().with_added(" ")


def test_a_missing_file_is_an_error_not_an_empty_list(tmp_path: Path) -> None:
    """ملف مش موجود خطأ، لأن القائمة الفاضية معناها مفيش حد يقدر يوقّع."""
    with pytest.raises(ReviewerError, match="مش موجود"):
        load_reviewers(tmp_path / "nope.json")


def test_saving_is_atomic_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    """الحفظ بيستبدل الملف مرة واحدة، وما بيسيبش ملفات مؤقتة حواليه."""
    path = _copy(tmp_path)
    save_reviewers(load_reviewers(path).with_renamed("reviewer-example-three", name_ar="خبير مثال ج م."), path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["reviewers.json"]
    assert load_reviewers(path).require("reviewer-example-three").name_ar == "خبير مثال ج م."


def test_a_failed_save_leaves_the_old_file_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """لو الكتابة فشلت، الملف القديم يفضل صالح والقائمة القديمة تفضل مقروءة."""
    path = _copy(tmp_path)
    before = path.read_text(encoding="utf-8")

    def _boom(*_: object, **__: object) -> None:
        raise OSError("القرص ممتلئ")

    monkeypatch.setattr(os, "replace", _boom)
    updated, _ = load_reviewers(path).with_added("أحمد فتحي")
    with pytest.raises(OSError, match="القرص ممتلئ"):
        save_reviewers(updated, path)
    assert path.read_text(encoding="utf-8") == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["reviewers.json"]


def test_every_record_points_at_an_id_and_not_at_a_name() -> None:
    """كل تسجيل فيه خانة المعرّف، وفيها معرّف من القائمة أو شرطة."""
    reviewers = load_reviewers()
    for path in RECORDS:
        fields = dict(
<<<<<<< HEAD
            re.findall(r"^- \*\*(.+?):\*\*[ \t]*(.*)$", path.read_text(encoding="utf-8"), re.M)
=======
            re.findall(r"^- \*\*(.+?):\*\*\s*(.*)$", path.read_text(encoding="utf-8"), re.M)
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)
        )
        assert "معرّف المراجع" in fields, f"{path.name} ناقصه خانة المعرّف"
        reference = fields["معرّف المراجع"]
        if fields["الحالة"] == "unreviewed":
<<<<<<< HEAD
            assert reference in {"", "—"}, f"{path.name} غير مراجَع وبيشاور على {reference}"
=======
            assert reference == "—", f"{path.name} غير مراجَع وبيشاور على {reference}"
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)
        else:
            assert reference in {entry.id for entry in reviewers.reviewers}


def test_no_expert_name_is_written_as_free_text() -> None:
    """مفيش اسم خبير مكتوب في كود أو وثيقة: الاسم في الملف بس."""
    names = [name for name in EXPECTED_NAMES if name != "خبير مثال ج"]
<<<<<<< HEAD
    allowed = {shipped_path().resolve()}
=======
    allowed = {default_path().resolve()}
>>>>>>> A9: وحدة الخبراء وشاشتهم وملف بياناتهم (شغل لين B)
    hits: list[str] = []
    for path in [
        *SIGNOFF.glob("*.md"),
        *(ROOT / "src").rglob("*.py"),
    ]:
        text = path.read_text(encoding="utf-8")
        for name in names:
            if _standalone(text, name):
                hits.append(f"{path.relative_to(ROOT)}: {name}")
    assert not hits, "أسماء خبراء مكتوبة كنص حر: " + ", ".join(hits)
    assert allowed  # الملف نفسه هو المكان المسموح


def _standalone(text: str, name: str) -> bool:
    """الاسم قائم بنفسه: «محمد حسين» مش بداية «محمد حسين شعيد» ولا جزء من جملة.

    الشرط اللي بعده إن مفيش حرف عربي بعده (ولا بعد مسافة)، لأن «محمد حسين شعيد»
    هو اسم صاحب البرنامج، و«محمد حسين» لوحده هو المراجع.
    """
    pattern = rf"(?<![\w\u0600-\u06FF]){re.escape(name)}(?![\w\u0600-\u06FF])(?!\s+[\u0600-\u06FF])"
    return re.search(pattern, text) is not None


def test_the_scan_tells_the_owner_apart_from_a_reviewer() -> None:
    """اسم صاحب البرنامج «محمد حسين شعيد» مش هو المراجع «محمد حسين»."""
    assert not _standalone("محمد حسين شعيد", "محمد حسين")
    assert _standalone("المراجع: محمد حسين", "محمد حسين")


def test_the_gate_reads_the_same_file_the_screen_writes(tmp_path: Path) -> None:
    """البوابة والشاشة مصدر واحد: تعديل الملف بيغيّر اللي البوابة بتقبله."""
    path = _copy(tmp_path)
    save_reviewers(load_reviewers(path).with_active("reviewer-example-one", False), path)
    reloaded = load_reviewers(path)
    assert reloaded.require("reviewer-example-one").active is False
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == 1
