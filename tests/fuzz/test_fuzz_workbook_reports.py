"""P15-15: the safety reports the import screen runs before anything is loaded.

Every workbook that enters a project is scanned first: hidden sheets, hidden rows
and columns, defined names, external links, formula cells, macro payloads. Those
reports decide what the user is told and what is refused, and they parse the
container's XML parts themselves, which makes them the second place, after the
readers, where a hostile file can turn into a bare exception.

The contract is the same one the readers owe: a value, or ``OmniError``. Five of
these functions read a part with ``defusedxml`` and only catch ``ParseError``, so
an XML entity bomb escapes as ``EntitiesForbidden`` (DF-05). The exact
function/seed/case combinations that do it today are listed in ``DEFECTS`` and
marked ``xfail(strict=True)``: a fix turns them green, and the strict marker then
forces the list to be trimmed instead of left behind.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.fuzz import hostile

from omni.core.exceptions import OmniError
from omni.ingest import reports

FUNCTIONS: tuple[str, ...] = (
    "sheet_visibility",
    "hidden_sheets",
    "hidden_rows_and_columns",
    "defined_names",
    "external_links",
    "macro_report",
    "formula_cells",
)

#: (label, the seed in ``tests/fuzz/hostile.py``, the suffix written on disk).
#: ``hostile.SEEDS`` has no ``xlsm`` seed: an ``.xlsm`` is the same container as an
#: ``.xlsx`` with a different content type on the workbook part and a macro part
#: beside it, and the reports under test parse those parts themselves, so the xlsx
#: seed supplies the xlsm cases. The label stays ``xlsm`` because that is the
#: suffix the function is handed and the name ``DEFECTS`` is keyed by.
SEEDS: tuple[tuple[str, str, str], ...] = (
    ("xlsx", "xlsx", ".xlsx"),
    ("xlsm", "xlsx", ".xlsm"),
    ("ods", "ods", ".ods"),
)

#: The five functions that parse a part with defusedxml.
PART_PARSERS = frozenset(
    {
        "sheet_visibility",
        "hidden_sheets",
        "hidden_rows_and_columns",
        "defined_names",
        "formula_cells",
    }
)

#: DF-05, measured: the xlsx and xlsm parts that carry the bomb are
#: ``xl/workbook.xml`` and the sheet XML, so all five parsers escape; an ODS keeps
#: its content in ``content.xml``, which only ``sheet_visibility`` reads.
DEFECTS: frozenset[tuple[str, str, str]] = frozenset(
    {
        *(
            (name, seed, case)
            for name in PART_PARSERS
            for seed in ("xlsx", "xlsm")
            for case in ("entity_bomb_part", "external_entity_part")
        ),
        *(
            ("sheet_visibility", "ods", case)
            for case in ("entity_bomb_part", "external_entity_part")
        ),
    }
)


def _params() -> list[pytest.ParameterSet]:
    params: list[pytest.ParameterSet] = []
    for name in FUNCTIONS:
        for label, seed, suffix in SEEDS:
            for case, payload in hostile.cases(seed, "zip"):
                marks = (
                    (
                        pytest.mark.xfail(
                            strict=True,
                            reason="DF-05 open: defusedxml's refusal is not caught",
                        ),
                    )
                    if (name, label, case) in DEFECTS
                    else ()
                )
                params.append(
                    pytest.param(
                        name,
                        case,
                        suffix,
                        payload,
                        id=f"{name}:{label}:{case}",
                        marks=marks,
                    )
                )
    return params


@pytest.mark.parametrize(("function", "case", "suffix", "payload"), _params())
def test_a_workbook_report_answers_or_refuses_with_a_code(
    tmp_path: Path, function: str, case: str, suffix: str, payload: bytes
) -> None:
    """A hostile part is reported or refused with a code, never a traceback."""
    path = tmp_path / f"{case}{suffix}"
    path.write_bytes(payload)
    code: str | None = None
    try:
        report = getattr(reports, function)(path)
    except OmniError as refusal:
        code = refusal.code
    else:
        assert report is not None
    if code is not None:
        assert code.startswith("OMNI-")
