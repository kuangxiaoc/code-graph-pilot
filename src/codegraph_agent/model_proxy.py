from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class _ProxyHandler(BaseHTTPRequestHandler):
    server: "_ProxyHTTPServer"

    def do_GET(self) -> None:
        if self.path == "/healthz":
            self._respond(200, b'{"status":"ok"}', "application/json")
            return
        self._respond(404, b'{"error":"not found"}', "application/json")

    def do_POST(self) -> None:
        if self.path != "/v1/chat/completions":
            self._respond(404, b'{"error":"not found"}', "application/json")
            return
        expected = f"Bearer {self.server.local_token}"
        if self.headers.get("Authorization") != expected:
            self._respond(401, b'{"error":"unauthorized"}', "application/json")
            return

        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        request = Request(
            self.server.upstream_base_url.rstrip("/") + "/chat/completions",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.server.upstream_api_key}",
                "Content-Type": self.headers.get(
                    "Content-Type", "application/json"
                ),
                "Accept": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=self.server.upstream_timeout) as response:
                payload = response.read()
                self._respond(
                    response.status,
                    payload,
                    response.headers.get("Content-Type", "application/json"),
                )
        except HTTPError as exc:
            self._respond(
                exc.code,
                exc.read(),
                exc.headers.get("Content-Type", "application/json"),
            )
        except (URLError, TimeoutError, OSError) as exc:
            payload = json.dumps(
                {"error": f"upstream unavailable: {type(exc).__name__}"}
            ).encode()
            self._respond(502, payload, "application/json")

    def _respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        return


class _ProxyHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        upstream_base_url: str,
        upstream_api_key: str,
        local_token: str,
        upstream_timeout: float,
    ) -> None:
        self.upstream_base_url = upstream_base_url
        self.upstream_api_key = upstream_api_key
        self.local_token = str(local_token)
        self.upstream_timeout = upstream_timeout
        super().__init__(address, _ProxyHandler)


class ModelProxyServer:
    def __init__(
        self,
        *,
        upstream_base_url: str,
        upstream_api_key: str,
        local_token: str,
        host: str = "127.0.0.1",
        port: int = 0,
        upstream_timeout: float = 180,
    ) -> None:
        self._server = _ProxyHTTPServer(
            (host, port),
            upstream_base_url=upstream_base_url,
            upstream_api_key=upstream_api_key,
            local_token=str(local_token),
            upstream_timeout=upstream_timeout,
        )
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="codegraph-model-proxy",
            daemon=True,
        )

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
