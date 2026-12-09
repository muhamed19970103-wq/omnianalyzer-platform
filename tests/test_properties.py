"""Property-based tests for invariants that must hold for every input."""

from __future__ import annotations

import json
import math
from decimal import Decimal

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from omni.core.ids import canonical_json, sha256_hex, stable_id
from omni.provenance.models import Confidence, ConfidenceBasis

SETTINGS = settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)

scalars = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(10**12), max_value=10**12),
    st.text(max_size=40),
    st.decimals(allow_nan=False, allow_infinity=False, places=6),
)

documents = st.recursive(
    scalars,
    lambda children: st.one_of(
        st.lists(children, max_size=5),
        st.dictionaries(st.text(max_size=12), children, max_size=5),
    ),
    max_leaves=12,
)


@SETTINGS
@given(documents)
def test_canonical_json_round_trips(document: object) -> None:
    encoded = canonical_json(document)
    decoded = json.loads(encoded)
    assert canonical_json(decoded) == encoded


@SETTINGS
@given(st.dictionaries(st.text(max_size=10), scalars, max_size=6))
def test_canonical_json_ignores_key_insertion_order(payload: dict[str, object]) -> None:
    reversed_payload = dict(reversed(list(payload.items())))
    assert canonical_json(payload) == canonical_json(reversed_payload)


@SETTINGS
@given(documents)
def test_stable_id_is_deterministic(document: object) -> None:
    assert stable_id("value", document) == stable_id("value", document)


@SETTINGS
@given(documents, documents)
def test_stable_id_separates_different_payloads(left: object, right: object) -> None:
    if canonical_json(left) == canonical_json(right):
        return
    assert stable_id("value", left) != stable_id("value", right)


@SETTINGS
@given(st.decimals(allow_nan=False, allow_infinity=False, places=8))
def test_decimal_never_loses_precision(value: Decimal) -> None:
    encoded = json.loads(canonical_json({"amount": value}))
    assert Decimal(encoded["amount"]["$decimal"]) == value


@SETTINGS
@given(st.floats(allow_nan=True, allow_infinity=True, width=64))
def test_float_hex_round_trip(value: float) -> None:
    encoded = json.loads(canonical_json(value))["$float"]
    if encoded == "nan":
        assert math.isnan(value)
    elif encoded == "inf":
        assert value == float("inf")
    elif encoded == "-inf":
        assert value == float("-inf")
    else:
        assert float.fromhex(encoded) == value


@SETTINGS
@given(st.floats(min_value=0.0, max_value=1.0, allow_nan=False))
def test_confidence_threshold_is_monotonic(score: float) -> None:
    if score < 0.90:
        confidence = Confidence(
            score=score, basis=ConfidenceBasis.STATISTICAL, review_required=True
        )
        assert confidence.review_required is True
    else:
        confidence = Confidence(score=score, basis=ConfidenceBasis.STATISTICAL)
        assert confidence.review_required is False


@SETTINGS
@given(st.binary(max_size=64))
def test_sha256_is_stable_for_bytes(payload: bytes) -> None:
    assert sha256_hex(payload) == sha256_hex(bytes(payload))
