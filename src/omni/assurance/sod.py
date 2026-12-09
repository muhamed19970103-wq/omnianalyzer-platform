"""Segregation of duties: declared role pairs that one person may not hold.

The matrix is general and declared, not derived from one client's chart. A client's
own role names are matched to these roles by name; a role that does not match stays
"undetermined" and is reported, never mapped by guess.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: The default roles, in Arabic and English, with the English key used internally.
DEFAULT_ROLES: dict[str, str] = {
    "إعداد": "prepare",
    "اعتماد": "approve",
    "ترحيل": "post",
    "دفع": "pay",
    "تسوية بنكية": "bank_reconciliation",
}
#: Pairs one person may not hold at the same time.
DEFAULT_CONFLICTS: tuple[tuple[str, str], ...] = (
    ("prepare", "approve"),
    ("prepare", "post"),
    ("approve", "pay"),
    ("post", "pay"),
    ("prepare", "bank_reconciliation"),
    ("approve", "bank_reconciliation"),
)
#: The label used when a client role does not match any declared role.
UNDETERMINED = "غير محدد"


@dataclass(frozen=True, slots=True)
class SodViolation:
    """One person holding two roles that must be separate."""

    user: str
    first: str
    second: str

    def to_dict(self) -> dict[str, str]:
        """A JSON-ready view."""
        return {"user": self.user, "first": self.first, "second": self.second}


@dataclass(frozen=True, slots=True)
class SodReport:
    """Violations, unknown roles and the matrix that was applied."""

    violations: tuple[SodViolation, ...] = field(default_factory=tuple)
    undetermined: tuple[tuple[str, str], ...] = ()
    matrix: tuple[tuple[str, str], ...] = DEFAULT_CONFLICTS

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view."""
        return {
            "violations": [violation.to_dict() for violation in self.violations],
            "undetermined": [list(pair) for pair in self.undetermined],
            "matrix": [list(pair) for pair in self.matrix],
        }


def map_role(role: str, roles: dict[str, str] | None = None) -> str:
    """Map a client role name to a declared role, or say it is undetermined."""
    table = roles or DEFAULT_ROLES
    key = role.strip()
    if key in table:
        return table[key]
    for declared in table.values():
        if key == declared:
            return declared
    return UNDETERMINED


def check_sod_from_config(assignments: list[tuple[str, str]], config: object) -> SodReport:
    """Apply the roles and conflicts from a settings file."""
    roles = getattr(config, "roles", None)
    conflicts = getattr(config, "conflicts", None)
    if not isinstance(roles, dict) or conflicts is None:
        raise TypeError("config must expose roles and conflicts")
    return check_sod(assignments, roles=roles, conflicts=tuple(conflicts))


def check_sod(
    assignments: list[tuple[str, str]],
    *,
    roles: dict[str, str] | None = None,
    conflicts: tuple[tuple[str, str], ...] = DEFAULT_CONFLICTS,
) -> SodReport:
    """Find users holding both sides of a conflicting pair."""
    table = roles or DEFAULT_ROLES
    held: dict[str, set[str]] = {}
    undetermined: list[tuple[str, str]] = []
    for user, role in assignments:
        declared = map_role(role, table)
        if declared == UNDETERMINED:
            undetermined.append((user, role))
            continue
        held.setdefault(user, set()).add(declared)
    violations: list[SodViolation] = []
    for user, declared_roles in sorted(held.items()):
        for first, second in conflicts:
            if first in declared_roles and second in declared_roles:
                violations.append(SodViolation(user, first, second))
    return SodReport(
        violations=tuple(violations),
        undetermined=tuple(undetermined),
        matrix=tuple(conflicts),
    )
