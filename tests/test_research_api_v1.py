"""Actual ASGI requests in memory. No listener, worker credential, or live app."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from fastapi import APIRouter, FastAPI
    from executor.api_v1 import application, attach
except ImportError:
    FastAPI = None


async def request(app, path, raw, *, scheme="https", content_type="application/zip", method="POST"):
    sent = []; delivered = False
    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.disconnect"}
    async def send(message): sent.append(message)
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "scheme": scheme, "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"content-type", content_type.encode())], "client": ("127.0.0.1", 1234),
             "server": ("isolated-test", 443)}
    await app(scope, receive, send)
    status = next(x["status"] for x in sent if x["type"] == "http.response.start")
    body = b"".join(x.get("body", b"") for x in sent if x["type"] == "http.response.body")
    return status, json.loads(body)


@unittest.skipIf(FastAPI is None, "existing FastAPI missing; no install; HTTP tests UNVERIFIED")
class Routes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = FastAPI(); attach(self.app, Path(self.tmp.name).resolve())

    def tearDown(self): self.tmp.cleanup()

    def test_http_and_wrong_content_types_rejected(self):
        self.assertEqual(asyncio.run(request(self.app, "/api/research/package", b"x", scheme="http"))[0], 400)
        self.assertEqual(asyncio.run(request(self.app, "/api/research/package", b"x", content_type="text/plain"))[0], 415)

    def test_stream_body_limit_and_invalid_zip_rejected(self):
        self.assertEqual(asyncio.run(request(self.app, "/api/research/package", b"x" * 2_000_001))[0], 413)
        self.assertEqual(asyncio.run(request(self.app, "/api/research/package", b"x"))[0], 422)

    def test_daily_duplicate_json_and_oversize_rejected(self):
        for raw, code in ((b'{"a":1,"a":2}', 422),
                          (b'{"n":'+b'9'*5000+b'}', 422), (b"x" * 50_001, 413)):
            self.assertEqual(asyncio.run(request(self.app, "/api/research/daily_summary", raw, content_type="application/json"))[0], code)

    def test_no_registration_or_live_endpoint_and_no_duplicate_attachment(self):
        paths = set(self.app.openapi()['paths'])
        self.assertNotIn("/api/research/register", paths)
        self.assertNotIn("/api/research/live", paths)
        with self.assertRaises(RuntimeError): attach(self.app, Path(self.tmp.name).resolve())

    def test_pairing_discovery_shared_vectors_and_closed_default(self):
        from producer.contract_v1 import sha256
        code, value = asyncio.run(request(self.app, "/api/research/pairing", b"", method="GET"))
        self.assertEqual(code, 200)
        source = Path(__file__).resolve().parents[1] / "producer/contract_vectors_v1.json"
        self.assertEqual(value["contract_vectors_sha256"], sha256(source.read_bytes()))
        self.assertEqual(value["contract_vectors"], json.loads(source.read_bytes()))
        from producer.pairing_client_v1 import pairing_description
        for key, expected in pairing_description().items():
            self.assertEqual(value[key], expected)
        cross = source.with_name("cross_contract_vectors_v1.json")
        self.assertEqual(value["cross_contract_vectors"], {
            "file": cross.name, "bytes": cross.stat().st_size,
            "sha256": sha256(cross.read_bytes()), "source_commit": "UNKNOWN"})
        self.assertNotIn("pairing", value["cross_contract_vectors"])
        self.assertFalse(value["pairing_enabled"])
        self.assertEqual(asyncio.run(request(self.app, "/api/research/pairing", b"", scheme="http", method="GET"))[0], 400)
        self.assertEqual(asyncio.run(request(self.app, "/api/research/pairing", b"{}", content_type="application/json"))[0], 422)
        self.assertEqual(asyncio.run(request(self.app, "/api/research/pairing", b"x" * 50001, content_type="application/json"))[0], 413)
        self.assertEqual(asyncio.run(request(self.app, "/api/research/pairing", b"{}", content_type="text/plain"))[0], 415)
        self.assertFalse((Path(self.tmp.name) / "14_ledgers/research_intake_v1/pairing_authority.json").exists())

    def test_pairing_discovery_is_fixed_after_initialization_not_live_disk(self):
        source = Path(__file__).resolve().parents[1] / "producer/cross_contract_vectors_v1.json"
        from producer.contract_v1 import sha256
        original = Path.read_bytes
        def changed(path):
            return b'{"changed":true}' if path == source else original(path)
        with patch.object(Path, "read_bytes", changed):
            code, value = asyncio.run(request(self.app, "/api/research/pairing", b"", method="GET"))
        self.assertEqual(code, 200)
        self.assertEqual(value["cross_contract_vectors"]["sha256"], sha256(original(source)))
        self.assertNotEqual(value["cross_contract_vectors"]["sha256"], sha256(b'{"changed":true}'))

    def test_preexisting_nested_research_path_rejected_and_schema_refreshed(self):
        original=FastAPI(); routes=APIRouter()
        routes.post('/api/research/package')(lambda: {'existing': True})
        original.include_router(routes)
        with self.assertRaises(RuntimeError): attach(original,Path(self.tmp.name).resolve())
        self.assertIn('/api/research/daily_summary',self.app.openapi()['paths'])

    def test_factory_is_explicit_and_reuses_original_application(self):
        with patch.dict('os.environ', {}, clear=True), self.assertRaisesRegex(RuntimeError, 'enablement'):
            application()
        original = FastAPI()
        original.get('/original-health')(lambda: {'preserved': True})
        bare=FastAPI()
        module = SimpleNamespace(app=bare, PROJECT_ROOT=Path(self.tmp.name).resolve())
        wrapper=SimpleNamespace(create_app=lambda: original)
        with patch.dict('os.environ', {'QF_RESEARCH_INTAKE_V1': '1'}), patch.dict(sys.modules, {'main': module,'qf_current_eligible_api_entry_r8_r2':wrapper}):
            self.assertIs(application(), original)
        self.assertNotIn('/api/research/package',bare.openapi()['paths'])
        self.assertIn('/original-health', original.openapi()['paths'])

    def test_observation_initialization_failure_preserves_original_intake(self):
        original = FastAPI()
        original.get('/original-health')(lambda: {'preserved': True})
        with patch.dict('os.environ', {'QF_RESEARCH_READ_V1': '1'}), patch(
                'executor.read_projection_v1.attach_read_routes', side_effect=RuntimeError('fixture unavailable')):
            attach(original, Path(self.tmp.name).resolve())
        self.assertEqual(original.state.research_read_status, 'UNAVAILABLE_CHECK_FIXED_RELEASE')
        self.assertEqual(asyncio.run(request(original, '/original-health', b'', method='GET')),
                         (200, {'preserved': True}))
        self.assertEqual(asyncio.run(request(original, '/api/research/package', b'x'))[0], 422)
        self.assertNotIn('/api/research/status', original.openapi()['paths'])


if __name__ == "__main__": unittest.main()
