"""Keys that keep one entity on one key when two systems typed it differently.

Each class here is one way a real register writes the same name twice: a legal form
printed with dots, a Latin name typed with accents, an Arabic particle written joined
in one system and split in another, and the transliterated article. Before the keys
folded them, each of these made one entity score as two, and a split entity hides
that two rows are the same customer.

The last class is the other side of the same coin: folding must not merge two
businesses that only share a word.
"""

from __future__ import annotations

from omni.analysis.cross_source.keys import (
    address_tokens,
    name_key,
    name_tokens,
    token_set_score,
)


class TestADottedLegalForm:
    """A suffix printed with dots is the same suffix printed without them."""

    def test_a_latin_suffix_with_dots_is_the_same_suffix(self) -> None:
        """A latin suffix with dots is the same suffix."""
        assert name_tokens("Al Noor S.A.E.") == name_tokens("AL NOOR SAE")
        assert token_set_score("Al Noor S.A.E.", "AL NOOR SAE") == 1.0

    def test_an_arabic_suffix_with_dots_is_dropped_like_the_plain_one(self) -> None:
        """An arabic suffix with dots is dropped like the plain one."""
        assert name_tokens("شركة النور ش.م.م") == name_tokens("شركة النور")
        assert token_set_score("شركة النور ش.م.م", "شركة النور ش م م") == 1.0

    def test_the_punctuation_of_one_name_cannot_change_its_key(self) -> None:
        """The punctuation of one name cannot change its key."""
        assert name_key("Al Noor Trading Co.") == name_key("AL NOOR TRADING CO")

    def test_a_building_number_survives_the_fold(self) -> None:
        """A building number survives the fold."""
        assert "15" in address_tokens("15 شارع الجلاء، القاهرة")


class TestALatinNameWithAccents:
    """An accent is a printing detail, not a different business."""

    def test_an_accented_name_and_the_same_name_plain_are_one_name(self) -> None:
        """An accented name and the same name plain are one name."""
        assert name_tokens("Café Central") == name_tokens("Cafe Central")
        assert token_set_score("Café Central", "Cafe Central") == 1.0

    def test_a_german_or_turkish_letter_folds_to_its_base(self) -> None:
        """A german or turkish letter folds to its base."""
        assert name_tokens("Müller GmbH") == name_tokens("Muller")
        assert name_tokens("Şişli Ticaret") == name_tokens("Sisli Ticaret")


class TestAnArabicNameParticle:
    """«عبد الله» written joined and written split is one name, not two."""

    def test_a_split_particle_and_a_joined_one_are_one_token(self) -> None:
        """A split particle and a joined one are one token."""
        assert name_tokens("عبد الله للتجارة") == name_tokens("عبدالله للتجارة")
        assert token_set_score("عبد الله للتجارة", "عبدالله للتجارة") == 1.0

    def test_two_different_particles_stay_two_different_names(self) -> None:
        """Two different particles stay two different names."""
        assert name_tokens("عبد الرحمن") != name_tokens("عبد الله")
        assert token_set_score("عبد الرحمن", "عبد الله") == 0.0

    def test_ibn_written_bin_and_written_ibn_is_one_name(self) -> None:
        """Ibn written bin and written ibn is one name."""
        assert token_set_score("محمد بن سعيد", "محمد ابن سعيد") == 1.0

    def test_a_joined_particle_word_keeps_its_second_half(self) -> None:
        """A joined particle word keeps its second half."""
        assert name_tokens("أبو بكر") == name_tokens("ابوبكر")
        assert name_tokens("أبو بكر") != name_tokens("أبو بكرى")


class TestTheArticleAndTheTransliteration:
    """The article names nothing, in either script."""

    def test_the_transliterated_article_is_not_identity(self) -> None:
        """The transliterated article is not identity."""
        assert token_set_score("Al Noor Trading Co.", "Noor Trading") == 1.0

    def test_the_arabic_article_and_the_legal_form_are_not_identity(self) -> None:
        """The arabic article and the legal form are not identity."""
        assert name_tokens("شركة النور للتجارة") == name_tokens("النور للتجارة")


class TestFoldingKeepsTwoBusinessesApart:
    """Folding is for spelling, not for vocabulary: two trades stay two businesses."""

    def test_two_trades_under_one_name_are_not_one_entity(self) -> None:
        """Two trades under one name are not one entity."""
        assert token_set_score("النور للتجارة", "النور للمقاولات") < 1.0

    def test_two_streets_are_not_one_address(self) -> None:
        """Two streets are not one address."""
        assert address_tokens("15 شارع الجلاء، القاهرة") != address_tokens("15 شارع الهرم، الجيزة")
