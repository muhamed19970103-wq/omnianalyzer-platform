"""P21-31: matching precision/recall for synthetic and real data, never one number.

The extraction half of this item lives in ``tests/test_p21_31_precision_recall.py``
and measures fields on documents. This file measures the other half: whether two
sightings of the same business end up in one entity. The counts come from the real
adapters and the real engine, and they go through ``corpus/metrics.py``, which has no
function that produces a single figure across the two types.

The real section of the shipped report is empty, and an empty section is the honest
record: there is no anonymised real file in the tree, and a zero would be a claim that
the engine was measured on real paper and got everything wrong. The tests below keep
that section empty for the shipped corpus, and keep a real file out unless it carries
the policy ``corpus/README.md`` already states.
"""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus"
SHIPPED = CORPUS / "entity_matching" / "synthetic_labelled.json"


def _module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _matching() -> Any:
    return _module("corpus_entity_matching", CORPUS / "entity_matching.py")


def _shipped() -> dict[str, Any]:
    return json.loads(SHIPPED.read_text(encoding="utf-8"))


def _tiny_real() -> dict[str, Any]:
    """Two sightings of one business, written as a real file would have to arrive."""
    return {
        "name": "tiny_real",
        "type": "real",
        "split": "dev",
        "anonymised": True,
        "anonymisation": {"procedure": "docs/anonymization.md", "re_detect_findings": 0},
        "sightings": [
            {
                "record_id": "r1",
                "source": "excel",
                "fields": {"company": "شركة تجريبية", "tax_id": "999-999-999"},
            },
            {
                "record_id": "r2",
                "source": "database",
                "fields": {"company": "شركه تجريبيه", "tax_id": "999999999"},
            },
        ],
        "labels": {"r1": "x", "r2": "x"},
    }


class TestTheShippedCorpus:
    """What the repository can honestly report today."""

    def test_the_synthetic_corpus_is_scored_and_the_real_section_is_empty(self) -> None:
        """Synthetic numbers exist; real has no file, so it has no numbers."""
        report = _matching().report({"synthetic_labelled.json": _shipped()})
        assert set(report) == {"synthetic", "real"}
        assert report["real"] == {}
        scored = report["synthetic"]["dev"]
        assert scored["tp"] == 9
        assert scored["fp"] == 0
        assert scored["fn"] == 0
        assert scored["precision"] == 1.0
        assert scored["recall"] == 1.0

    def test_a_business_that_differs_only_in_its_tax_number_stays_two(self) -> None:
        """The invariant is part of the measurement: same name, other tax, no merge."""
        scored = _matching().score(_shipped(), "synthetic_labelled.json")
        assert scored["fp"] == 0
        assert scored["conflict_precision"] == 1.0


class TestTheRealSectionIsNotFilledByAccident:
    """A real file is measured only under the policy the corpus already states."""

    def test_a_real_file_without_anonymisation_is_refused(self) -> None:
        """No declared anonymisation, no real measurement."""
        document = _tiny_real()
        del document["anonymised"]
        with pytest.raises(ValueError, match="إخفاء هوية"):
            _matching().score(document, "real.json")

    def test_a_real_file_whose_recheck_found_something_is_refused(self) -> None:
        """``re_detect_findings`` has to be zero, not "small"."""
        document = _tiny_real()
        document["anonymisation"] = {"procedure": "docs/anonymization.md", "re_detect_findings": 2}
        with pytest.raises(ValueError, match="صفر"):
            _matching().score(document, "real.json")

    def test_a_real_file_that_passes_the_policy_gets_its_own_section(self) -> None:
        """A conforming real file is reported under ``real``, never mixed in."""
        report = _matching().report(
            {"synthetic_labelled.json": _shipped(), "real.json": _tiny_real()}
        )
        assert report["real"]["dev"]["tp"] == 1
        assert report["synthetic"]["dev"]["tp"] == 9

    def test_no_single_number_across_the_two_types(self) -> None:
        """The ban is code, not a convention someone remembers."""
        metrics = _module("corpus_metrics", CORPUS / "metrics.py")
        with pytest.raises(ValueError, match="ممنوع"):
            metrics.merged([])


class TestALabelledFileThatCannotBeScored:
    """A file that cannot be scored is refused, not scored approximately."""

    def test_an_unknown_type_is_refused(self) -> None:
        """A third type has no section, and must not borrow one."""
        document = _shipped()
        document["type"] = "generated"
        with pytest.raises(ValueError, match="النوع"):
            _matching().score(document, "x.json")

    def test_an_unknown_split_is_refused(self) -> None:
        """The split comes from the manifest rule, not from the caller's mood."""
        document = _shipped()
        document["split"] = "holdout"
        with pytest.raises(ValueError, match="التقسيم"):
            _matching().score(document, "x.json")

    def test_a_sighting_without_a_label_is_refused(self) -> None:
        """An unlabelled sighting is an unknown answer, not a negative one."""
        document = copy.deepcopy(_shipped())
        del document["labels"]["e1-pdf"]
        with pytest.raises(ValueError, match="من غير علامة"):
            _matching().score(document, "x.json")

    def test_a_label_for_a_sighting_that_is_not_there_is_refused(self) -> None:
        """A label with no sighting would quietly shrink the corpus."""
        document = copy.deepcopy(_shipped())
        document["labels"]["e9-ghost"] = "e9"
        with pytest.raises(ValueError, match="مش موجودة"):
            _matching().score(document, "x.json")
