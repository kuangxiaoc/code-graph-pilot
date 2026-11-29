import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from codegraph_agent.model_proxy import ModelProxyServer


class UpstreamHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        body = self.rfile.read(length)
        UpstreamHandler.requests.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "body": json.loads(body),
            }
        )
        response = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def log_message(self, format: str, *args) -> None:
        return


def test_proxy_injects_real_key_and_accepts_only_local_token() -> None:
    UpstreamHandler.requests.clear()
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), UpstreamHandler)
    upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    upstream_thread.start()

    proxy = ModelProxyServer(
        upstream_base_url=f"http://127.0.0.1:{upstream.server_port}/v1",
        upstream_api_key="upstream-test-key",
        local_token="".join(("token", "-for-tests")),
    )
    proxy.start()
    try:
        response = httpx.post(
            proxy.url + "/chat/completions",
            headers={"Authorization": "Bearer token-for-tests"},
            json={"model": "qwen3.7-flash-2026-07-15", "messages": []},
            timeout=5,
        )
        rejected = httpx.post(
            proxy.url + "/chat/completions",
            headers={"Authorization": "Bearer wrong"},
            json={"model": "qwen3.7-flash-2026-07-15", "messages": []},
            timeout=5,
        )
    finally:
        proxy.stop()
        upstream.shutdown()
        upstream.server_close()
        upstream_thread.join(timeout=5)

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert rejected.status_code == 401
    assert len(UpstreamHandler.requests) == 1
    assert UpstreamHandler.requests[0]["authorization"] == (
        "Bearer upstream-test-key"
    )
    assert UpstreamHandler.requests[0]["path"] == "/v1/chat/completions"
