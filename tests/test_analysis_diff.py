"""Two-version comparison for tables and text."""

from __future__ import annotations

from pathlib import Path

import pytest

from omni.analysis.diff import diff_rows, diff_text, digest

BEFORE = [
    {"id": "1", "amount": "100.00", "currency": "EGP"},
    {"id": "2", "amount": "200.00", "currency": "EGP"},
    {"id": "3", "amount": "300.00", "currency": "USD"},
]
AFTER = [
    {"id": "1", "amount": "100.00", "currency": "EGP"},
    {"id": "2", "amount": "250.00", "currency": "EGP"},
    {"id": "4", "amount": "400.00", "currency": "EGP"},
]


class TestTableDiff:
    """Rows are added, removed and changed by key."""

    def test_added_and_removed_rows_are_named(self) -> None:
        """The new key appears as added and the missing key as removed."""
        result = diff_rows(BEFORE, AFTER, key="id")
        assert result.added == ("4",)
        assert result.removed == ("3",)

    def test_a_changed_row_names_the_fields_that_moved(self) -> None:
        """The change carries the field name, the old value and the new one."""
        result = diff_rows(BEFORE, AFTER, key="id")
        assert [change.key for change in result.changed] == ["2"]
        field = result.changed[0].changes[0]
        assert (field.name, field.before, field.after) == ("amount", "200.00", "250.00")

    def test_an_unchanged_row_is_counted_not_listed(self) -> None:
        """An identical row is a number, not noise in the change list."""
        result = diff_rows(BEFORE, AFTER, key="id")
        assert result.unchanged == 1
        assert result.total_changes == 3

    def test_identical_tables_have_no_changes(self) -> None:
        """Comparing a table with itself is empty, not an error."""
        result = diff_rows(BEFORE, BEFORE, key="id")
        assert result.total_changes == 0
        assert result.unchanged == len(BEFORE)


class TestTextDiff:
    """Text is compared line by line."""

    def test_inserted_and_deleted_lines_are_counted(self) -> None:
        """One replaced line is one insertion and one deletion."""
        result = diff_text("a\nb\nc\n", "a\nB\nc\n")
        assert (result.inserted_lines, result.deleted_lines) == (1, 1)

    def test_the_unified_diff_is_kept(self) -> None:
        """The unified diff carries the before and after markers."""
        result = diff_text("a\nb\n", "a\nb\nc\n")
        assert any(line.startswith("+c") for line in result.unified)
        assert result.inserted_lines == 1
        assert result.deleted_lines == 0

    def test_identical_text_has_an_empty_diff(self) -> None:
        """No change means no lines."""
        result = diff_text("same\n", "same\n")
        assert (result.inserted_lines, result.deleted_lines) == (0, 0)


class TestDigest:
    """The digest proves which bytes were compared."""

    def test_the_digest_is_the_sha256_of_the_file(self, tmp_path: Path) -> None:
        """A known content gives its known hash."""
        path = tmp_path / "one.txt"
        path.write_text("abc", encoding="utf-8")
        assert digest(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    def test_two_versions_have_different_digests(self, tmp_path: Path) -> None:
        """One changed byte changes the digest."""
        first = tmp_path / "a.txt"
        second = tmp_path / "b.txt"
        first.write_text("v1", encoding="utf-8")
        second.write_text("v2", encoding="utf-8")
        assert digest(first) != digest(second)

    def test_a_missing_file_raises(self, tmp_path: Path) -> None:
        """A file that does not exist is an error, not an empty digest."""
        with pytest.raises(FileNotFoundError):
            digest(tmp_path / "missing.txt")


class TestRepeatedKeys:
    """A key that repeats must not hide the rows behind it."""

    def test_a_change_on_a_repeated_key_is_reported(self) -> None:
        """Two rows share the key; the first one changed and the diff says so.

        Indexing the rows by key kept only the last row of the key, so the change
        from 100 to 150 disappeared and the table was reported unchanged.
        """
        before = [{"id": "A", "amount": 100}, {"id": "A", "amount": 200}]
        after = [{"id": "A", "amount": 150}, {"id": "A", "amount": 200}]
        result = diff_rows(before, after, key="id")

        assert len(result.changed) == 1
        assert result.changed[0].changes[0].before == 100
        assert result.changed[0].changes[0].after == 150
        assert result.unchanged == 1
        assert result.duplicate_keys == ("A",)

    def test_an_extra_row_on_a_repeated_key_is_an_addition(self) -> None:
        """A fourth row on the same key is added, not a change to the third."""
        before = [{"id": "A", "amount": 100}, {"id": "A", "amount": 200}]
        after = [{"id": "A", "amount": 100}, {"id": "A", "amount": 200}, {"id": "A", "amount": 300}]
        result = diff_rows(before, after, key="id")

        assert result.added == ("A",)
        assert result.changed == ()
        assert result.unchanged == 2

    def test_unique_keys_report_no_duplicates(self) -> None:
        """An ordinary keyed table still compares exactly as before."""
        result = diff_rows(BEFORE, AFTER, key="id")
        assert result.duplicate_keys == ()
        assert result.to_dict()["duplicate_keys"] == []
