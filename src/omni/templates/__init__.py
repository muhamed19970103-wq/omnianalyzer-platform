"""Ready-made dashboards, one set per persona.

A template is plain data: a name, the person it is written for, and a design
in the format the designer already saves (``version`` 1, ``cards``, ``filters``).
Nothing here imports Qt: the interface receives these as dictionaries and
draws them, so the library can be tested and shipped on its own.
"""

from omni.templates.library import (
    DESIGN_VERSION,
    MARKS,
    PERSONAS,
    Template,
    as_payload,
    get_template,
    list_templates,
    personas,
    templates_for,
    validate_design,
)

__all__ = [
    "DESIGN_VERSION",
    "MARKS",
    "PERSONAS",
    "Template",
    "as_payload",
    "get_template",
    "list_templates",
    "personas",
    "templates_for",
    "validate_design",
]
