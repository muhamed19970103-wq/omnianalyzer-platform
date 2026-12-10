"""Hostile input into the cross-source parsers: a refusal, never a crash.

The parsers here read a cell, a row or a page of text that came from somebody
else's file. A crash on that input is not a bad value, it is a program that
stopped: an operator loses the run, and nothing tells them which cell broke it.
So every case below asserts one of exactly two outcomes - a record, or an
:class:`OmniValueError` that names the problem - and nothing else.

Deterministic on purpose: the corpus comes from ``random.Random(seed)`` and a
fixed list of degenerate inputs, so a failure reproduces from the test name.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterator
from decimal import Decimal

import pytest

from omni.analysis.cross_source import (
    address_tokens,
    from_mapping,
    from_pdf_text,
    identifier_key,
    name_key,
    parse_amount,
    phone_key,
    token_set_score,
)
from omni.analysis.cross_source.keys import address_score, email_key, sequence_score
from omni.analysis.cross_source.records import SourceKind, SourceStamp
from omni.core.exceptions import OmniValueError

#: One call may not take longer than this. A parser that hangs is worse than one
#: that refuses, because the operator has no error to read and no row to fix.
SLOW_CALL_MS = 250.0

STAMP = SourceStamp(kind=SourceKind.EXCEL, uri="fuzz.xlsx", location="s!row 1")

_ALPHABET = (
    "0123456789٠١٢٣٤٥٦٧٨٩.,-+()[] "
    "\u00a0\u200e\u200f\u200b\u061c"
    "ج.م جنيه EGP USD ريال %٪ abcABC_/\\"
    "\x00\x07\t\n\r\u2028"
)


def _random_texts(seed: int, count: int) -> list[str]:
    generator = random.Random(seed)  # noqa: S311 - a fixed seed is the point
    return [
        "".join(generator.choice(_ALPHABET) for _ in range(generator.randint(0, 40)))
        for _ in range(count)
    ]


DEGENERATE_TEXTS = [
    "",
    " ",
    "\u200f\u200e" * 500,
    "9" * 100_000,
    "1,2,3,4,5" * 1000,
    "(" * 500 + ")" * 500,
    "-" * 1001,
    "1e999999",
    "NaN",
    "Infinity",
    "\x00" * 100,
    "١٬٢٣٤٫٥٦",
    "((12.50))",
    "１２３４",
    "٪٥٠",
]


def _check(name: str, call: Callable[[], object]) -> str:
    """Run one case and return the outcome class; raise on anything but a refusal."""
    started = time.perf_counter()
    refusal: tuple[str, str] | None = None
    try:
        call()
    except OmniValueError as error:
        refusal = (error.code, str(error))
    elapsed = (time.perf_counter() - started) * 1000
    assert elapsed < SLOW_CALL_MS, (
        f"{name}: took {elapsed:.0f} ms, over the {SLOW_CALL_MS} ms limit"
    )
    if refusal is None:
        return "value"
    code, message = refusal
    assert code, f"{name}: refused without a code"
    assert message.strip(), f"{name}: refused without a message"
    return "refused"


def test_parse_amount_survives_random_and_degenerate_text() -> None:
    outcomes = {"value": 0, "refused": 0}
    for index, text in enumerate(_random_texts(11, 400) + DEGENERATE_TEXTS):
        outcome = _check(f"parse_amount[{index}]", lambda text=text: parse_amount(text))
        outcomes[outcome] += 1
    assert outcomes["value"] > 0, "every random case refused, so the fuzz proved nothing"
    assert outcomes["refused"] > 0


def test_parse_amount_refuses_a_value_that_is_not_text() -> None:
    for value in (None, 12, 1.5, b"12", Decimal("1.5"), ["12"], {"a": 1}):
        _check(f"parse_amount({value!r})", lambda value=value: parse_amount(value))


def test_parse_amount_refuses_an_unknown_grouping_policy() -> None:
    with pytest.raises(OmniValueError):
        parse_amount("1,234.50", grouping="guess")


def test_from_mapping_survives_hostile_rows() -> None:
    generator = random.Random(23)  # noqa: S311 - reproducible corpus
    values: list[object] = [
        None,
        True,
        False,
        0,
        -1,
        1.5,
        float("nan"),
        float("inf"),
        Decimal("12.345"),
        "",
        "   ",
        "\x00",
        "٩٩٩",
        "1,234.50",
        "not a number",
        "x" * 50_000,
        {"nested": "dict"},
        ["list", "of", "values"],
        (1, 2),
        b"bytes",
        object(),
    ]
    columns = [
        "اسم الشركة",
        "الرقم الضريبي",
        "company",
        "tax_id",
        "amount",
        "",
        "\x00",
        "x" * 1000,
        "الاسم",
    ]
    for index in range(150):
        row = {
            generator.choice(columns): generator.choice(values)
            for _ in range(generator.randint(0, 5))
        }
        _check(f"from_mapping[{index}]", lambda row=row: from_mapping(row, source=STAMP))


def test_from_mapping_survives_a_hostile_field_map() -> None:
    row = {"اسم الشركة": "شركة النور", "الرقم الضريبي": "123-456-789"}
    maps = [
        {"name": "اسم الشركة"},
        {"name": ""},
        {"": "اسم الشركة"},
        {"name": "العمود الغلط"},
        {"name": "اسم الشركة", "tax_id": "اسم الشركة"},
        {"name": None},
        {None: "اسم الشركة"},
    ]
    for index, field_map in enumerate(maps):
        _check(
            f"from_mapping(field_map={index})",
            lambda field_map=field_map: from_mapping(row, source=STAMP, field_map=field_map),
        )


def test_from_pdf_text_survives_hostile_pages() -> None:
    texts = [
        "",
        "\n\n\n",
        ":" * 1000,
        "اسم الشركة:" * 2000,
        "=" * 5000,
        "\x00\x01\x02",
        "اسم الشركة\r\nالرقم الضريبي\r\n123",
        " ".join(["اسم الشركة"] * 5000),
        "x" * 200_000,
        "\n".join(f"label {index}: value {index}" for index in range(2000)),
    ]
    for index, text in enumerate(texts + _random_texts(31, 100)):
        _check(f"from_pdf_text[{index}]", lambda text=text: from_pdf_text(text, uri="f.pdf"))


def test_the_key_builders_survive_hostile_strings() -> None:
    cases = _random_texts(41, 200) + DEGENERATE_TEXTS + ["\ud800", "a\ud800b", "\u0301" * 50]
    for index, text in enumerate(cases):
        _check(f"name_key[{index}]", lambda text=text: name_key(text))
        _check(f"address_tokens[{index}]", lambda text=text: address_tokens(text))
        _check(f"phone_key[{index}]", lambda text=text: phone_key(text))
        _check(f"email_key[{index}]", lambda text=text: email_key(text))
        _check(
            f"identifier_key[{index}]",
            lambda text=text: identifier_key("tax_id", text),
        )
        _check(f"token_set_score[{index}]", lambda text=text: token_set_score(text, "شركة النور"))
        _check(f"address_score[{index}]", lambda text=text: address_score(text, text))
        _check(f"sequence_score[{index}]", lambda text=text: sequence_score(text, text))


def test_damaged_encoding_reaches_the_parsers_as_text_and_not_as_a_crash() -> None:
    arabic = "شركة النور للتجارة ١٢٣٤٫٥٦ ج.م"
    damaged = [
        arabic.encode("utf-8").decode("cp1252", errors="replace"),
        arabic.encode("utf-8").decode("latin-1", errors="replace"),
        arabic.encode("utf-16").decode("utf-8", errors="replace"),
        "".join(chr(0xDC80 + index % 32) for index in range(200)),
    ]
    for index, text in enumerate(damaged):
        _check(f"parse_amount(damaged[{index}])", lambda text=text: parse_amount(text))
        _check(
            f"from_pdf_text(damaged[{index}])",
            lambda text=text: from_pdf_text(text, uri="damaged.pdf"),
        )
        _check(
            f"from_mapping(damaged[{index}])",
            lambda text=text: from_mapping({"اسم الشركة": text}, source=STAMP),
        )


def test_an_empty_row_comes_back_with_a_report_that_says_it_is_incomplete() -> None:
    """An empty row is not refused, but it must never look like a filled record."""
    record, report = from_mapping({}, source=STAMP)
    assert report.complete is False
    assert report.fields_read == 0
    assert "name" in report.to_dict()["missing"]
    assert record.display


def test_a_long_repeated_label_line_is_split_in_bounded_time() -> None:
    """Five thousand words on one line used to rebuild the line per word: quadratic."""
    text = " ".join(["اسم الشركة"] * 5000)
    started = time.perf_counter()
    from_pdf_text(text, uri="long.pdf")
    elapsed = (time.perf_counter() - started) * 1000
    assert elapsed < SLOW_CALL_MS, f"one long line took {elapsed:.0f} ms"


def test_a_damaged_hundred_thousand_character_name_is_scored_in_bounded_time() -> None:
    """The character score is quadratic in length, so a damaged line must not reach it whole."""
    damaged = "x" * 100_000
    started = time.perf_counter()
    score = sequence_score(damaged, damaged)
    elapsed = (time.perf_counter() - started) * 1000
    assert 0.0 <= score <= 1.0
    assert elapsed < SLOW_CALL_MS, f"one long name took {elapsed:.0f} ms"


def test_every_case_in_this_file_is_bounded_and_counted() -> None:
    """The corpus is large enough to mean something and small enough to run fast."""
    corpus: Iterator[str] = iter(_random_texts(97, 300))
    started = time.perf_counter()
    count = 0
    for text in corpus:
        _check(f"parse_amount(bulk[{count}])", lambda text=text: parse_amount(text))
        count += 1
    elapsed = time.perf_counter() - started
    assert count == 300
    assert elapsed < 5.0, f"300 cases took {elapsed:.2f} s"
