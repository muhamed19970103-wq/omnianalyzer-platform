"""Who may do what: roles, permissions, and a refusal that names what is missing.

A permission is a verb on a thing (``report.approve``), a role is a named set of
permissions, and a person holds roles. The check is a set membership, which is
the whole point: there is no rule engine to reason about, and a refusal can say
exactly which permission the person did not have.

A policy file may replace the built-in roles. Every permission it names has to be
one this build knows: a typo in a policy would otherwise grant nothing and look
like a working configuration, so it is refused by name when the file is read.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from omni.core.exceptions import OmniError


class Permission(StrEnum):
    """A thing a person may be allowed to do."""

    DATASET_READ = "dataset.read"
    DATASET_WRITE = "dataset.write"
    REPORT_BUILD = "report.build"
    REPORT_APPROVE = "report.approve"
    PROJECT_DELETE = "project.delete"
    LICENCE_MANAGE = "licence.manage"
    USER_MANAGE = "user.manage"
    AUDIT_READ = "audit.read"


class Role(StrEnum):
    """A named set of permissions."""

    VIEWER = "viewer"
    ANALYST = "analyst"
    REVIEWER = "reviewer"
    ADMIN = "admin"


#: What each built-in role grants. ``ADMIN`` is every permission, by definition.
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.VIEWER: frozenset({Permission.DATASET_READ}),
    Role.ANALYST: frozenset(
        {Permission.DATASET_READ, Permission.DATASET_WRITE, Permission.REPORT_BUILD}
    ),
    Role.REVIEWER: frozenset(
        {
            Permission.DATASET_READ,
            Permission.DATASET_WRITE,
            Permission.REPORT_BUILD,
            Permission.REPORT_APPROVE,
            Permission.AUDIT_READ,
        }
    ),
    Role.ADMIN: frozenset(Permission),
}


class AccessDeniedError(OmniError):
    """Raised when a person asks for something their roles do not grant."""

    def __init__(self, user_id: str, permission: Permission, roles: tuple[str, ...]) -> None:
        """Name the person, the permission, and the roles they actually hold."""
        held = "، ".join(roles) if roles else "بدون دور"
        super().__init__(
            f"«{user_id}» مش مخوّل يعمل «{permission.value}»؛ أدواره: {held}.",
            code="OMNI-SEC-001",
            context={"user_id": user_id, "permission": permission.value, "roles": list(roles)},
        )
        self.user_id = user_id
        self.permission = permission
        self.roles = roles


def normalize_roles(values: object) -> tuple[Role, ...]:
    """The roles this build can name, in the order given, and nothing for the rest.

    الغرض إن الرفض يبقى هو الافتراضي لما البيانات ناقصة أو غلط: ``None``، نص فاضي،
    أو اسم دور مش موجود في البناء ده كلهم بيرجعوا ``()`` — يعني ولا صلاحية — مش
    استثناء بيوقف البرنامج، ومش دور أعلى بالغلط. برنامج مراجعة بيسقط لـ«مفتوح»
    لما البيانات ناقصة أسوأ من برنامج بيرفض.

    A bare string is one role name, not a sequence of characters.
    """
    if values is None:
        return ()
    items: Iterable[object] = (values,) if isinstance(values, str) else values  # type: ignore[assignment]
    found: dict[Role, None] = {}
    for item in items:
        role: Role | None
        if isinstance(item, Role):
            role = item
        elif isinstance(item, str):
            try:
                role = Role(item.strip().lower())
            except ValueError:
                role = None
        else:
            role = None
        if role is not None:
            found[role] = None
    return tuple(found)


@dataclass(frozen=True)
class Principal:
    """One person and the roles they hold."""

    user_id: str
    roles: tuple[Role, ...] = ()

    def __post_init__(self) -> None:
        """Refuse a principal with no identity, and keep only roles this build knows."""
        if not self.user_id.strip():
            raise ValueError("المستخدم لازم يكون ليه اسم/رقم")
        object.__setattr__(self, "roles", normalize_roles(self.roles))

    @classmethod
    def from_names(cls, user_id: str, names: object = None) -> Principal:
        """A principal from raw names, the way a settings file or a token carries them.

        الدور المش معروف بيتشال، مش بيترفع لـadmin ومش بيرمي استثناء وقت القراءة:
        المستخدم بيفضل موجود بصلاحية أقل، والرفض بيجي ساعتها من ``AccessControl``
        برسالة بتقول إيه اللي ناقص.
        """
        return cls(user_id=user_id, roles=normalize_roles(names))

    def role_names(self) -> tuple[str, ...]:
        """The role names, for a refusal message."""
        return tuple(role.value for role in self.roles)


@dataclass(frozen=True)
class AccessControl:
    """The policy in force: role to the permissions it grants."""

    policy: Mapping[Role, frozenset[Permission]]

    @classmethod
    def built_in(cls) -> AccessControl:
        """The roles this build ships with."""
        return cls(dict(ROLE_PERMISSIONS))

    @classmethod
    def from_file(cls, path: str | Path) -> AccessControl:
        """Read a policy file: ``{"roles": {"admin": ["dataset.read", ...]}}``."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        roles = raw.get("roles") if isinstance(raw, dict) else None
        if not isinstance(roles, dict) or not roles:
            raise ValueError('ملف الصلاحيات لازم يكون فيه "roles" غير فاضي')
        known = {permission.value for permission in Permission}
        policy: dict[Role, frozenset[Permission]] = {}
        for name, granted in roles.items():
            try:
                role = Role(str(name))
            except ValueError as error:
                raise ValueError(f"دور مش معروف: {name}") from error
            if not isinstance(granted, list):
                raise TypeError(f"صلاحيات الدور {name} لازم تكون قائمة")
            for item in granted:
                if item not in known:
                    raise ValueError(f"صلاحية مش معروفة في الدور {name}: {item}")
            policy[role] = frozenset(Permission(item) for item in granted)
        return cls(policy)

    def permissions_of(self, principal: Principal) -> frozenset[Permission]:
        """Everything this person may do, across every role they hold."""
        granted: set[Permission] = set()
        for role in principal.roles:
            granted |= self.policy.get(role, frozenset())
        return frozenset(granted)

    def allows(self, principal: Principal, permission: Permission) -> bool:
        """Whether this person may do this one thing."""
        return permission in self.permissions_of(principal)

    def require(self, principal: Principal, permission: Permission) -> None:
        """Raise :class:`AccessDeniedError` unless the person may do this thing."""
        if not self.allows(principal, permission):
            raise AccessDeniedError(principal.user_id, permission, principal.role_names())

    def to_dict(self) -> dict[str, Any]:
        """The policy as plain data, roles in a stable order."""
        return {
            "roles": {
                role.value: sorted(item.value for item in self.policy[role])
                for role in sorted(self.policy, key=lambda role: role.value)
            }
        }
