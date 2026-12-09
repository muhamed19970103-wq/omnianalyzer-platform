"""Interactive form fields as stored in the PDF.

A filled form is the cheapest kind of extraction there is: the value is stored as
data, not as pixels, so it is read at full confidence and never OCR'd.
"""

from __future__ import annotations

import pymupdf

from omni.extract.models import BBox, FormField


def form_fields(document: pymupdf.Document) -> list[FormField]:
    """Every widget in the document, with its stored value and box."""
    fields: list[FormField] = []
    if not document.is_form_pdf:
        return fields
    for index in range(document.page_count):
        page = document[index]
        try:
            widgets = list(page.widgets())
        except Exception:
            continue
        for widget in widgets:
            name = str(getattr(widget, "field_name", "") or "").strip()
            if not name:
                continue
            kind = str(getattr(widget, "field_type_string", "") or "unknown")
            value = getattr(widget, "field_value", "")
            if isinstance(value, (list, tuple)):
                rendered = ", ".join(str(item) for item in value)
            else:
                rendered = "" if value is None else str(value)
            rect = getattr(widget, "rect", None)
            box = BBox.from_seq((rect.x0, rect.y0, rect.x1, rect.y1)) if rect is not None else None
            options = tuple(str(item) for item in (getattr(widget, "choice_values", None) or ()))
            fields.append(
                FormField(
                    name=name,
                    kind=kind,
                    value=rendered.strip(),
                    page=index,
                    bbox=box,
                    options=options,
                )
            )
    return fields


def fields_as_values(fields: list[FormField]) -> dict[str, str]:
    """A plain mapping, for extractors that look up a field by name."""
    return {field.name: field.value for field in fields if field.value}
