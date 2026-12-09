"""Files a user could hand us by accident, or an attacker on purpose.

Two sources of input:

* ``NAMED`` - hand-written cases, one per failure mode we have actually seen or
  can name (empty file, NUL byte, ragged row, unclosed quote, wrong encoding,
  thousands of columns, and so on).
* ``mutations(seed, count)`` - a deterministic stream built by breaking a valid
  CSV: truncating it, flipping bytes, swapping the delimiter, duplicating lines.
  Same seed, same cases, on every machine, so a CI failure is reproducible.

Nothing here asserts what the parser should *accept*; that is the parser's job.
What it asserts is that a refusal is a typed ``OmniError`` and not a crash.
"""

from __future__ import annotations

import random
from collections.abc import Iterator

VALID_CSV = "الاسم,الكمية,السعر\nصنف أ,10,25.5\nصنف ب,3,7\nصنف ج,120,0.75\n"

NAMED: dict[str, bytes] = {
    "empty_file": b"",
    "blank_lines_only": b"\n\n\n",
    "nul_byte": b"a,b\n1,\x00\n",
    "ragged_rows": b"a,b\n1,2,3,4\n5\n",
    "huge_field": b"a\n" + b"x" * 200_000 + b"\n",
    "bad_utf8": b"a,b\n\xff\xfe,1\n",
    "header_only": b"a,b,c\n",
    "unclosed_quote": b'a,b\n"unclosed,1\n',
    "all_byte_values": bytes(range(256)),
    "many_columns": (
        ",".join(f"c{i}" for i in range(2_000)) + "\n" + ",".join("1" for _ in range(2_000)) + "\n"
    ).encode(),
    "deep_quotes": b"a\n" + b'"' * 5_000 + b"\n",
    "bom_only": b"\xef\xbb\xbf",
    "crlf_mixed": b"a,b\r\n1,2\n3,4\r\n",
    "duplicate_headers": b"a,a,a\n1,2,3\n",
    "control_chars": b"a,b\n\x01\x02,\x07\n",
    "semicolon_instead": b"a;b;c\n1;2;3\n",
    "tab_instead": b"a\tb\n1\t2\n",
    "one_giant_line": b"x" * 500_000,
    "numeric_headers": b"1,2,3\n4,5,6\n",
    "nested_quotes": b'a,b\n"""x""","y"\n',
}

_MUTATORS = (
    "truncate",
    "flip_byte",
    "insert_nul",
    "duplicate_line",
    "swap_delimiter",
    "latin1",
    "drop_newlines",
    "repeat_quote",
)


def mutations(seed: int = 20251209, count: int = 200) -> Iterator[tuple[str, bytes]]:
    """Yield ``(name, payload)`` pairs built by breaking ``VALID_CSV``."""
    # Determinism is the point here, not unpredictability: the same seed must
    # produce the same cases on every machine so a CI failure can be replayed.
    rng = random.Random(seed)  # noqa: S311
    source = VALID_CSV.encode("utf-8")
    for index in range(count):
        kind = _MUTATORS[index % len(_MUTATORS)]
        data = bytearray(source)
        if kind == "truncate":
            del data[rng.randrange(1, len(data)) :]
        elif kind == "flip_byte":
            data[rng.randrange(len(data))] = rng.randrange(256)
        elif kind == "insert_nul":
            data.insert(rng.randrange(len(data)), 0)
        elif kind == "duplicate_line":
            lines = bytes(data).split(b"\n")
            data = bytearray(b"\n".join(lines + lines[-2:-1]))
        elif kind == "swap_delimiter":
            data = bytearray(bytes(data).replace(b",", b";", 1))
        elif kind == "latin1":
            data = bytearray(VALID_CSV.encode("latin-1", errors="replace"))
            data.extend(b"\xff\xfe")
        elif kind == "drop_newlines":
            data = bytearray(bytes(data).replace(b"\n", b""))
        else:
            data.insert(rng.randrange(len(data)), ord('"'))
        yield f"mutant_{index:03d}_{kind}", bytes(data)
