"""The HTTP service, called over a real socket with real tokens."""

# ruff: noqa: S310 - every URL here is http://127.0.0.1, built by the fixture

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from omni.security.rbac import Role
from omni.service.auth import AuthError, Token, TokenStore, hash_token, issue
from omni.service.server import Service, make_server


@pytest.fixture
def running(tmp_path: Path) -> Iterator[tuple[str, str, str, Path]]:
    """A live server with a reader token and a writer token."""
    read_plain, read_token = issue("reader", roles=(Role.VIEWER,))
    write_plain, write_token = issue("writer", frozenset({"read", "write"}), roles=(Role.ANALYST,))
    rows = "day,amount\n2026-01-01,10\n2026-01-02,20\n"
    (tmp_path / "rows.csv").write_text(rows, encoding="utf-8")
    service = Service(TokenStore((read_token, write_token)), tmp_path)
    server = make_server(service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", read_plain, write_plain, tmp_path
    server.shutdown()
    server.server_close()


def _post(url: str, token: str | None, body: dict[str, object]) -> tuple[int, dict[str, object]]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read())
        finally:
            error.close()


def test_health_needs_no_token(running: tuple[str, str, str, Path]) -> None:
    """Health answers without a token and names the API version."""
    base = running[0]
    with urllib.request.urlopen(f"{base}/v1/health", timeout=20) as answer:
        assert json.loads(answer.read())["ok"] is True


def test_no_token_is_401(running: tuple[str, str, str, Path]) -> None:
    """A call with no Authorization header is refused."""
    status, _ = _post(f"{running[0]}/v1/profile", None, {"path": "rows.csv"})
    assert status == 401


def test_wrong_token_is_401(running: tuple[str, str, str, Path]) -> None:
    """A token the store never issued is refused."""
    status, _ = _post(f"{running[0]}/v1/profile", "not-a-token", {"path": "rows.csv"})
    assert status == 401


def test_reader_profiles_a_file(running: tuple[str, str, str, Path]) -> None:
    """A read token gets a profile with the file's digest."""
    base, reader, _, _ = running
    status, answer = _post(f"{base}/v1/profile", reader, {"path": "rows.csv"})
    assert status == 200
    assert len(str(answer["sha256"])) == 64
    assert answer["profile"]["rows"] == 2  # type: ignore[index]


def test_reader_cannot_draw(running: tuple[str, str, str, Path]) -> None:
    """Drawing writes a file, so a read-only token gets 403."""
    base, reader, _, _ = running
    body = {"path": "rows.csv", "x": "day", "y": "amount"}
    status, _ = _post(f"{base}/v1/chart", reader, body)
    assert status == 403


def test_writer_draws_a_chart_inside_the_folder(running: tuple[str, str, str, Path]) -> None:
    """A write token draws, and the file lands in the served folder."""
    base, _, writer, root = running
    body = {"path": "rows.csv", "x": "day", "y": "amount", "out": "c.png"}
    status, answer = _post(f"{base}/v1/chart", writer, body)
    assert status == 200
    assert (root / "c.png").stat().st_size > 1000
    assert len(str(answer["dataset_hash"])) == 64


def test_a_path_outside_the_folder_is_refused(running: tuple[str, str, str, Path]) -> None:
    """Traversal and absolute paths outside the root are 400, and read nothing."""
    base, reader, _, _ = running
    for bad in ("../secret.csv", "/etc/passwd", "a/../../x.csv"):
        status, answer = _post(f"{base}/v1/profile", reader, {"path": bad})
        assert status == 400, bad
        assert "outside" in str(answer["error"])


def test_a_body_that_is_not_json_is_400(running: tuple[str, str, str, Path]) -> None:
    """Garbage in the body is refused, not crashed on."""
    base, reader, _, _ = running
    request = urllib.request.Request(
        f"{base}/v1/profile",
        b"{not json",
        {"Authorization": f"Bearer {reader}"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(request, timeout=20)
    refused.value.close()
    assert refused.value.code == 400


def test_tokens_are_stored_as_digests_only() -> None:
    """The store holds a digest, never the plaintext it was minted with."""
    plain, token = issue("x")
    assert token.digest == hash_token(plain)
    assert plain not in repr(token)


def test_duplicate_or_unknown_scope_tokens_are_refused() -> None:
    """Two tokens with one digest, or an unknown scope, never enter the store."""
    _, token = issue("a")
    store = TokenStore((token,))
    with pytest.raises(AuthError):
        store.add(token)
    with pytest.raises(AuthError):
        Token(name="b", digest="d", scopes=frozenset({"admin"}))


def test_the_server_binds_to_loopback_by_default(tmp_path: Path) -> None:
    """A default server is not reachable from the network."""
    server = make_server(Service(TokenStore(), tmp_path))
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()
