"""Tests for deterministic identifiers and canonical JSON."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from omni.core.ids import (
    CanonicalizationError,
    canonical_json,
    is_sha256_hex,
    sha256_file,
    sha256_hex,
    sha256_text,
    stable_id,
)


def test_canonical_json_is_key_order_independent() -> None:
    first = {"b": 1, "a": 2, "c": {"z": 1, "y": 2}}
    second = {"c": {"y": 2, "z": 1}, "a": 2, "b": 1}
    assert canonical_json(first) == canonical_json(second)
    assert canonical_json(first) == b'{"a":2,"b":1,"c":{"y":2,"z":1}}'


def test_canonical_json_distinguishes_decimal_from_string() -> None:
    assert canonical_json(Decimal("1.10")) != canonical_json("1.10")
    assert json.loads(canonical_json(Decimal("1.10"))) == {"$decimal": "1.10"}
    # Decimal preserves trailing zeros; that is intentional, it is a real difference.
    assert canonical_json(Decimal("1.10")) != canonical_json(Decimal("1.1"))


def test_canonical_json_float_is_exact_hex() -> None:
    payload = json.loads(canonical_json(0.1))
    assert payload == {"$float": (0.1).hex()}
    assert float.fromhex(payload["$float"]) == 0.1


def test_canonical_json_handles_nan_and_infinity() -> None:
    assert json.loads(canonical_json(float("nan"))) == {"$float": "nan"}
    assert json.loads(canonical_json(float("inf"))) == {"$float": "inf"}
    assert json.loads(canonical_json(float("-inf"))) == {"$float": "-inf"}


def test_canonical_json_rejects_naive_datetime() -> None:
    with pytest.raises(CanonicalizationError, match="naive datetime"):
        canonical_json(datetime(2026, 1, 1))  # noqa: DTZ001 - the naive value is the point


def test_canonical_json_accepts_aware_datetime_and_date() -> None:
    aware = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    assert json.loads(canonical_json(aware)) == {"$datetime": "2026-12-08T12:00:00+00:00"}
    assert json.loads(canonical_json(date(2026, 12, 8))) == {"$date": "2026-12-08"}


def test_canonical_json_sorts_sets() -> None:
    assert canonical_json({"x", "a", "b"}) == canonical_json(["a", "b", "x"])


def test_canonical_json_rejects_non_string_keys() -> None:
    with pytest.raises(CanonicalizationError, match="keys must be str"):
        canonical_json({1: "a"})


def test_canonical_json_rejects_unknown_objects() -> None:
    with pytest.raises(CanonicalizationError, match="cannot canonically serialise"):
        canonical_json(object())


def test_canonical_json_rejects_non_finite_decimal() -> None:
    with pytest.raises(CanonicalizationError, match="non-finite Decimal"):
        canonical_json(Decimal("NaN"))


def test_sha256_file_streams_and_matches_hashlib(tmp_path: Path) -> None:
    payload = bytes(range(256)) * 40
    target = tmp_path / "blob.bin"
    target.write_bytes(payload)
    digest = sha256_file(target, chunk_size=97)
    assert digest.sha256 == hashlib.sha256(payload).hexdigest()
    assert digest.size_bytes == len(payload)


def test_sha256_file_rejects_bad_chunk_size(tmp_path: Path) -> None:
    target = tmp_path / "blob.bin"
    target.write_bytes(b"x")
    with pytest.raises(CanonicalizationError):
        sha256_file(target, chunk_size=0)


def test_sha256_helpers() -> None:
    assert sha256_hex(b"abc") == hashlib.sha256(b"abc").hexdigest()
    assert sha256_text("مرحبا") == hashlib.sha256("مرحبا".encode()).hexdigest()


def test_stable_id_is_deterministic_and_order_independent() -> None:
    one = stable_id("value", {"a": 1, "b": [1, 2]})
    two = stable_id("value", {"b": [1, 2], "a": 1})
    three = stable_id("value", {"a": 1, "b": [1, 3]})
    assert one == two
    assert one != three
    assert one.startswith("value_")
    assert len(one) == len("value_") + 32


def test_stable_id_rejects_bad_kind() -> None:
    with pytest.raises(CanonicalizationError):
        stable_id("Value", {})


def test_is_sha256_hex() -> None:
    assert is_sha256_hex("a" * 64)
    assert not is_sha256_hex("A" * 64)
    assert not is_sha256_hex("a" * 63)
