r"""المسار جوه التقرير بيتكتب بـ`/` على كل منصة.

التقرير الذهبي فشل على ويندوز بـ:
`'href': 'docs\\sources\\nist-sp811-2008.pdf#page=62'` مقابل
`'href': 'docs/sources/nist-sp811-2008.pdf#page=62'`. السبب `str(Path)` بيرجّع
`\\` على ويندوز. المسار في تقرير مرجع بيتقرا ويُقارن، مش اسم ملف للشل، فشكله
لازم يبقى واحد. الاختبارات دي بتدخل مسار ويندوز على لينكس وبتطلب نفس الشكل.
"""

from __future__ import annotations

import json
from pathlib import PureWindowsPath

from omni.reporting.provenance import ProvenanceRef, posix_path

WINDOWS = PureWindowsPath("docs\\sources\\nist-sp811-2008.pdf")


def _ref() -> ProvenanceRef:
    return ProvenanceRef(
        source_id="nist-sp811",
        path=str(WINDOWS),
        sha256="0" * 64,
        page=62,
        quote="gallon (US liquid)",
    )


def test_a_windows_path_becomes_forward_slashes() -> None:
    """`PureWindowsPath` بيتحوّل لشكل واحد، على أي منصة."""
    assert posix_path(WINDOWS) == "docs/sources/nist-sp811-2008.pdf"
    assert posix_path("docs/sources/a.pdf") == "docs/sources/a.pdf"


def test_the_reference_stores_and_links_the_same_form() -> None:
    r"""المرجع المخزّن والرابط بنفس الشكل، ومفيش `\` في أي منهما."""
    ref = _ref()
    assert ref.path == "docs/sources/nist-sp811-2008.pdf"
    assert ref.href() == "docs/sources/nist-sp811-2008.pdf#page=62"
    assert "\\" not in ref.path
    assert "\\" not in ref.href()


def test_the_serialised_reference_has_no_backslash() -> None:
    r"""الـJSON اللي بيتكتب في التقرير نضيف من الـ`\`."""
    payload = json.dumps(_ref().to_dict(), ensure_ascii=False)
    assert "docs/sources/nist-sp811-2008.pdf" in payload
    assert "\\\\" not in payload
