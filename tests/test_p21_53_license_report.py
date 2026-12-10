"""P21-53: the license report covers every component the addendum names, with a source.

The addendum asks for a license report for every component (PySide6 and its
linking terms, Tesseract/PaddleOCR and models, Datashader, fonts) in docs/sources/.
The report is generated; the components the build environment cannot verify are
recorded with the official source their license was read from.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs" / "sources" / "licenses.md"
GENERATOR = ROOT / "docs" / "sources" / "gen_licenses.py"

COMPONENTS = ("PySide6", "Tesseract", "PaddleOCR", "PaddlePaddle", "Datashader", "الخطوط")


def _generator():
    spec = importlib.util.spec_from_file_location("gen_licenses", GENERATOR)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_p21_53_report_names_every_component_with_a_source() -> None:
    text = REPORT.read_text(encoding="utf-8")
    for component in COMPONENTS:
        assert component in text, component
    for name, licence, source, _why, _how in _generator().UNCHECKED:
        assert licence.strip(), name
        assert "http" in source or "docs/sources/" in source, name


def test_p21_53_unverified_section_matches_the_generator() -> None:
    text = REPORT.read_text(encoding="utf-8")
    for name, licence, source, _why, _how in _generator().UNCHECKED:
        assert f"| {name} | {licence} | {source} |" in text, name


def test_p21_53_generator_refuses_to_write_an_empty_report(monkeypatch) -> None:
    """An empty environment must not silently erase the 98-row table."""
    module = _generator()
    monkeypatch.setattr(module, "rows", lambda: [])
    try:
        module.main()
    except SystemExit as exc:
        assert "لا حزم مقروءة" in str(exc)
    else:  # pragma: no cover - the guard is the point of the test
        raise AssertionError("main() كتب تقريرًا فارغًا بدل ما يرفض")
