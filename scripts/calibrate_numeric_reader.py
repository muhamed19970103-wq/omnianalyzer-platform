"""Calibrate the digit model, so a stated 0.85 means 0.85.

The reader's probabilities were over-confident in the middle of the range and
under-confident at the top, which is what made a confident bar eat the recall.
Temperature scaling fixes that with one number and no new data: divide the
logits by T before the softmax. T is fitted on real glyphs labelled by their
page's own text layer, and scored leave one document out - a temperature fitted
on three documents, measured on the fourth.

    python scripts/calibrate_numeric_reader.py           # fit and write T
    python scripts/calibrate_numeric_reader.py --score   # report only
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import train_numeric_reader as trainer  # noqa: E402

GRID = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.4, 1.6, 1.8, 2.0, 2.5, 3.0)
BINS = (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 1.0)


def probabilities(logits: np.ndarray, temperature: float) -> np.ndarray:
    scaled = logits / max(temperature, 1e-6)
    scaled = scaled - scaled.max(axis=1, keepdims=True)
    values = np.exp(scaled)
    return values / values.sum(axis=1, keepdims=True)


def logits_of(x: np.ndarray, model: dict) -> np.ndarray:
    return x @ model["weights"] + model["bias"]


def negative_log_likelihood(probs: np.ndarray, truth: np.ndarray) -> float:
    picked = probs[np.arange(len(truth)), truth]
    return float(-np.log(np.clip(picked, 1e-9, 1.0)).mean())


def expected_calibration_error(probs: np.ndarray, truth: np.ndarray) -> float:
    confidence = probs.max(axis=1)
    guess = probs.argmax(axis=1)
    correct = (guess == truth).astype(float)
    total = 0.0
    for low, high in itertools.pairwise(BINS):
        mask = (confidence >= low) & (confidence < high if high < 1.0 else confidence <= high)
        if not mask.any():
            continue
        total += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(total)


def glyph_set(document: Path, model: dict, classes: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Real digit glyphs from one document, as logits and class indices."""
    vectors, labels = trainer.harvest(document)
    rows, wanted = [], []
    for vector, label in zip(vectors, labels, strict=False):
        if label not in classes:
            continue
        rows.append(vector)
        wanted.append(classes.index(label))
    return logits_of(np.stack(rows), model), np.array(wanted)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--score", action="store_true", help="report only; write nothing")
    arguments = parser.parse_args()

    payload = json.loads((ROOT / "src/omni/extract/digit-model.json").read_text(encoding="utf-8"))
    model = {
        "weights": np.asarray(payload["weights"], dtype=np.float64),
        "bias": np.asarray(payload["bias"], dtype=np.float64),
    }
    classes = payload["classes"]
    documents = [
        trainer.SOURCES / name for name in trainer.DOCUMENTS if (trainer.SOURCES / name).exists()
    ]
    sets = {path.name: glyph_set(path, model, classes) for path in documents}

    print(f"{'document':44s} {'n':>5} {'T':>5} {'ECE before':>11} {'ECE after':>10}")
    fitted = []
    for held_out, (logits, truth) in sets.items():
        rest_logits = np.vstack([value[0] for name, value in sets.items() if name != held_out])
        rest_truth = np.concatenate([value[1] for name, value in sets.items() if name != held_out])
        scores = {
            temperature: negative_log_likelihood(
                probabilities(rest_logits, temperature), rest_truth
            )
            for temperature in GRID
        }
        best = min(scores, key=scores.get)
        fitted.append(best)
        before = expected_calibration_error(probabilities(logits, 1.0), truth)
        after = expected_calibration_error(probabilities(logits, best), truth)
        print(f"{held_out:44s} {len(truth):5d} {best:5.2f} {before:11.3f} {after:10.3f}")

    all_logits = np.vstack([value[0] for value in sets.values()])
    all_truth = np.concatenate([value[1] for value in sets.values()])
    shipped = min(
        GRID,
        key=lambda temperature: negative_log_likelihood(
            probabilities(all_logits, temperature), all_truth
        ),
    )
    print(f"leave-one-document-out temperatures {fitted}; fitted on every document {shipped}")
    for temperature in (1.0, shipped):
        probs = probabilities(all_logits, temperature)
        confidence = probs.max(axis=1)
        correct = (probs.argmax(axis=1) == all_truth).astype(float)
        for bar in (0.90, 0.95):
            kept = confidence >= bar
            if kept.any():
                print(
                    f"  T={temperature:.2f} bar={bar:.2f}: keeps {kept.mean():.0%} of glyphs"
                    f" at {correct[kept].mean():.3f} precision"
                )

    if arguments.score:
        return
    payload["temperature"] = shipped
    payload["calibration"] = {
        "leave_one_document_out": fitted,
        "glyphs": len(all_truth),
    }
    (ROOT / "src/omni/extract/digit-model.json").write_text(json.dumps(payload), encoding="utf-8")
    print(f"wrote temperature {shipped} into digit-model.json")


if __name__ == "__main__":
    main()
