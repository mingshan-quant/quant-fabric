"""Per-process, fail-closed egress for one tool-free Hermes governance request."""

import contextvars
import hashlib
import json
import sys
import socket
import ssl
import threading
from pathlib import Path


class BudgetGuard:
    def __init__(self, directory, marker, maximum=1):
        self.directory = Path(directory)
        self.marker = marker
        self.maximum = maximum
        self.sent = 0
        self.lock = threading.Lock()
        self.in_send = contextvars.ContextVar("qualified_provider_send", default=False)

    def reserve(self, request):
        if request.method != "POST" or request.url.host != "api.deepseek.com":
            raise RuntimeError("Unqualified outbound route")
        if request.url.scheme != "https" or request.url.path not in (
            "/chat/completions", "/v1/chat/completions"
        ):
            raise RuntimeError("Unqualified outbound endpoint")
        body = request.read()
        if len(body) > 131072:
            raise RuntimeError("Input body exceeds bounded material contract")
        value = json.loads(body)
        if value.get("model") != "deepseek-flash" or value.get("tools"):
            raise RuntimeError("Unqualified model/tool identity")
        limit = value.get("max_tokens", value.get("max_completion_tokens"))
        if type(limit) is not int or not 1 <= limit <= 8192:
            raise RuntimeError("Output token ceiling missing or exceeded")
        messages = value.get("messages", [])
        if self.marker not in json.dumps(messages, ensure_ascii=False):
            raise RuntimeError("Auxiliary/unbound generation is not authorized")
        with self.lock:
            if self.sent >= self.maximum:
                raise RuntimeError("Actual outbound request budget exhausted; no retry")
            self.sent += 1
            row = {
                "sequence": self.sent,
                "endpoint": request.url.path,
                "model": value["model"],
                "request_body_bytes": len(body),
                "request_body_sha256": hashlib.sha256(body).hexdigest(),
                "max_output_tokens": limit,
                "conservative_peak_cny_ceiling": 2.07,
                "credentials_logged": False,
            }
            with (self.directory / "outbound.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")

    def install(self):
        import httpx

        original_sync = httpx.Client._send_single_request
        original_async = httpx.AsyncClient._send_single_request
        guard = self

        def send(client, request):
            # HTTPX 0.28.1 calls this after request hooks, once per transport
            # request, including redirect/auth follow-ups. Recheck final bytes.
            transport = client._transport_for_url(request.url)
            if not isinstance(transport, httpx.HTTPTransport):
                raise RuntimeError("Unqualified transport in native execution")
            guard.reserve(request)
            token = guard.in_send.set(True)
            try:
                return original_sync(client, request)
            finally:
                guard.in_send.reset(token)

        async def send_async(client, request):
            # This installed runtime's primary is synchronous. Fail closed for
            # auxiliary async generations rather than miss their body identity.
            raise RuntimeError("Async auxiliary egress is not authorized")

        def network_audit(event, arguments):
            if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo"}:
                if not guard.in_send.get():
                    raise RuntimeError("Egress outside budgeted SDK send is blocked")

        def require_send(method):
            def wrapped(instance, *args, **kwargs):
                if not guard.in_send.get():
                    raise RuntimeError("Socket write outside qualified transport is blocked")
                return method(instance, *args, **kwargs)
            return wrapped

        for cls, names in [
            (socket.socket, ["send", "sendall", "sendto", "sendmsg"]),
            (ssl.SSLSocket, ["send", "sendall", "write"]),
        ]:
            for name in names:
                if hasattr(cls, name):
                    setattr(cls, name, require_send(getattr(cls, name)))
        httpx.Client._send_single_request = send
        httpx.AsyncClient._send_single_request = send_async
        sys.addaudithook(network_audit)
        return original_async
