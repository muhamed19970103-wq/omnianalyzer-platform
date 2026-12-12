"""OmniAnalyzer core engine.

The package is organised in strict layers; a module may import only from its own
layer or from a layer below it (see ``docs/architecture.md``).

Layer 0: ``omni.core``        identifiers, canonical JSON, exceptions, config
Layer 1: ``omni.values``      typed value model (money, quantity, temporal, text)
Layer 2: ``omni.provenance``  provenance records
         ``omni.lineage``     lineage records and graph
         ``omni.oplog``       operation log, replay engine
         ``omni.audit``       append-only audit trail
Layer 3: ``omni.dataset``     immutable Arrow-backed dataset abstraction
Layer 4: ``omni.rules``       declarative rule packs
         ``omni.viz``         chart specification
Layer 5: ``omni.cli``         command line surface
"""

from __future__ import annotations

__all__ = ["ENGINE_VERSION", "__version__"]

__version__ = "0.1.8"

#: Version stamped into every operation-log entry and lineage node. Changing
#: computation semantics *must* bump this value, because replay determinism is
#: asserted per engine version.
ENGINE_VERSION = "0.1.0"
