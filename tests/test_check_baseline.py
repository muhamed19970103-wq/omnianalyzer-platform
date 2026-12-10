"""Baseline checks distinguish missing evidence from a passing run."""

from pathlib import Path
from runpy import run_path

CHECKER = run_path(str(Path(__file__).resolve().parents[1] / "scripts/check_baseline.py"))


def test_a_new_test_does_not_replace_a_missing_test() -> None:
    assert CHECKER["test_errors"]({"old": "PASSED"}, {"new": "PASSED"}) == ["Missing test: old"]


def test_a_passing_test_may_not_become_a_skip() -> None:
    assert CHECKER["test_errors"]({"test": "PASSED"}, {"test": "SKIPPED"})
    assert not CHECKER["test_errors"]({"test": "XFAIL"}, {"test": "PASSED"})


def test_only_the_file_part_of_a_node_is_normalized() -> None:
    assert CHECKER["nodes"](r"tests\test_one.py::test_value[a\b] PASSED [ 10%]") == {
        r"tests/test_one.py::test_value[a\b]": "PASSED"
    }


def test_benchmarks_need_comparable_evidence() -> None:
    gate = {"machine_id": "ref", "data_id": "10M", "metric": "seconds", "maximum": 3}
    assert CHECKER["benchmark_errors"]([gate], {})
    result = {"machine_id": "ref", "data_id": "10M", "metrics": {"seconds": 4}}
    assert CHECKER["benchmark_errors"]([gate], result)
    result["metrics"]["seconds"] = 2
    assert not CHECKER["benchmark_errors"]([gate], result)
