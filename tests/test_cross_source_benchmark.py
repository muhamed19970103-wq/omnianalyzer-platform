"""Pinned numbers for the labelled corpus in ``omni.analysis.cross_source.benchmark``.

The corpus is generated, so these are regression pins and not claims about real
data. They say three things: the engine still merges what the corpus says is one
entity, it still merges nothing the corpus says is two, and the pairs it cannot
settle still reach a person.
"""

from __future__ import annotations

from omni.analysis.cross_source.benchmark import run

_ENTITIES = 40


def test_corpus_merges_nothing_it_should_not() -> None:
    report = run(_ENTITIES)
    assert report.false_merges == 0
    assert report.precision == 1.0
    assert report.merged == report.merged_correct
    assert report.merged > 0


def test_corpus_recall_holds() -> None:
    report = run(_ENTITIES)
    assert report.true_pairs > 0
    assert report.recall >= 0.90
    assert report.surfaced_recall >= 0.95
    assert report.surfaced >= report.merged


def test_corpus_exercises_the_namesake_conflict() -> None:
    report = run(_ENTITIES)
    assert report.conflicts > 0
    assert report.conflict_precision == 1.0
    assert report.conflicts == report.conflicts_correct


def test_blocking_compares_far_fewer_pairs_than_exist() -> None:
    report = run(_ENTITIES)
    possible = report.records * (report.records - 1) // 2
    assert report.compared_pairs < possible // 3
