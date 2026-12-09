"""JSON, XML, XBRL, UBL and SAF-T readers.

Money never becomes a float: JSON numbers with a fractional part are parsed as
``Decimal`` and every amount coming out of XML is converted through
``Decimal(text)``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as SafeET

from omni.readers.ooxml import ReaderError

JSON_MAX_BYTES = 64 * 1024 * 1024

XBRLI_NS = "http://www.xbrl.org/2003/instance"
UBL_INVOICE_MARKERS = (
    "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
)
SAFT_MARKERS = ("StandardAuditFile-Taxation", "StandardAuditFile-Tax")


def _local(tag: str) -> str:
    """Local."""
    return tag.rsplit("}", 1)[-1]


def _ns(tag: str) -> str:
    """Ns."""
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


def _decimal(text: str | None) -> Decimal | None:
    """Decimal."""
    if text is None:
        return None
    cleaned = text.strip().replace(" ", "")
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ReaderError(
            "a numeric field does not hold a number",
            code="OMNI-RDR-041",
            context={"text": text[:40]},
        ) from exc


def _maybe_decimal(text: str | None) -> Decimal | None:
    """A numeric value when the text is a number; None when the fact is text."""
    if text is None:
        return None
    try:
        return Decimal(text.strip().replace(" ", ""))
    except InvalidOperation:
        return None


def _first_or(element: Any, *names: str) -> Any | None:
    """First or."""
    for name in names:
        found = _first(element, name)
        if found is not None:
            return found
    return None


def _children(element: Any, name: str) -> list[Any]:
    """Children."""
    return [child for child in list(element) if _local(child.tag) == name]


def _first(element: Any, name: str) -> Any | None:
    """First."""
    for child in list(element):
        if _local(child.tag) == name:
            return child
    return None


def _descend(element: Any, *names: str) -> Any | None:
    """Descend."""
    node = element
    for name in names:
        if node is None:
            return None
        node = _first(node, name)
    return node


def _text_at(element: Any, *names: str) -> str | None:
    """Text at."""
    node = _descend(element, *names)
    if node is None or node.text is None:
        return None
    return str(node.text).strip()


def _parse_xml(path: Path) -> Any:
    """Parse xml."""
    if not path.exists():
        raise ReaderError(
            "the file does not exist", code="OMNI-RDR-040", context={"path": str(path)}
        )
    try:
        return SafeET.parse(str(path)).getroot()
    except Exception as exc:  # a malformed document is reported, not raised raw
        raise ReaderError(
            "the XML document could not be parsed",
            code="OMNI-RDR-042",
            context={"path": str(path), "reason": type(exc).__name__},
        ) from exc


# --------------------------------------------------------------------------- JSON


@dataclass(slots=True)
class JsonDocument:
    """Records found in a JSON file, with money kept exact."""

    records: list[dict[str, Any]]
    root_kind: str
    record_path: str
    decimals_seen: int = 0

    def money_fields(self) -> list[str]:
        """Money fields."""
        found: set[str] = set()
        for record in self.records:
            for key, value in record.items():
                if isinstance(value, Decimal):
                    found.add(key)
        return sorted(found)


def _records_from(data: Any) -> tuple[list[dict[str, Any]], str, str]:
    """Records from."""
    if isinstance(data, list):
        rows = [row if isinstance(row, dict) else {"value": row} for row in data]
        return rows, "array", "$"
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, list) and value and all(isinstance(row, dict) for row in value):
                return list(value), "object", f"$.{key}"
        return [data], "object", "$"
    return [{"value": data}], "scalar", "$"


def _count_decimals(value: Any) -> int:
    """Count decimals."""
    if isinstance(value, Decimal):
        return 1
    if isinstance(value, dict):
        return sum(_count_decimals(item) for item in value.values())
    if isinstance(value, list):
        return sum(_count_decimals(item) for item in value)
    return 0


#: The byte-order marks RFC 8259 section 8.1 lets a JSON file carry, longest
#: first so that the UTF-32 marks are not read as the shorter UTF-16 ones.
_JSON_MARKS: tuple[tuple[bytes, str], ...] = (
    (b"\x00\x00\xfe\xff", "utf-32"),
    (b"\xff\xfe\x00\x00", "utf-32"),
    (b"\xfe\xff", "utf-16"),
    (b"\xff\xfe", "utf-16"),
    (b"\xef\xbb\xbf", "utf-8-sig"),
)


def _decode_json_text(path: Path) -> str:
    """Decode a JSON file, honouring the byte-order marks the standard allows.

    The file used to be decoded as UTF-8 before the parse, so a byte that is not
    UTF-8 raised a raw UnicodeDecodeError at the caller, and a valid UTF-16
    document was rejected outright.
    """
    payload = path.read_bytes()
    for mark, encoding in _JSON_MARKS:
        if payload.startswith(mark):
            try:
                return payload.decode(encoding)
            except UnicodeDecodeError as exc:
                raise ReaderError(
                    "the JSON file carries a byte-order mark its bytes contradict",
                    code="OMNI-RDR-041",
                    context={"path": str(path), "encoding": encoding, "byte": exc.start},
                ) from exc
    try:
        return payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReaderError(
            "the JSON file is neither UTF-8 nor marked with its encoding",
            code="OMNI-RDR-042",
            context={"path": str(path), "byte": exc.start},
        ) from exc


def read_json(path: Path) -> JsonDocument:
    """Read json."""
    if not path.exists():
        raise ReaderError(
            "the file does not exist", code="OMNI-RDR-040", context={"path": str(path)}
        )
    size = path.stat().st_size
    if size > JSON_MAX_BYTES:
        raise ReaderError(
            "the JSON file is larger than the reader limit",
            code="OMNI-RDR-043",
            context={"path": str(path), "size": size, "limit": JSON_MAX_BYTES},
        )
    text = _decode_json_text(path)
    try:
        data = json.loads(text, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise ReaderError(
            "the JSON file is not valid JSON",
            code="OMNI-RDR-044",
            context={"path": str(path), "line": exc.lineno, "column": exc.colno},
        ) from exc
    except RecursionError as exc:
        # A hundred thousand open brackets is not a document, and the interpreter
        # says so with RecursionError, which used to reach the caller raw.
        raise ReaderError(
            "the JSON file nests deeper than this reader follows",
            code="OMNI-RDR-045",
            context={"path": str(path)},
        ) from exc
    except ValueError as exc:
        # An integer of ten thousand digits is refused by the interpreter's own
        # digit limit with a ValueError, not a JSONDecodeError.
        raise ReaderError(
            "the JSON file holds a number this reader cannot represent",
            code="OMNI-RDR-046",
            context={"path": str(path), "reason": str(exc)[:200]},
        ) from exc
    records, kind, record_path = _records_from(data)
    return JsonDocument(
        records=records,
        root_kind=kind,
        record_path=record_path,
        decimals_seen=_count_decimals(data),
    )


# ---------------------------------------------------------------------------- XBRL


@dataclass(slots=True)
class XbrlContext:
    """XbrlContext."""

    context_id: str
    entity: str
    period_start: str | None
    period_end: str | None
    instant: str | None
    dimensions: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class XbrlFact:
    """XbrlFact."""

    concept: str
    namespace: str
    value: str
    numeric: Decimal | None
    context_ref: str | None
    unit_ref: str | None
    decimals: str | None
    sign: str | None


@dataclass(slots=True)
class XbrlDocument:
    """XbrlDocument."""

    facts: list[XbrlFact]
    contexts: dict[str, XbrlContext]
    units: dict[str, str]
    namespaces: dict[str, str]

    def monetary_facts(self) -> list[XbrlFact]:
        """Monetary facts."""
        return [fact for fact in self.facts if fact.unit_ref is not None]


def read_xbrl(path: Path) -> XbrlDocument:
    """Read xbrl."""
    root = _parse_xml(path)
    contexts: dict[str, XbrlContext] = {}
    units: dict[str, str] = {}
    facts: list[XbrlFact] = []
    for element in list(root):
        local = _local(element.tag)
        if local == "context":
            context_id = element.attrib.get("id", "")
            entity = _text_at(element, "entity", "identifier") or ""
            start = _text_at(element, "period", "startDate")
            end = _text_at(element, "period", "endDate")
            instant = _text_at(element, "period", "instant")
            dimensions: dict[str, str] = {}
            segment = _descend(element, "entity", "segment")
            if segment is not None:
                for member in list(segment):
                    dimension = member.attrib.get("dimension")
                    if dimension:
                        dimensions[dimension] = (member.text or "").strip()
            contexts[context_id] = XbrlContext(
                context_id=context_id,
                entity=entity,
                period_start=start,
                period_end=end,
                instant=instant,
                dimensions=dimensions,
            )
        elif local == "unit":
            measure = _text_at(element, "measure") or ""
            units[element.attrib.get("id", "")] = measure
        elif local == "schemaRef":
            continue
        else:
            text = (element.text or "").strip()
            facts.append(
                XbrlFact(
                    concept=local,
                    namespace=_ns(element.tag),
                    value=text,
                    numeric=_maybe_decimal(text) if text else None,
                    context_ref=element.attrib.get("contextRef"),
                    unit_ref=element.attrib.get("unitRef"),
                    decimals=element.attrib.get("decimals"),
                    sign=element.attrib.get("sign"),
                )
            )
    return XbrlDocument(facts=facts, contexts=contexts, units=units, namespaces={})


# ----------------------------------------------------------------------------- UBL


@dataclass(slots=True)
class UblLine:
    """UblLine."""

    line_id: str | None
    name: str | None
    quantity: Decimal | None
    unit_code: str | None
    unit_price: Decimal | None
    line_total: Decimal | None
    tax_amount: Decimal | None


@dataclass(slots=True)
class UblInvoice:
    """UblInvoice."""

    kind: str
    invoice_id: str | None
    issue_date: str | None
    currency: str | None
    supplier: str | None
    supplier_tax_id: str | None
    customer: str | None
    lines: list[UblLine]
    tax_total: Decimal | None
    payable: Decimal | None
    line_sum: Decimal | None

    def totals_consistent(self) -> bool:
        """The lines plus the tax must equal the payable total."""
        if self.line_sum is None or self.payable is None:
            return False
        if self.tax_total is None:
            return self.line_sum == self.payable
        return self.line_sum + self.tax_total == self.payable


def _party_name(party: Any) -> tuple[str | None, str | None]:
    """Party name."""
    if party is None:
        return None, None
    node = _first(party, "Party") if _first(party, "Party") is not None else party
    name = _text_at(node, "PartyName", "Name")
    if name is None:
        name = _text_at(node, "PartyLegalEntity", "RegistrationName")
    tax_id = _text_at(node, "PartyTaxScheme", "CompanyID")
    return name, tax_id


def read_ubl(path: Path) -> UblInvoice:
    """Read ubl."""
    root = _parse_xml(path)
    kind = _local(root.tag)
    currency = None
    payable_node = _descend(root, "LegalMonetaryTotal", "PayableAmount")
    if payable_node is not None:
        currency = payable_node.attrib.get("currencyID")
    lines: list[UblLine] = []
    for line in [child for child in list(root) if _local(child.tag).endswith("Line")]:
        quantity_node = _first_or(line, "InvoicedQuantity", "CreditedQuantity")
        price_node = _descend(line, "Price", "PriceAmount")
        lines.append(
            UblLine(
                line_id=_text_at(line, "ID"),
                name=_text_at(line, "Item", "Name"),
                quantity=_decimal(quantity_node.text if quantity_node is not None else None),
                unit_code=(
                    quantity_node.attrib.get("unitCode") if quantity_node is not None else None
                ),
                unit_price=_decimal(price_node.text if price_node is not None else None),
                line_total=_decimal(_text_at(line, "LineExtensionAmount")),
                tax_amount=_decimal(_text_at(line, "TaxTotal", "TaxAmount")),
            )
        )
    supplier, supplier_tax = _party_name(_first(root, "AccountingSupplierParty"))
    customer, _ = _party_name(_first(root, "AccountingCustomerParty"))
    line_sum = sum((line.line_total for line in lines if line.line_total is not None), Decimal("0"))
    return UblInvoice(
        kind=kind,
        invoice_id=_text_at(root, "ID"),
        issue_date=_text_at(root, "IssueDate"),
        currency=currency,
        supplier=supplier,
        supplier_tax_id=supplier_tax,
        customer=customer,
        lines=lines,
        tax_total=_decimal(_text_at(root, "TaxTotal", "TaxAmount")),
        payable=_decimal(payable_node.text if payable_node is not None else None),
        line_sum=line_sum if lines else None,
    )


# --------------------------------------------------------------------------- SAF-T


@dataclass(slots=True)
class SafTInvoice:
    """SafTInvoice."""

    invoice_no: str | None
    invoice_date: str | None
    customer_id: str | None
    net_total: Decimal | None
    tax_payable: Decimal | None
    gross_total: Decimal | None
    line_count: int


@dataclass(slots=True)
class SafTDocument:
    """SafTDocument."""

    audit_version: str | None
    company_id: str | None
    tax_registration: str | None
    currency: str | None
    date_created: str | None
    invoices: list[SafTInvoice]

    def sum_gross(self) -> Decimal:
        """Sum gross."""
        totals = [item.gross_total for item in self.invoices if item.gross_total is not None]
        return sum(totals, Decimal("0"))


def read_saft(path: Path) -> SafTDocument:
    """Read saft."""
    root = _parse_xml(path)
    header = _first(root, "Header")
    invoices: list[SafTInvoice] = []
    for invoice in [node for node in root.iter() if _local(node.tag) == "Invoice"]:
        totals = _first(invoice, "DocumentTotals")
        lines = [node for node in list(invoice) if _local(node.tag) == "Line"]
        invoices.append(
            SafTInvoice(
                invoice_no=_text_at(invoice, "InvoiceNo"),
                invoice_date=_text_at(invoice, "InvoiceDate"),
                customer_id=_text_at(invoice, "CustomerID"),
                net_total=_decimal(_text_at(totals, "NetTotal") if totals is not None else None),
                tax_payable=_decimal(
                    _text_at(totals, "TaxPayable") if totals is not None else None
                ),
                gross_total=_decimal(
                    _text_at(totals, "GrossTotal") if totals is not None else None
                ),
                line_count=len(lines),
            )
        )
    return SafTDocument(
        audit_version=_text_at(header, "AuditFileVersion") if header is not None else None,
        company_id=_text_at(header, "CompanyID") if header is not None else None,
        tax_registration=_text_at(header, "TaxRegistrationNumber") if header is not None else None,
        currency=_text_at(header, "CurrencyCode") if header is not None else None,
        date_created=_text_at(header, "DateCreated") if header is not None else None,
        invoices=invoices,
    )


# ---------------------------------------------------------------------- generic XML


@dataclass(slots=True)
class XmlDocument:
    """A generic XML document: its shape, and the repeated rows inside it."""

    root_tag: str
    namespace: str
    element_count: int
    max_depth: int
    repeated_tag: str | None
    records: list[dict[str, str]]


def _flatten(element: Any, prefix: str = "") -> dict[str, str]:
    values: dict[str, str] = {}
    for child in list(element):
        name = f"{prefix}{_local(child.tag)}"
        if list(child):
            values.update(_flatten(child, prefix=f"{name}."))
        elif child.text is not None and child.text.strip():
            values[name] = child.text.strip()
    return values


def read_generic_xml(path: Path) -> XmlDocument:
    """Read any XML document: count elements, and lift its repeated rows."""
    root = _parse_xml(path)
    element_count = 0
    max_depth = 0
    groups: dict[str, list[Any]] = {}
    stack: list[tuple[Any, int]] = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        element_count += 1
        max_depth = max(max_depth, depth)
        for child in list(node):
            stack.append((child, depth + 1))
            if node is root:
                groups.setdefault(_local(child.tag), []).append(child)
    repeated = [(tag, nodes) for tag, nodes in groups.items() if len(nodes) > 1]
    repeated_tag = repeated[0][0] if repeated else None
    records = [_flatten(node) for node in repeated[0][1]] if repeated else []
    return XmlDocument(
        root_tag=_local(root.tag),
        namespace=_ns(root.tag),
        element_count=element_count,
        max_depth=max_depth,
        repeated_tag=repeated_tag,
        records=records,
    )


# ------------------------------------------------------------------------- dispatch


@dataclass(slots=True)
class StructuredDocument:
    """One parsed structured document, with the branch its kind filled in."""

    kind: str
    json: JsonDocument | None = None
    xbrl: XbrlDocument | None = None
    ubl: UblInvoice | None = None
    saft: SafTDocument | None = None
    xml: XmlDocument | None = None


def detect_kind(path: Path) -> str:
    """Detect kind."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        return "json"
    if suffix in {".xml", ".xbrl", ".ubl"}:
        root = _parse_xml(path)
        namespace = _ns(root.tag)
        if XBRLI_NS in namespace or _local(root.tag) == "xbrl":
            return "xbrl"
        if any(marker in namespace for marker in UBL_INVOICE_MARKERS):
            return "ubl"
        if any(marker in namespace for marker in SAFT_MARKERS):
            return "saft"
        return "xml"
    raise ReaderError(
        "the file extension is not a structured format",
        code="OMNI-RDR-046",
        context={"path": str(path), "suffix": suffix},
    )


def read_structured(path: Path) -> StructuredDocument:
    """Read structured."""
    kind = detect_kind(path)
    if kind == "json":
        return StructuredDocument(kind="json", json=read_json(path))
    if kind == "xbrl":
        return StructuredDocument(kind="xbrl", xbrl=read_xbrl(path))
    if kind == "ubl":
        return StructuredDocument(kind="ubl", ubl=read_ubl(path))
    if kind == "saft":
        return StructuredDocument(kind="saft", saft=read_saft(path))
    return StructuredDocument(kind="xml", xml=read_generic_xml(path))
