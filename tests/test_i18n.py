"""The string catalog, the mirroring rules and the brand file."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from omni.branding import BrandError, load_brand, readable_on, rtl
from omni.branding import catalog as strings

SRC = Path(__file__).resolve().parents[1] / "src"
SHELL = SRC / "omni" / "ui" / "shell"


@pytest.fixture(autouse=True)
def arabic_again():
    """Every test leaves the interface speaking Arabic, as the product does."""
    yield
    strings.set_locale(strings.DEFAULT_LOCALE)
    strings.set_overrides(None)


def test_both_catalogs_carry_the_same_keys() -> None:
    """A key in one language is a key in the other."""
    for locale in strings.LOCALES:
        assert strings.missing_keys(locale) == []


def test_every_catalog_key_has_text_in_both_languages() -> None:
    """No key is left blank in either file."""
    for locale in strings.LOCALES:
        for key, value in strings.load_catalog(locale).items():
            assert value.strip(), f"{locale}:{key} is blank"


def test_translate_answers_in_arabic_by_default() -> None:
    """The product speaks Arabic unless it is told otherwise."""
    assert strings.translate("shell.home.current_project") == "المشروع الحالي"
    assert strings.current_locale() == "ar"


def test_translate_switches_language() -> None:
    """The same key answers in English once the language is switched."""
    strings.set_locale("en")
    assert strings.translate("shell.home.current_project", "en") == "Current project"
    assert strings.t("shell.home.current_project") == "Current project"


def test_unknown_key_is_refused() -> None:
    """A missing key is an error, not a blank label."""
    with pytest.raises(strings.CatalogError):
        strings.translate("shell.home.nowhere")


def test_template_fills_its_placeholders() -> None:
    """A template takes its values and keeps its wording."""
    assert strings.translate("shell.trust.score", score=87) == "درجة الثقة 87"
    english = strings.translate("shell.onboarding.step_of", "en", step=2, total=4, title="Who")
    assert english == "Step 2 of 4 • Who"


def test_template_without_its_value_is_refused() -> None:
    """A template asked for one value too few raises instead of half-rendering."""
    with pytest.raises(strings.CatalogError):
        strings.translate("shell.trust.score")


def test_overrides_lay_a_builds_wording_over_the_catalog() -> None:
    """A white-label build replaces one key without forking the catalog."""
    strings.set_overrides({"shell.home.current_project": "الملف المفتوح"})
    assert strings.t("shell.home.current_project") == "الملف المفتوح"
    strings.set_overrides(None)
    assert strings.t("shell.home.current_project") == "المشروع الحالي"


def test_set_locale_refuses_an_unknown_language() -> None:
    """Only the languages the catalog carries are accepted."""
    with pytest.raises(strings.CatalogError):
        strings.set_locale("fr")


def test_direction_follows_the_language() -> None:
    """Arabic reads right to left, English left to right."""
    assert strings.direction("ar") == "rtl"
    assert strings.direction("en") == "ltr"
    assert rtl.is_rtl("ar-EG") is True
    assert rtl.is_rtl("en-GB") is False


def test_mirrored_icons_flip_only_directional_names() -> None:
    """A back arrow flips in Arabic; a magnifier does not."""
    assert rtl.mirror_icon_name("back", "ar") == "back_mirrored"
    assert rtl.mirror_icon_name("back", "en") == "back"
    assert rtl.mirror_icon_name("search", "ar") == "search"


def test_category_order_reverses_in_arabic() -> None:
    """The first category sits on the right in Arabic, so the list is reversed."""
    values = ["يناير", "فبراير", "مارس"]
    assert rtl.category_order(values, "ar") == ["مارس", "فبراير", "يناير"]
    assert rtl.category_order(values, "en") == values
    assert rtl.category_order(values, "ar") is not values


def test_orient_keeps_values_with_their_labels() -> None:
    """Reversing pairs reverses the labels and their numbers together."""
    pairs = [("أ", 1), ("ب", 2)]
    assert rtl.orient(pairs, "ar") == [("ب", 2), ("أ", 1)]
    assert rtl.orient(pairs, "en") == pairs


def test_axis_alignment_per_direction() -> None:
    """A categorical axis begins on the right in Arabic."""
    assert rtl.axis_alignment("ar") == "right"
    assert rtl.axis_alignment("en") == "left"


def test_load_brand_reads_a_file_and_validates_it(tmp_path: Path) -> None:
    """A brand file becomes a validated configuration, logo and all."""
    mark = tmp_path / "mark.png"
    mark.write_bytes(b"not really a png")
    path = tmp_path / "brand.json"
    path.write_text(
        json.dumps(
            {
                "name": "Acme Analyzer",
                "accent": "#8AB4F8",
                "logo": "mark.png",
                "locale": "en",
                "theme": "dark",
                "strings": {"shell.common.home": "Start"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    brand = load_brand(path)
    assert brand.name == "Acme Analyzer"
    assert brand.logo == mark
    assert brand.locale == "en"
    assert brand.theme == "dark"
    assert brand.strings == {"shell.common.home": "Start"}


def test_load_brand_refuses_an_unknown_key(tmp_path: Path) -> None:
    """A typo in the brand file is refused, not ignored."""
    path = tmp_path / "brand.json"
    path.write_text(json.dumps({"name": "Acme", "colour": "#0B5FFF"}), encoding="utf-8")
    with pytest.raises(BrandError):
        load_brand(path)


def test_load_brand_refuses_an_unreadable_accent(tmp_path: Path) -> None:
    """An accent that cannot be read on its surface stops the build."""
    path = tmp_path / "brand.json"
    path.write_text(json.dumps({"name": "Acme", "accent": "#F5F7FA"}), encoding="utf-8")
    with pytest.raises(BrandError):
        load_brand(path)


def test_readable_on_picks_the_higher_contrast() -> None:
    """Text on a white-label accent is black or white, whichever reads."""
    assert readable_on("#0B5FFF") == "#FFFFFF"
    assert readable_on("#FFE066") == "#000000"


def _arabic_literals(path: Path) -> list[str]:
    """The Arabic string literals in one module, docstrings aside."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    docstrings = set()
    for node in ast.walk(tree):
        is_scope = isinstance(
            node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        )
        if is_scope and node.body and isinstance(node.body[0], ast.Expr):
            docstrings.add(id(node.body[0].value))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in docstrings:
            continue
        if any("\u0600" <= character <= "\u06ff" for character in node.value):
            found.append(f"{path.name}:{node.lineno}: {node.value}")
    return found


def test_shell_strings_all_come_from_the_catalog() -> None:
    """No screen carries a hard-coded Arabic label any more."""
    offenders = [item for path in sorted(SHELL.glob("*.py")) for item in _arabic_literals(path)]
    assert offenders == []


def test_the_shell_asks_the_catalog_for_its_text() -> None:
    """Every shell module that shows text imports the catalog."""
    for path in sorted(SHELL.glob("*.py")):
        if _arabic_literals(path) or path.name == "__init__.py":
            continue
        text = path.read_text(encoding="utf-8")
        if 't("' in text:
            assert "from omni.branding.catalog import t" in text, path.name


def _cross_source_keys_in_code() -> tuple[set[str], set[str]]:
    """مفاتيح `shell.cross_source.*` اللي الكود بيناديها، والبواكيء اللي بيبنيها.

    المفتاح ممكن يتكتب حرفيًا (`t("shell.cross_source.title")`)، أو يتبني من
    بادئة (`f"shell.cross_source.summary.{key}"`) — والتاني بيتفحص بالبادئة
    لأنه مش معروف قبل التشغيل.
    """
    text = "\n".join(path.read_text(encoding="utf-8") for path in (SRC / "omni").rglob("*.py"))
    literal = set(re.findall(r"""["'](shell\.cross_source\.[A-Za-z0-9_.]*)["']""", text))
    prefixes = set(re.findall(r"""["'](shell\.cross_source\.[A-Za-z0-9_.]*\.)\{""", text))
    return literal, prefixes


def test_every_cross_source_key_the_code_calls_exists_in_the_catalog() -> None:
    """المفتاح اللي الشاشة بتناديه موجود، وإلا الفرع اللي فيه بيقع وقت الرسم.

    `t()` بترمي `CatalogError` على مفتاح مش موجود، فالمفتاح الغلط مش بيبان في
    اختبار — بيبان لما حد يفتح الفرع اللي فيه. الاختبار ده بيمسكه قبل كده.
    """
    literal, _prefixes = _cross_source_keys_in_code()
    assert literal, "مفيش مفاتيح cross_source في الكود؟ الاختبار نفسه بايظ"
    for locale in strings.LOCALES:
        catalog = strings.load_catalog(locale)
        for key in sorted(literal):
            # `count_of` بياخد الجذر (`...rows`) وبيبني منه `.one/.two/.few/.many`،
            # فالجذر نفسه مش لازم يكون مفتاح.
            plural = [key + form for form in (".one", ".two", ".few", ".many")]
            if key not in catalog:
                assert any(form in catalog for form in plural), (
                    f"{locale}: {key} مستخدم ومش في الكتالوج"
                )
            if any(form in catalog for form in plural):
                for form in plural:
                    assert form in catalog, f"{locale}: {form} ناقص"


def test_every_cross_source_key_in_the_catalog_is_read_somewhere() -> None:
    """مفتاح في الكتالوج ومحدش بيناديه = اسم قديم اتغيّر ومحدش شاف.

    المفتاح الميت بيبان كأنه شغال: موجود في الملفين، ومترجم، ومحدش بيقراه.
    """
    literal, prefixes = _cross_source_keys_in_code()
    for locale in strings.LOCALES:
        catalog = strings.load_catalog(locale)
        dead = [
            key
            for key in catalog
            if key.startswith("shell.cross_source.")
            and key not in literal
            and not any(key.startswith(prefix) for prefix in prefixes)
            and key.rsplit(".", 1)[0] not in literal
        ]
        assert dead == [], f"{locale}: مفاتيح محدش بيقراها {dead}"
