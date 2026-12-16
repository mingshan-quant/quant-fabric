"""Health-only plain listener postconditions, including spoofed ASGI schemes.

No socket, Uvicorn dependency, production path, engine or credential is used.
"""
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from executor.api_v1 import health_application
from test_read_projection_v1 import http
from test_r55_clean_api_factory import LEGACY_WRITES

RESEARCH_URLS = (
    "/api/research/package", "/api/research/daily_summary", "/api/research/result",
    "/api/research/pairing", "/api/research/feedback/0/64", "/api/research/feedback/ack",
    "/api/research/result_receipt/research-01/" + "a" * 64,
    "/api/research/package_receipt/research-01/" + "a" * 64,
    "/api/research/status", "/api/research/artifacts",
    "/api/research/artifacts/" + "a" * 40 + "/contract_vectors_v1.json",
)
DOCS_URLS = ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")


class HealthOnly(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.output = os.environ.get("QF_HEALTH_ONLY_TEST_EVIDENCE")
        environment = patch.dict(os.environ, {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            # Deliberately invalid: this factory must never read project config.
            "QUANT_FABRIC_ROOT": str(self.root / "uncreated-project"),
        }, clear=True)
        environment.start(); self.addCleanup(environment.stop)

    def evidence(self, name, raw):
        if self.output:
            target = Path(self.output); target.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes(raw)

    def check_health(self, body):
        value = json.loads(body)
        self.assertEqual(set(value), {"status", "service", "version", "time", "uptime_seconds"})
        self.assertEqual(value["status"], "ok")
        self.assertEqual(value["service"], "cloud-hub-api")
        self.assertEqual(value["version"], "1.0.0")
        self.assertEqual(datetime.fromisoformat(value["time"].replace("Z", "+00:00")).utcoffset(),
                         timezone.utc.utcoffset(None))
        self.assertGreaterEqual(value["uptime_seconds"], 0)
        self.assertLess(len(body), 4096)

    def test_health_needs_no_enablement_config_intake_or_legacy_startup(self):
        with patch("executor.api_config_v1.project_root", side_effect=AssertionError("PROJECT_ROOT_CALLED")), \
             patch("executor.api_v1.attach", side_effect=AssertionError("ATTACH_CALLED")), \
             patch("executor.api_v1.Intake", side_effect=AssertionError("INTAKE_CALLED")):
            app = health_application()
            async def check():
                async with app.router.lifespan_context(app):
                    for scheme in ("http", "https"):
                        code, raw, _ = await http(app, "/health", scheme=scheme,
                            extra_headers=((b"x-forwarded-proto", b"https"),
                                           (b"authorization", b"Bearer TEST_ONLY")))
                        self.assertEqual(code, 200); self.check_health(raw)
            asyncio.run(check())
        self.assertEqual([(r.path, r.methods) for r in app.routes], [("/health", {"GET"})])
        self.assertEqual(app.router.on_startup, [])
        self.assertEqual(app.router.on_shutdown, [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_spoofed_https_and_bearer_cannot_restore_any_write_read_or_docs_route(self):
        app = health_application()
        counts = {"legacy_post": 0, "research": 0, "docs": 0, "health": 0}
        headers = (
            (), ((b"x-forwarded-proto", b"https"),),
            ((b"authorization", b"Bearer TEST_ONLY"),),
            ((b"x-forwarded-proto", b"https"),
             (b"authorization", b"Bearer TEST_ONLY")),
        )
        async def check():
            async with app.router.lifespan_context(app):
                for scheme in ("http", "https"):
                    for extra in headers:
                        with self.subTest(scheme=scheme, headers=extra):
                            code, raw, _ = await http(app, "/health", scheme=scheme, extra_headers=extra)
                            self.assertEqual(code, 200); self.check_health(raw); counts["health"] += 1
                            for path in LEGACY_WRITES:
                                code, _, _ = await http(app, path, scheme=scheme, raw=b"{}", method="POST", extra_headers=extra)
                                self.assertEqual(code, 404, path); counts["legacy_post"] += 1
                            for path in RESEARCH_URLS:
                                for method in ("GET", "POST"):
                                    code, _, _ = await http(app, path, scheme=scheme, raw=b"{}" if method == "POST" else b"",
                                        method=method, extra_headers=extra)
                                    self.assertEqual(code, 404, (path, method)); counts["research"] += 1
                            for path in DOCS_URLS:
                                code, _, _ = await http(app, path, scheme=scheme, extra_headers=extra)
                                self.assertEqual(code, 404, path); counts["docs"] += 1
        asyncio.run(check())
        self.assertEqual(counts, dict(legacy_post=88, research=176, docs=32, health=8))
        self.assertEqual(list(self.root.iterdir()), [])
        self.evidence("route_matrix.json", (json.dumps(dict(
            scope="PRIVATE_ASGI_POSTCONDITIONS_NOT_UVICORN_PROXY_REPRODUCTION",
            counts=counts, schemes=["http", "https"], forwarded_proto="https",
            all_non_health_routes_404=True, project_files_created=False), sort_keys=True) + "\n").encode())

    def test_fresh_interpreter_import_and_lifespan_never_connect_sqlite_or_create_project(self):
        source = r'''
import asyncio,json,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1]);root=Path(sys.argv[2]);attempts=[]
def audit(event,args):
 if event=='sqlite3.connect':
  attempts.append(str(args[0]));raise RuntimeError('HEALTH_ONLY_SQLITE_CONNECT')
 if event=='import' and args[0]in{'main','qf_current_eligible_api_entry_r8_r2','v8_canonical_kernel'}:
  raise RuntimeError('HEALTH_ONLY_LEGACY_IMPORT:'+args[0])
sys.addaudithook(audit)
from executor.api_v1 import health_application
if list(root.iterdir()):raise RuntimeError('IMPORT_CREATED_PROJECT_FILES')
app=health_application()
async def lifecycle():
 async with app.router.lifespan_context(app):pass
asyncio.run(lifecycle())
if attempts or list(root.iterdir()):raise RuntimeError('HEALTH_FACTORY_IO')
if [(r.path,r.methods)for r in app.routes]!=[('/health',{'GET'})]:raise RuntimeError('HEALTH_ROUTE_SURFACE')
print(json.dumps({'scope':'PRIVATE_FIXTURE_NOT_FIELD_ADOPTION','optimize':sys.flags.optimize,'sqlite_connect_attempts':attempts,'project_paths':[],'lifespan':'PASS','routes':['GET /health']}))
'''
        # -I omits the official image's user site. Reuse only its installed
        # FastAPI location, without running .pth files or honoring PYTHONPATH.
        image_site = Path("/home/ftuser/.local/lib/python3.14/site-packages")
        if Path(sys.modules["fastapi"].__file__).resolve() == image_site / "fastapi/__init__.py":
            source = f"import sys\nsys.path.append({str(image_site)!r})\n" + source
        command = [sys.executable, "-I", "-B"] + (["-O"] if sys.flags.optimize else [])
        result = subprocess.run(command + ["-c", source, str(ROOT), str(self.root)],
            cwd=self.root, env=dict(os.environ), capture_output=True, timeout=20)
        self.evidence("fresh.stdout", result.stdout); self.evidence("fresh.stderr", result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        value = json.loads(result.stdout)
        self.assertEqual(value["sqlite_connect_attempts"], [])
        self.assertEqual(value["project_paths"], [])
        self.assertEqual(value["optimize"], sys.flags.optimize)
        self.assertEqual(value["routes"], ["GET /health"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
