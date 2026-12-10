"""The same entity seen through Excel, a PDF and a database.

A customer shows up three times in a real engagement: as a row in the client's
spreadsheet, as a block of text lifted from a scanned invoice, and as a row an ERP
cursor returned. The three never agree on spelling, and reconciling them by eye is
where audit work goes wrong. This package turns each sighting into one typed
record (:mod:`omni.analysis.cross_source.records`), compares two records field by
field (:mod:`omni.analysis.cross_source.rules`), writes down why it decided what it
decided (:mod:`omni.analysis.cross_source.log`), and refuses to build an entity that
would hold two values of one hard identifier
(:mod:`omni.analysis.cross_source.entities`).

What it adds over :mod:`omni.analysis.linkage`, which scores arbitrary record
pairs: typed entity records, a guard rule that refuses to merge two records whose
tax numbers differ however alike their names are, Arabic and Latin matching keys
built on the project's own primitives, exact decimal amounts, and a decision that
names the rule behind it.

The module owns no I/O. Excel rows arrive as mappings (what ``openpyxl`` or a
``pandas`` frame yields), PDF text arrives as the text ``omni.extract`` produced,
and database rows arrive as mappings from a ``connectors`` cursor. Reading bytes
stays where it already lives.

Example:
    >>> from omni.analysis.cross_source import MatchEngine, from_database_row
    >>> from omni.analysis.cross_source import from_excel_row
    >>> sheet = {"اسم الشركة": "شركة النور للتجارة", "الرقم الضريبي": "123-456-789"}
    >>> row = {"company": "النور للتجارة", "tax_id": "123456789"}
    >>> left, _ = from_excel_row(sheet, sheet="s", row_number=14, uri="clients.xlsx")
    >>> right, _ = from_database_row(row, uri="db://erp", table="customers", key="88")
    >>> MatchEngine().compare(left, right).decision.value
    'confirmed'
"""

from __future__ import annotations

from omni.analysis.cross_source.adapters import (
    FIELD_ALIASES,
    ExtractionReport,
    from_database_row,
    from_excel_row,
    from_mapping,
    from_pdf_text,
)
from omni.analysis.cross_source.amounts import (
    AmountReading,
    amount_key,
    amounts_agree,
    format_amount,
    parse_amount,
)
from omni.analysis.cross_source.compare import Totals
from omni.analysis.cross_source.engine import (
    DEFAULT_WEIGHTS,
    Decision,
    MatchEngine,
    MatchPolicy,
    MatchResult,
    Reconciliation,
)
from omni.analysis.cross_source.entities import RefusedMerge, build_entities
from omni.analysis.cross_source.keys import (
    address_tokens,
    identifier_key,
    name_key,
    name_tokens,
    phone_key,
    token_set_score,
)
from omni.analysis.cross_source.log import DecisionLog
from omni.analysis.cross_source.provenance_bridge import decision_provenance
from omni.analysis.cross_source.records import (
    HARD_IDENTIFIER_KINDS,
    IDENTIFIER_LABELS_AR,
    SOURCE_LABELS_AR,
    EntityRecord,
    Identifier,
    IdentifierKind,
    SourceKind,
    SourceStamp,
)
from omni.analysis.cross_source.rules import RULE_LABELS_AR, Evidence

__all__ = [
    "DEFAULT_WEIGHTS",
    "FIELD_ALIASES",
    "HARD_IDENTIFIER_KINDS",
    "IDENTIFIER_LABELS_AR",
    "RULE_LABELS_AR",
    "SOURCE_LABELS_AR",
    "AmountReading",
    "Decision",
    "DecisionLog",
    "EntityRecord",
    "Evidence",
    "ExtractionReport",
    "Identifier",
    "IdentifierKind",
    "MatchEngine",
    "MatchPolicy",
    "MatchResult",
    "Reconciliation",
    "RefusedMerge",
    "SourceKind",
    "SourceStamp",
    "Totals",
    "address_tokens",
    "amount_key",
    "amounts_agree",
    "build_entities",
    "decision_provenance",
    "format_amount",
    "from_database_row",
    "from_excel_row",
    "from_mapping",
    "from_pdf_text",
    "identifier_key",
    "name_key",
    "name_tokens",
    "parse_amount",
    "phone_key",
    "token_set_score",
]
