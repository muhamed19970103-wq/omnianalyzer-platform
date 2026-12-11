"""Shared fixtures for the commercial packaging tests: keys, archives, a real server.

The update path is only worth testing against a server that behaves like one, so
these tests start a real HTTP server on a loopback port and download over the
network stack - the same code path a customer's machine uses. The server records
the ``Range`` header of every request, which is how a test can prove a resumed
download asked for the rest of the file instead of the whole of it again.
"""

from __future__ import annotations

import hashlib
import threading
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

from omni.commercial.updates import UpdateManifest
from omni.licensing.keys import TrustedKeys, read_public_key
from omni.licensing.mint import generate_keypair
from omni.licensing.models import Edition, LicenceClaims

KEY_ID = "OMNI-TEST"


@dataclass(frozen=True)
class SigningMaterial:
    """A throwaway keypair and the trusted set that knows its public half."""

    private_pem: bytes
    public_pem: bytes
    trusted: TrustedKeys


def signing_material(key_id: str = KEY_ID) -> SigningMaterial:
    """A fresh keypair, trusted under ``key_id``."""
    private_pem, public_pem = generate_keypair()
    trusted = TrustedKeys.of({key_id: read_public_key(public_pem.decode("utf-8"))})
    return SigningMaterial(private_pem=private_pem, public_pem=public_pem, trusted=trusted)


def claims(
    *,
    licence_id: str = "LIC-20261209000000",
    holder: str = "شركة النيل للمقاولات",
    edition: Edition = Edition.PROFESSIONAL,
    issued: date = date(2026, 1, 1),
    expires: date = date(2027, 1, 1),
    extra_features: tuple[str, ...] = (),
) -> LicenceClaims:
    """A licence that is in date for the dates the tests use."""
    return LicenceClaims(
        licence_id=licence_id,
        holder=holder,
        edition=edition,
        issued=issued,
        expires=expires,
        extra_features=extra_features,
    )


def make_archive(path: Path, files: Mapping[str, bytes]) -> Path:
    """Write a zip with the given member names and bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as bundle:
        for name, payload in files.items():
            bundle.writestr(name, payload)
    return path


def make_app_archive(path: Path, version: str = "0.2.0") -> Path:
    """A stand-in for the packaged application folder."""
    return make_archive(
        path,
        {
            "OmniAnalyzer.exe": b"MZ fake executable",
            "version.txt": version.encode("utf-8"),
            "_internal/omni/__init__.py": b"# payload",
        },
    )


def manifest_for(
    archive: Path,
    *,
    version: str = "0.2.0",
    url: str = "https://updates.example.invalid/app.zip",
    min_version: str = "0.1.0",
    notes: str = "إصلاح الطباعة وتحسين الفتح",
    expires: str = "",
) -> UpdateManifest:
    """The manifest that describes ``archive`` exactly as the tests serve it."""
    payload = archive.read_bytes()
    return UpdateManifest(
        version=version,
        url=url,
        sha256=hashlib.sha256(payload).hexdigest(),
        size=len(payload),
        notes_ar=notes,
        released="2026-12-09",
        min_version=min_version,
        file_name=archive.name,
        expires=expires,
    )


@dataclass
class Served:
    """What the test server saw, and where it is."""

    base_url: str
    requests: list[str] = field(default_factory=list)

    def url(self, name: str) -> str:
        """The URL of one served file."""
        return f"{self.base_url}/{name}"


class _Handler(BaseHTTPRequestHandler):
    """Serves the fixture's files, honouring ``Range`` unless told not to."""

    files: ClassVar[Mapping[str, bytes]] = {}
    support_range: ClassVar[bool] = True
    truncate_to: ClassVar[int | None] = None
    log: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        name = self.path.lstrip("/").split("?")[0]
        body = self.files.get(name)
        self.log.append(f"{name}|{self.headers.get('Range', '')}")
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        header = self.headers.get("Range", "")
        start = 0
        if header.startswith("bytes=") and self.support_range:
            start = int(header[len("bytes=") :].split("-")[0])
        chunk = body[start:]
        if self.truncate_to is not None:
            chunk = chunk[: self.truncate_to]
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
        self.send_header("Content-Length", str(len(chunk)))
        self.end_headers()
        self.wfile.write(chunk)

    def log_message(self, *_args: object) -> None:
        """Keep the test output clean; the handler's own log is what matters."""
        return


@contextmanager
def serve(
    files: Mapping[str, bytes],
    *,
    support_range: bool = True,
    truncate_to: int | None = None,
) -> Iterator[Served]:
    """Run a loopback HTTP server for the duration of the block."""
    seen: list[str] = []
    handler = type(
        "FixtureHandler",
        (_Handler,),
        {
            "files": dict(files),
            "support_range": support_range,
            "truncate_to": truncate_to,
            "log": seen,
        },
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[0], server.server_address[1]
    served = Served(base_url=f"http://{host}:{port}", requests=seen)
    try:
        yield served
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
