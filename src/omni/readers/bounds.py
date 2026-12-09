"""What a container member is allowed to expand to before it is read.

A zip records, for every member, how many bytes it will take once expanded, and
that number is the difference between a reader that refuses a bomb and a reader
that allocates it. Measured here before this module existed: a 120 KB Word file
whose main part inflates to 40 MB peaked at 697 MB of memory, and a 56 KB mail
carrying a 40 MB member peaked at 486 MB. Both are refused now before a byte of
the member is decompressed.

Two ceilings, because one is not enough:

* an absolute one, for a part simply too large to be a document;
* a ratio one, for a part that is tiny on disk and enormous when expanded, which
  is the shape a bomb takes and which an honest large document never has.
"""

from __future__ import annotations

import zipfile
from typing import Final

#: The most one member of a document container may expand to.
MAX_EXPANDED_BYTES: Final[int] = 128 * 1024 * 1024

#: How many times larger than its stored size a member may become. Document XML
#: compresses around ten times; a bomb of repeated text reaches hundreds.
MAX_EXPANSION_RATIO: Final[int] = 100

#: Below this size the ratio is not a signal: small parts compress wildly and
#: cost nothing to hold.
RATIO_FLOOR_BYTES: Final[int] = 8 * 1024 * 1024


def expansion_problem(info: zipfile.ZipInfo) -> str | None:
    """Say why a member must not be read, or ``None`` when it may be."""
    expanded = int(info.file_size)
    if expanded <= RATIO_FLOOR_BYTES:
        return None
    if expanded > MAX_EXPANDED_BYTES:
        return (
            f"a part expands to {expanded} bytes, past the {MAX_EXPANDED_BYTES} "
            "this reader accepts for one part"
        )
    stored = max(int(info.compress_size), 1)
    ratio = expanded // stored
    if ratio > MAX_EXPANSION_RATIO:
        return (
            f"a part is {stored} bytes on disk and {expanded} bytes expanded, "
            f"a ratio of {ratio} past the {MAX_EXPANSION_RATIO} this reader accepts"
        )
    return None
