"""P21-31: precision/recall are reported separately for synthetic and real data.

Never merged. The report is a section per type, an unknown type is refused instead of
being folded into another section, and asking for a combined figure raises.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _metrics() -> Any:
    spec = importlib.util.spec_from_file_location("corpus_metrics", ROOT / "corpus" / "metrics.py")
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDS = [
    {"type": "synthetic", "split": "train", "tp": 8, "fp": 2, "fn": 0},
    {"type": "synthetic", "split": "test", "tp": 4, "fp": 1, "fn": 1},
    {"type": "real", "split": "train", "tp": 1, "fp": 3, "fn": 2},
]


def test_p21_31_report_is_split_by_type_never_merged() -> None:
    out = _metrics().report(RECORDS)
    assert set(out) == {"synthetic", "real"}
    assert out["synthetic"]["train"] == {"tp": 8, "fp": 2, "fn": 0, "precision": 0.8, "recall": 1.0}
    assert out["real"]["train"]["precision"] == 0.25
    # مفيش أي رقم مجمّع في أي مستوى
    assert "all" not in out
    assert "total" not in out
    assert "overall" not in out


def test_p21_31_merge_is_refused() -> None:
    with pytest.raises(ValueError, match="ممنوع"):
        _metrics().merged(RECORDS)


def test_p21_31_unknown_type_is_refused_not_folded() -> None:
    with pytest.raises(ValueError, match="مفيش قسم له"):
        _metrics().report([{"type": "mixed", "split": "train", "tp": 1, "fp": 0, "fn": 0}])


def test_p21_31_undefined_precision_is_none_not_zero() -> None:
    out = _metrics().precision_recall(tp=0, fp=0, fn=3)
    assert out["precision"] is None
    assert out["recall"] == 0.0
