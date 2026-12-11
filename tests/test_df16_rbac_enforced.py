# ruff: noqa: S310 - every URL here is http://127.0.0.1, built by the fixture
"""DF-16: the roles were defined and never enforced. Now the boundary refuses.

الحالة اللي كانت: `omni/security/rbac.py` فيه الأدوار والصلاحيات، ومفيش أي موديول
برة `omni/security/` بيستورده. الحاجة الوحيدة اللي كانت بتتحرس هي الـscope في
`omni/service/auth.py` — «قراية ولا كتابة» — ومش «مين». يعني أي توكن بيقرا كان
أي حد بيقرا.

الاختبارات دي بتقفل التلات حالات اللي الرفض فيها لازم:
``role=None``، دور مش معروف، ودور أقل بيطلب حاجة أعلى.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from omni.security.rbac import (
    ROLE_PERMISSIONS,
    AccessControl,
    AccessDeniedError,
    Permission,
    Principal,
    Role,
)
from omni.service.auth import TokenStore, issue
from omni.service.server import Service, make_server


def _post(base: str, route: str, token: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    request = Request(
        f"{base}{route}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=5) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


@pytest.fixture
def server_for(tmp_path: Path) -> Iterator[Any]:
    """Start a server holding whatever tokens the test builds."""
    (tmp_path / "rows.csv").write_text("day,amount\n2026-01-01,10\n", encoding="utf-8")
    started: list[Any] = []

    def _start(tokens: tuple[Any, ...]) -> str:
        server = make_server(Service(TokenStore(tokens), tmp_path))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield _start
    for server in started:
        server.shutdown()
        server.server_close()


def test_df16_a_token_with_no_roles_is_refused(server_for: Any) -> None:
    """``roles=()`` — يعني ``None`` وقت القراءة — مش دور عالي، هو ولا صلاحية."""
    plain, token = issue("nobody", frozenset({"read", "write"}))
    assert token.roles == ()
    base = server_for((token,))
    status, answer = _post(base, "/v1/profile", plain, {"path": "rows.csv"})
    assert status == 403, answer
    status, answer = _post(
        base, "/v1/chart", plain, {"path": "rows.csv", "x": "day", "y": "amount"}
    )
    assert status == 403, answer


def test_df16_an_unknown_role_grants_nothing() -> None:
    """اسم دور مش موجود في البناء ده بيتشال، مش بيترفع ولا بيكسر القراءة."""
    principal = Principal.from_names("u1", ("accountant", "", None, 42))
    assert principal.roles == ()
    policy = AccessControl.built_in()
    for permission in Permission:
        assert policy.allows(principal, permission) is False


def test_df16_a_viewer_cannot_do_what_a_writer_does(server_for: Any) -> None:
    """دور أقل بيطلب حاجة أعلى: الـscope بيسمح، والدور بيرفض."""
    plain, token = issue("viewer", frozenset({"read", "write"}), roles=(Role.VIEWER,))
    base = server_for((token,))
    status, answer = _post(base, "/v1/profile", plain, {"path": "rows.csv"})
    assert status == 200, answer
    status, answer = _post(
        base, "/v1/chart", plain, {"path": "rows.csv", "x": "day", "y": "amount"}
    )
    assert status == 403, answer
    assert Permission.DATASET_WRITE.value in answer["error"]


def test_df16_an_analyst_may_chart_and_read(server_for: Any) -> None:
    """الدور اللي بيسمح فعلاً بيعدي — البوابة بترفض اللي مش مسموح، مش الكل."""
    plain, token = issue("analyst", frozenset({"read", "write"}), roles=(Role.ANALYST,))
    base = server_for((token,))
    assert _post(base, "/v1/profile", plain, {"path": "rows.csv"})[0] == 200
    chart = {"path": "rows.csv", "x": "day", "y": "amount"}
    assert _post(base, "/v1/chart", plain, chart)[0] == 200


def test_df16_the_refusal_says_who_and_what() -> None:
    """الرفض بيقول مين وطلب إيه وأدواره إيه — رسالة قابلة للتصرف مش «ممنوع»."""
    policy = AccessControl.built_in()
    with pytest.raises(AccessDeniedError) as caught:
        policy.require(Principal.from_names("منى", ("viewer",)), Permission.REPORT_APPROVE)
    assert "منى" in caught.value.message
    assert Permission.REPORT_APPROVE.value in caught.value.message
    assert "viewer" in caught.value.message


def test_df16_every_built_in_role_still_grants_what_it_declared() -> None:
    """البوابة الجديدة مش غيّرت جدول الصلاحيات: كل دور بيفضل على اللي اتعرّف له."""
    policy = AccessControl.built_in()
    for role, granted in ROLE_PERMISSIONS.items():
        principal = Principal(user_id="u", roles=(role,))
        for permission in Permission:
            expected = permission in granted
            assert policy.allows(principal, permission) is expected, (role, permission)
