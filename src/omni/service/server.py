"""A small HTTP service over the Python API, bound to this machine by default.

Standard library only, so a Windows build freezes nothing extra. The server
listens on 127.0.0.1 unless a caller names another host, and every path a
request names is resolved inside one folder the operator chose: a service that
reads any path the client writes is a file-disclosure hole with a JSON wrapper.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from omni.api import API_VERSION, load_table, preview_file, profile_table, render_chart
from omni.commercial import active
from omni.licensing.gate import FeatureNotLicensedError
from omni.licensing.models import Feature
from omni.security.rbac import AccessDeniedError, Permission
from omni.service.auth import AuthError, TokenStore

#: The largest request body the service reads.
MAX_BODY_BYTES = 1_000_000


class Service:
    """What the endpoints may touch: one folder, and the token store."""

    def __init__(self, store: TokenStore, root: Path) -> None:
        """Hold the tokens and the only folder a request may name a file in."""
        self.store = store
        self.root = Path(root).resolve()

    def resolve(self, raw: str) -> Path:
        """A path inside the root, or a refusal; a traversal is not a path."""
        candidate = (self.root / raw).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise AuthError("path is outside the folder this service serves", status=400)
        return candidate

    def profile(self, body: dict[str, Any]) -> dict[str, Any]:
        """Profile one file."""
        active.guard(Feature.SERVICE)
        table = load_table(self.resolve(str(body.get("path", ""))))
        return {"sha256": table.sha256, "profile": profile_table(table).to_dict()}

    def preview(self, body: dict[str, Any]) -> dict[str, Any]:
        """Say what an import of one file would create."""
        active.guard(Feature.SERVICE)
        return preview_file(self.resolve(str(body.get("path", "")))).as_dict()

    def chart(self, body: dict[str, Any]) -> dict[str, Any]:
        """Draw a chart into the served folder."""
        active.guard(Feature.SERVICE)
        table = load_table(self.resolve(str(body.get("path", ""))))
        out = self.resolve(str(body.get("out", "chart.png")))
        spec = render_chart(
            table,
            x=str(body["x"]),
            y=str(body["y"]),
            out=out,
            mark=str(body.get("mark", "bar")),
        )
        return {
            "wrote": str(out),
            "chart_id": spec.chart_id,
            "dataset_hash": spec.data.dataset_hash,
        }


def _handler(service: Service) -> type[BaseHTTPRequestHandler]:
    """The request handler for one service instance."""

    class Handler(BaseHTTPRequestHandler):
        """One request, one JSON answer."""

        server_version = "OmniAnalyzerService/1"

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY_BYTES:
                raise AuthError("request body is too large", status=413)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                parsed = json.loads(raw or b"{}")
            except json.JSONDecodeError as error:
                raise AuthError(f"body is not JSON: {error}", status=400) from error
            if not isinstance(parsed, dict):
                raise AuthError("body must be a JSON object", status=400)
            return parsed

        def do_GET(self) -> None:
            """Health needs no token."""
            if urlsplit(self.path).path == "/v1/health":
                self._send(200, {"ok": True, "api_version": API_VERSION})
                return
            self._send(404, {"error": "no such endpoint"})

        def do_POST(self) -> None:
            """One authenticated call: preview, profile or chart."""
            route = urlsplit(self.path).path
            header = self.headers.get("Authorization")
            try:
                if route == "/v1/profile":
                    service.store.require(header, "read")
                    service.store.require_permission(header, Permission.DATASET_READ)
                    self._send(200, service.profile(self._read_body()))
                elif route == "/v1/preview":
                    service.store.require(header, "read")
                    service.store.require_permission(header, Permission.DATASET_READ)
                    self._send(200, service.preview(self._read_body()))
                elif route == "/v1/chart":
                    service.store.require(header, "write")
                    service.store.require_permission(header, Permission.DATASET_WRITE)
                    self._send(200, service.chart(self._read_body()))
                else:
                    self._send(404, {"error": "no such endpoint"})
            except AuthError as error:
                self._send(error.status, {"error": error.reason})
            except AccessDeniedError as error:
                self._send(403, {"error": error.message})
            except FeatureNotLicensedError as error:
                self._send(403, {"error": error.message})
            except (KeyError, ValueError, OSError) as error:
                self._send(400, {"error": f"{type(error).__name__}: {error}"})

    return Handler


def make_server(service: Service, *, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """A server for ``service``; port 0 picks a free one."""
    return ThreadingHTTPServer((host, port), _handler(service))
