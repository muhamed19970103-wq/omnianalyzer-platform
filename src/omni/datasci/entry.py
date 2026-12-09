"""datasci's entry point: every capability the package offers, named in one place.

The package is a leaf: nothing in ``omni.datasci`` imports a screen, a
controller or another package's engine. A caller that wants one of its checks
imports this module, reads :func:`capabilities`, and calls the entry it names,
so the package is reached through one door instead of five module paths.

Two functions are the whole contract:

``capabilities()``
    the capabilities as data: name, summary, the module that owns it and the
    callable itself.
``register(registry=None)``
    the execution table: ``name -> callable``. With no argument it returns a
    fresh table; with a mapping it fills that mapping and returns the same
    entries, so a host that keeps its own registry passes it in and needs no
    shared file to know what this package can do.

Nothing here re-implements a check or changes one: a capability is the
package's own function, reached by name. What the package cannot do is not
listed; :data:`NOT_CAPABILITIES` says what a reader might expect to find here
and why it is absent.

Discovering the entry modules of every package is the host's job: import
``omni.<package>.entry`` and call ``register``. This module imports only its own
package, so loading it cannot pull a screen toolkit into a headless run.
"""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from typing import Any, Final

from omni.datasci import automl, baseline, explain, leakage, tracking

__all__ = [
    "CAPABILITIES",
    "ENTRY_VERSION",
    "NOT_CAPABILITIES",
    "Capability",
    "capabilities",
    "register",
    "resolve",
]

#: Bumped when the shape of this entry changes, not when a capability is added.
ENTRY_VERSION: Final = 1


@dataclass(frozen=True)
class Capability:
    """One thing the package can do, named the way a caller asks for it."""

    name: str
    summary: str
    call: Callable[..., Any]
    module: str

    def as_dict(self) -> dict[str, str]:
        """The capability as plain data, for a menu, a log or a test."""
        return {"name": self.name, "summary": self.summary, "module": self.module}


#: Every public function the package exposes, one entry each. The names are
#: ``<package>.<module>.<function>`` so a table collected from several packages
#: cannot collide.
CAPABILITIES: Final[tuple[Capability, ...]] = (
    Capability(
        name="datasci.baseline.random_split",
        summary="Refused on purpose: a random split leaks the future into the past.",
        call=baseline.random_split,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.baseline.time_split",
        summary="Split by time so every training row is older than every test row.",
        call=baseline.time_split,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.baseline.walk_forward",
        summary="Expanding-window folds: fold k trains on everything before block k.",
        call=baseline.walk_forward,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.baseline.regression_metrics",
        summary="MAE, RMSE, MAPE and R squared, each on exact decimals.",
        call=baseline.regression_metrics,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.baseline.mean_baseline",
        summary="The mean of the training values: the baseline a model must beat.",
        call=baseline.mean_baseline,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.baseline.majority_baseline",
        summary="The most frequent label, refusing a tie by naming the tied labels.",
        call=baseline.majority_baseline,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.baseline.classification_metrics",
        summary="Precision, recall and F1 for one declared positive label.",
        call=baseline.classification_metrics,
        module="omni.datasci.baseline",
    ),
    Capability(
        name="datasci.explain.canonical_json",
        summary="One JSON text per value: sorted keys, no spaces, no NaN.",
        call=explain.canonical_json,
        module="omni.datasci.explain",
    ),
    Capability(
        name="datasci.explain.permutation_importance",
        summary="Shuffle each feature in turn and report the metric's change.",
        call=explain.permutation_importance,
        module="omni.datasci.explain",
    ),
    Capability(
        name="datasci.explain.linear_attribution",
        summary="Split sum(coefficient * (value - baseline)) across the features.",
        call=explain.linear_attribution,
        module="omni.datasci.explain",
    ),
    Capability(
        name="datasci.explain.record",
        summary="Build a run record whose id is the hash of its own content.",
        call=explain.record,
        module="omni.datasci.explain",
    ),
    Capability(
        name="datasci.explain.compare",
        summary="Order runs by one metric, refusing a run that does not report it.",
        call=explain.compare,
        module="omni.datasci.explain",
    ),
    Capability(
        name="datasci.explain.table",
        summary="A markdown table of the runs, with every metric shown.",
        call=explain.table,
        module="omni.datasci.explain",
    ),
    Capability(
        name="datasci.leakage.check",
        summary="Run every leakage check the supplied evidence allows.",
        call=leakage.check,
        module="omni.datasci.leakage",
    ),
    # -- the baseline chooser and the run log this branch added
    Capability(
        name="datasci.automl.select_baseline",
        summary="Pick the baseline a dataset and a task point at, with its reason.",
        call=automl.select_baseline,
        module="omni.datasci.automl",
    ),
    Capability(
        name="datasci.tracking.read_log",
        summary="Read a run log back as runs.",
        call=tracking.read_log,
        module="omni.datasci.tracking",
    ),
    Capability(
        name="datasci.tracking.compare_runs",
        summary="Compare two runs metric by metric.",
        call=tracking.compare_runs,
        module="omni.datasci.tracking",
    ),
    Capability(
        name="datasci.tracking.best_run",
        summary="The run that wins on a named metric.",
        call=tracking.best_run,
        module="omni.datasci.tracking",
    ),
)

#: What a reader might expect to find here, and why it is not a capability.
#: The classes are the vocabulary the functions speak: a caller receives them,
#: it does not call them as an operation, so they are not entries.
NOT_CAPABILITIES: Final[dict[str, str]] = {
    "datasci.automl.CandidateScore": "a returned value: one candidate and its score",
    "datasci.automl.AutoMlReport": "a returned value: the whole search result",
    "datasci.automl.AutoMlError": "an exception a caller catches, not an operation",
    "datasci.tracking.Run": "a returned value: one recorded run",
    "datasci.tracking.RunLog": "a returned value: the log a run is appended to",
    "datasci.tracking.ExperimentError": "an exception a caller catches, not an operation",
    "datasci.baseline.Split": "a returned value: the shape time_split answers with",
    "datasci.baseline.Fold": "a returned value: one walk-forward fold",
    "datasci.baseline.RegressionMetrics": "a returned value: the metric set",
    "datasci.baseline.ClassificationMetrics": "a returned value: the metric set",
    "datasci.baseline.SplitError": "an exception type raised by time_split/walk_forward",
    "datasci.explain.ExplainError": "an exception type",
    "datasci.explain.Importance": "a returned value: one feature's importance",
    "datasci.explain.Contribution": "a returned value: one feature's share",
    "datasci.explain.Experiment": "a returned value: one run record",
    "datasci.leakage.LeakageError": "an exception type",
    "datasci.leakage.Finding": "a returned value: one finding",
}


def capabilities() -> tuple[Capability, ...]:
    """Every capability, in the order this module declares them."""
    return CAPABILITIES


def register(
    registry: MutableMapping[str, Callable[..., Any]] | None = None,
) -> dict[str, Callable[..., Any]]:
    """The execution table: capability name -> the callable that performs it.

    With no argument the table is fresh and belongs to the caller. With a
    mapping the entries are added to it, so a host holding one registry for
    several packages passes it in and keeps collecting.
    """
    table: dict[str, Callable[..., Any]] = {
        capability.name: capability.call for capability in CAPABILITIES
    }
    if registry is not None:
        registry.update(table)
    return table


def resolve(name: str) -> Callable[..., Any]:
    """One capability's callable by name, refusing a name this package does not have."""
    for capability in CAPABILITIES:
        if capability.name == name:
            return capability.call
    known = ", ".join(capability.name for capability in CAPABILITIES)
    raise KeyError(f"{name!r} is not a datasci capability; known: {known}")
