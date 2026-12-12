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


def test_the_baseline_names_the_run_that_measured_it() -> None:
    """البيزلاين بيسمّي الرن اللي قاس، والرأس، والرن اللي القائمة اتقرت منه."""
    base = {
        "source_commit": "c6620d3",
        "head_commit": "5f3e06f",
        "nodes_from_run": "https://example.invalid/runs/1",
        "head_run": "https://example.invalid/runs/2",
    }
    assert CHECKER["provenance_errors"](base) == []


def test_a_baseline_without_its_head_run_is_refused() -> None:
    """رقم معلّق في الهوا مرفوض: كل حقل لازم يكون موجود."""
    base = {
        "source_commit": "c6620d3",
        "head_commit": "5f3e06f",
        "nodes_from_run": "https://example.invalid/runs/1",
        "head_run": "",
    }
    assert CHECKER["provenance_errors"](base) == ["BASELINE.json carries no head_run"]


def test_a_head_commit_that_is_not_in_the_tree_is_refused() -> None:
    """كوميت مش موجود في الريبو (ولا في طريق الـHEAD) بيتقال بالاسم."""
    base = {
        "source_commit": "c6620d3",
        "head_commit": "0000000",
        "nodes_from_run": "https://example.invalid/runs/1",
        "head_run": "https://example.invalid/runs/2",
    }
    errors = CHECKER["provenance_errors"](base)
    assert any("0000000" in line for line in errors), errors


def test_a_shallow_clone_does_not_fail_the_provenance_check() -> None:
    """CI بيجيب كوميت واحد بس: «مش موجود في الكلون» مش «رقم وهمي».

    قبل الإصلاح ده، جوب UI على 3193af4 وقع بتلات سطور
    «BASELINE.json ... is not a commit in this repository» لأن الـcheckout عمقه ١.
    """
    base = {
        "source_commit": "c6620d3",
        "head_commit": "5f3e06f",
        "nodes_from_run": "https://example.invalid/runs/1",
        "head_run": "https://example.invalid/runs/2",
    }
    assert CHECKER["provenance_errors"](base, shallow=True) == []
