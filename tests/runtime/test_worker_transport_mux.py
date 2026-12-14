"""Worker transport mux: first byte picks the backend, half-close keeps the reply (#1220 first screen).

Loopback only. The module had no test; these pin the routing rule and the
half-close behaviour the comment in handle_client relies on.
"""
import asyncio
import importlib.util
import logging
import unittest
from pathlib import Path


def _load():
    here = Path(__file__).resolve()
    for root in here.parents:
        for rel in ("qf/runtime/api/worker_transport_mux.py", "runtime/api/worker_transport_mux.py"):
            if (root / rel).is_file():
                spec = importlib.util.spec_from_file_location("worker_transport_mux_under_test", root / rel)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
    raise FileNotFoundError("worker_transport_mux.py")


M = _load()


class Routing(unittest.TestCase):
    def test_tls_record_and_sslv2_hello_go_to_tls(self):
        self.assertEqual(M.backend_for(b"\x16\x03\x01"), M.TLS_BACKEND)
        self.assertEqual(M.backend_for(b"\x80"), M.TLS_BACKEND)

    def test_plaintext_goes_to_http(self):
        for first in (b"G", b"P", b"\x00", b"\x17"):
            self.assertEqual(M.backend_for(first), M.HTTP_BACKEND)

    def test_bounded_address(self):
        self.assertEqual(M.bounded_address(("127.0.0.1", 80)), ("127.0.0.1", 80))
        self.assertEqual(M.bounded_address(("::1", 80, 0, 0)), ("::1", 80))
        for bad in (None, ("host.example", 80), ("127.0.0.1", 70000), ("127.0.0.1",), ["127.0.0.1", 80]):
            self.assertIsNone(M.bounded_address(bad))

    def test_safe_error_keeps_only_code_and_small_errno(self):
        self.assertEqual(M.safe_error(TimeoutError()), ("timeout", None))
        self.assertEqual(M.safe_error(ConnectionResetError(104, "x")), ("connection_error", 104))
        self.assertEqual(M.safe_error(OSError(99999, "x")), ("os_error", None))
        self.assertEqual(M.safe_error(ValueError("secret")), ("internal_error", None))


class EndToEnd(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        logging.getLogger("worker-transport-mux").setLevel(logging.CRITICAL)
        self.seen = {"http": [], "tls": []}
        self.servers = []

        def backend(tag):
            async def handle(reader, writer):
                data = await reader.read()  # until the mux forwards the client's half-close
                self.seen[tag].append(data)
                writer.write(tag.encode() + b":" + data)
                await writer.drain()
                writer.close()
                await writer.wait_closed()
            return handle

        ports = {}
        for tag in ("http", "tls"):
            server = await asyncio.start_server(backend(tag), "127.0.0.1", 0)
            self.servers.append(server)
            ports[tag] = server.sockets[0].getsockname()[1]
        self.saved = (M.HTTP_BACKEND, M.TLS_BACKEND, M.HALF_CLOSE_IDLE_SECONDS)
        M.HTTP_BACKEND, M.TLS_BACKEND = ("127.0.0.1", ports["http"]), ("127.0.0.1", ports["tls"])
        M.HALF_CLOSE_IDLE_SECONDS = 2.0  # a broken half-close fails in seconds, not a minute
        self.mux = await asyncio.start_server(M.handle_client, "127.0.0.1", 0)
        self.servers.append(self.mux)
        self.port = self.mux.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        M.HTTP_BACKEND, M.TLS_BACKEND, M.HALF_CLOSE_IDLE_SECONDS = self.saved
        for server in self.servers:
            server.close()
            if hasattr(server, "abort_clients"):
                server.abort_clients()
            await asyncio.wait_for(server.wait_closed(), 5)

    async def exchange(self, payload):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write(payload)
        await writer.drain()
        writer.write_eof()
        reply = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        await writer.wait_closed()
        return reply

    async def test_plaintext_reaches_http_backend_and_reply_survives_half_close(self):
        body = b"GET /bootstrap HTTP/1.1\r\nHost: x\r\n\r\n" + b"a" * 200000
        self.assertEqual(await self.exchange(body), b"http:" + body)
        self.assertEqual(self.seen, {"http": [body], "tls": []})

    async def test_tls_first_byte_reaches_tls_backend_with_first_byte_intact(self):
        hello = b"\x16\x03\x01\x00\x05hello"
        self.assertEqual(await self.exchange(hello), b"tls:" + hello)
        self.assertEqual(self.seen, {"http": [], "tls": [hello]})

    async def test_closed_before_first_byte_opens_no_backend(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        writer.write_eof()
        self.assertEqual(await asyncio.wait_for(reader.read(), 5), b"")
        writer.close()
        await writer.wait_closed()
        await asyncio.sleep(0.05)
        self.assertEqual(self.seen, {"http": [], "tls": []})


if __name__ == "__main__":
    unittest.main()
