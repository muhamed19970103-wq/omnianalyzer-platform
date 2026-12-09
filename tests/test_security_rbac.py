"""Roles grant named permissions, and a refusal says which one is missing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from omni.security import (
    ROLE_PERMISSIONS,
    AccessControl,
    AccessDeniedError,
    Permission,
    Principal,
    Role,
)


def test_a_viewer_cannot_write_or_approve() -> None:
    """The narrowest role reads and nothing else."""
    policy = AccessControl.built_in()
    viewer = Principal("منى", (Role.VIEWER,))
    assert policy.allows(viewer, Permission.DATASET_READ)
    assert not policy.allows(viewer, Permission.DATASET_WRITE)
    with pytest.raises(AccessDeniedError) as refusal:
        policy.require(viewer, Permission.DATASET_WRITE)
    assert refusal.value.code == "OMNI-SEC-001"
    assert "dataset.write" in str(refusal.value)
    assert "viewer" in str(refusal.value)


def test_an_analyst_builds_reports_but_cannot_approve_them() -> None:
    """The person who does the work is not the person who signs it off."""
    policy = AccessControl.built_in()
    analyst = Principal("أحمد", (Role.ANALYST,))
    assert policy.allows(analyst, Permission.REPORT_BUILD)
    assert not policy.allows(analyst, Permission.REPORT_APPROVE)
    assert not policy.allows(analyst, Permission.AUDIT_READ)


def test_a_reviewer_approves_and_reads_the_trail() -> None:
    """Approval and the audit trail belong together."""
    policy = AccessControl.built_in()
    reviewer = Principal("هدى", (Role.REVIEWER,))
    assert policy.allows(reviewer, Permission.REPORT_APPROVE)
    assert policy.allows(reviewer, Permission.AUDIT_READ)
    assert not policy.allows(reviewer, Permission.USER_MANAGE)


def test_an_admin_holds_every_permission() -> None:
    """Admin is every permission in the enum, not a hand-written list that drifts."""
    policy = AccessControl.built_in()
    admin = Principal("محمد", (Role.ADMIN,))
    assert policy.permissions_of(admin) == frozenset(Permission)
    assert ROLE_PERMISSIONS[Role.ADMIN] == frozenset(Permission)


def test_two_roles_give_the_union_and_no_roles_give_nothing() -> None:
    """Roles add up; an empty principal may do nothing at all."""
    policy = AccessControl.built_in()
    both = Principal("سارة", (Role.VIEWER, Role.ANALYST))
    assert policy.allows(both, Permission.DATASET_WRITE)
    assert policy.allows(both, Permission.DATASET_READ)
    nobody = Principal("زائر")
    assert policy.permissions_of(nobody) == frozenset()
    with pytest.raises(AccessDeniedError, match="بدون دور"):
        policy.require(nobody, Permission.DATASET_READ)


def test_a_principal_without_a_name_is_refused() -> None:
    """An unnamed principal is a bug in the caller, not a permission question."""
    with pytest.raises(ValueError, match="اسم"):
        Principal("   ")


def test_a_policy_file_can_replace_the_built_in_roles(tmp_path: Path) -> None:
    """A customer's own role list is read, and round-trips through to_dict."""
    path = tmp_path / "roles.json"
    path.write_text(
        json.dumps(
            {
                "roles": {
                    "admin": ["dataset.read", "dataset.write", "user.manage"],
                    "reviewer": ["audit.read"],
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    policy = AccessControl.from_file(path)
    assert policy.allows(Principal("س", (Role.ADMIN,)), Permission.USER_MANAGE)
    assert not policy.allows(Principal("س", (Role.ADMIN,)), Permission.REPORT_APPROVE)
    assert policy.allows(Principal("س", (Role.REVIEWER,)), Permission.AUDIT_READ)
    assert not policy.allows(Principal("س", (Role.VIEWER,)), Permission.DATASET_READ)
    assert policy.to_dict()["roles"]["admin"] == ["dataset.read", "dataset.write", "user.manage"]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({}, "roles"),
        ({"roles": {}}, "roles"),
        ({"roles": {"wizard": ["dataset.read"]}}, "دور مش معروف"),
        ({"roles": {"admin": ["dataset.everything"]}}, "صلاحية مش معروفة"),
        ({"roles": {"admin": "dataset.read"}}, "قائمة"),
    ],
)
def test_a_broken_policy_file_is_refused_by_name(
    tmp_path: Path, payload: dict[str, object], message: str
) -> None:
    """A typo must not quietly grant nothing and look like a working policy."""
    path = tmp_path / "roles.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises((TypeError, ValueError), match=message):
        AccessControl.from_file(path)
