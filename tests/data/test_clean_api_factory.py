"""Fresh API lifecycle and signed ASGI composition; private fixtures only."""
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from executor.api_v1 import application
from executor.feedback_v1 import ACK_DOMAIN, Feedback
from executor.intake_v1 import Intake
from executor.read_delivery_v1 import load_policy
from executor.read_projection_v1 import attach_read_routes
from producer.contract_v1 import ContractError, canonical, sha256, sign
from test_read_projection_v1 import http
from test_r55_feedback_delivery import native

ACTOR = "research-01"
LEGACY_WRITES = (
    "/api/node/credential/activate", "/api/node/register", "/api/node/heartbeat",
    "/api/task/claim", "/api/task/result", "/api/evidence/upload",
    "/api/task/deterministic-preengine", "/api/task/D-canonical-inventory",
    "/api/task/D-finite-effect-v2-register", "/api/task/D-finite-effect-v2-readback",
    "/api/task/D-finite-effect-current-mediated-cut",
)


def stamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class CleanFactory(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.evidence_directory = os.environ.get("QF_CLEAN_FACTORY_TEST_EVIDENCE")
        # Existing enablement/root channels only; optional deployment branches
        # are enabled explicitly in the relevant composition test.
        self.env = patch.dict(os.environ, {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "QUANT_FABRIC_ROOT": str(self.root), "QF_RESEARCH_INTAKE_V1": "1",
        }, clear=True)
        self.env.start(); self.addCleanup(self.env.stop)
        self.key = Ed25519PrivateKey.generate()

    def evidence(self, name, raw):
        path = self.evidence_directory
        if path:
            target = Path(path); target.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes(raw)

    def register(self):
        pub = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        with sqlite3.connect(self.root / "14_ledgers/research_intake_v1/intake.sqlite3") as c:
            c.execute("INSERT INTO producers VALUES(?,?,?)", (ACTOR, pub, "SYNTHETIC_ONLY"))

    def get_auth(self, path):
        return canonical(sign(dict(schema_version=1, domain="qf.research.read.v1",
            method="GET", path=path, query="", producer_id=ACTOR,
            generated_at=stamp(), nonce="a" * 32), self.key))

    def call(self, app, path, *, raw=b"", method="GET", authenticated=False,
             extra_headers=()):
        code, body, _ = asyncio.run(http(app, path, raw=raw, method=method,
            envelope=self.get_auth(path) if authenticated else None,
            extra_headers=extra_headers))
        return code, body

    def test_fresh_interpreter_import_factory_lifespan_has_no_legacy_side_effects(self):
        source = r'''
import asyncio,json,os,sqlite3,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1]);root=Path(os.environ['QUANT_FABRIC_ROOT'])
legacy={'main','qf_current_eligible_api_entry_r8_r2','worker_dispatch_gate','producer_attestation','v8_canonical_kernel'}
def audit(event,args):
 if event=='import' and args[0] in legacy:raise RuntimeError('LEGACY_IMPORT_ATTEMPT:'+args[0])
sys.addaudithook(audit)
from executor.api_v1 import application
if list(root.iterdir()):raise RuntimeError('IMPORT_CREATED_PROJECT_FILES')
app=application()
async def lifecycle():
 async with app.router.lifespan_context(app):pass
asyncio.run(lifecycle())
if legacy.intersection(sys.modules):raise RuntimeError('LEGACY_MODULE_LOADED')
paths=sorted(str(p.relative_to(root))for p in root.rglob('*'))
if any(p!='14_ledgers' and not p.startswith('14_ledgers/research_intake_v1')for p in paths):raise RuntimeError('NON_INTAKE_FILES_CREATED')
db=root/'14_ledgers/research_intake_v1/intake.sqlite3'
with sqlite3.connect(db)as c:tables={r[0]for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
if tables.intersection({'commands','commits','outbox','kernel_meta','runs','order_events'}):raise RuntimeError('LEGACY_BUSINESS_TABLES_CREATED')
if app.router.on_startup or app.router.on_shutdown:raise RuntimeError('LEGACY_STARTUP_HOOK_RETAINED')
print(json.dumps({'scope':'PRIVATE_FIXTURE_NOT_FIELD_EVIDENCE','legacy_modules':sorted(legacy.intersection(sys.modules)),'paths':paths,'tables':sorted(tables),'lifespan':'PASS','optimize':sys.flags.optimize}))
'''
        # -I omits the official image's user site. Reuse only its installed
        # FastAPI location, without running .pth files or honoring PYTHONPATH.
        image_site = Path("/home/ftuser/.local/lib/python3.14/site-packages")
        if Path(sys.modules["fastapi"].__file__).resolve() == image_site / "fastapi/__init__.py":
            source = f"import sys\nsys.path.append({str(image_site)!r})\n" + source
        command = [sys.executable, "-I", "-B"] + (["-O"] if sys.flags.optimize else [])
        result = subprocess.run(command + ["-c", source, str(ROOT)],
            cwd=self.root, env=dict(os.environ), capture_output=True, timeout=20)
        self.evidence("fresh.stdout", result.stdout); self.evidence("fresh.stderr", result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        value = json.loads(result.stdout)
        self.assertEqual(value["legacy_modules"], [])
        self.assertEqual(value["lifespan"], "PASS")
        self.assertEqual(value["optimize"], sys.flags.optimize)
        self.assertFalse((self.root / "03_evidence/inbox").exists())

    def test_health_and_all_eleven_legacy_writes_with_bearer_are_absent(self):
        app = application()
        code, raw = self.call(app, "/health")
        self.assertEqual(code, 200)
        value = json.loads(raw)
        self.assertEqual(set(value), {"status", "service", "version", "time", "uptime_seconds"})
        self.assertEqual(value["status"], "ok"); self.assertEqual(value["service"], "cloud-hub-api")
        self.assertEqual(value["version"], "1.0.0")
        self.assertIsNotNone(datetime.fromisoformat(value["time"].replace("Z", "+00:00")).utcoffset())
        self.assertGreaterEqual(value["uptime_seconds"], 0)
        self.assertLess(len(raw), 4096)
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        for path in LEGACY_WRITES:
            with self.subTest(path=path):
                code, _ = self.call(app, path, raw=b"{}", method="POST", extra_headers=(
                    (b"authorization", b"Bearer SYNTHETIC_OLD_TOKEN"), (b"content-type", b"application/json")))
                self.assertEqual(code, 404)
        self.assertEqual(sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*")), before)

    def test_root_rejections_do_not_create_ledger_or_repair_paths(self):
        from executor.api_config_v1 import project_root
        missing = self.root / "missing"
        actual = self.root / "real"; actual.mkdir()
        link = self.root / "alias"; link.symlink_to(actual, target_is_directory=True)
        bad = ("relative-root", str(missing), str(link), str(actual / ".."))
        for value in bad:
            with self.subTest(root=value), patch.dict(os.environ, QUANT_FABRIC_ROOT=value):
                with self.assertRaises(ContractError): application()
        self.assertFalse(missing.exists())
        self.assertFalse((self.root / "14_ledgers").exists())
        self.assertFalse((actual / "14_ledgers").exists())
        self.assertEqual(project_root(), self.root)

    def test_invalid_capacity_pin_refuses_before_intake_initialization(self):
        path = self.root / "09_configs/research_intake_v1/result_capacity_v1.json"
        path.parent.mkdir(parents=True); path.write_bytes(b"{}")
        with patch.dict(os.environ, QF_RESEARCH_RESULT_CAPACITY_SHA256="0" * 64):
            with self.assertRaisesRegex(ContractError, "capacity_release_pin"): application()
        self.assertFalse((self.root / "14_ledgers").exists())

    def test_real_signed_result_is_unique_and_nonce_conflict_or_bad_signature_rejected(self):
        app = application(); self.register()
        result = dict(candidate_sha256="a" * 64, input_sha256="b" * 64,
            evaluation_sha256="c" * 64, result_file_sha256="d" * 64,
            original_decision="TEST", completed_at=stamp(), original_ref="synthetic:insufficient")
        envelope = dict(schema_version=1, kind="RESEARCH_RESULT", producer_id=ACTOR,
            result=result, result_sha256=sha256(canonical(result)), sent_at=stamp(), nonce="synthetic-one")
        raw = canonical(sign(envelope, self.key))
        headers = ((b"content-type", b"application/json"),)
        code, first = self.call(app, "/api/research/result", raw=raw, method="POST", extra_headers=headers)
        self.assertEqual(code, 200)
        code, repeat = self.call(app, "/api/research/result", raw=raw, method="POST", extra_headers=headers)
        self.assertEqual(code, 200)
        first, repeat = json.loads(first), json.loads(repeat)
        self.assertEqual(first["receipt_id"], repeat["receipt_id"])
        self.assertFalse(first["duplicate"]); self.assertTrue(repeat["duplicate"])
        altered = dict(envelope); altered["result"] = dict(result, original_ref="synthetic:changed")
        altered["result_sha256"] = sha256(canonical(altered["result"]))
        for rejected in (canonical(sign(altered, self.key)), canonical(sign(envelope, Ed25519PrivateKey.generate()))):
            self.assertEqual(self.call(app, "/api/research/result", raw=rejected,
                method="POST", extra_headers=headers)[0], 422)
        with sqlite3.connect(self.root / "14_ledgers/research_intake_v1/intake.sqlite3") as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM research_results_v1").fetchone()[0], 1)

    def test_factory_signed_sixty_feedback_pages_ack_and_readonly_routes_compose(self):
        policy = dict(schema_version=1, mode="TEST", live=False, read_owners={ACTOR: [ACTOR]})
        path = self.root / "09_configs/research_executor_v1/feedback_policy_v1.json"
        path.parent.mkdir(parents=True); path.write_bytes(canonical(policy)); path.chmod(0o600)
        capacity = dict(schema_version=1, results=8192, transports=16384, logical_bytes=16000000,
            full_retained_bytes=64000000, physical_bytes=128000000, write_reserve_bytes=4000000, backup_paths=[])
        cap = self.root / "09_configs/research_intake_v1/result_capacity_v1.json"
        cap.parent.mkdir(parents=True); cap.write_bytes(canonical(capacity))
        # Match the existing feedback fixture: change only the expected owner
        # of private local policy files, keeping real parsing/protection/pins.
        with patch.dict(os.environ, QF_RESEARCH_FEEDBACK_V1="1",
                QF_RESEARCH_FEEDBACK_POLICY_SHA256=sha256(path.read_bytes()),
                QF_RESEARCH_RESULT_CAPACITY_SHA256=sha256(cap.read_bytes())), patch(
                "executor.read_delivery_v1.load_policy", side_effect=lambda root: load_policy(root, owner=os.getuid())):
            app = application()
        self.assertEqual(app.state.research_feedback_status, "READY")
        self.register(); store = Intake(self.root / "14_ledgers/research_intake_v1")
        service = Feedback(store, {ACTOR: [ACTOR]})
        args = native(owner=ACTOR, count=60)
        self.assertEqual(service.publish(*args)["persisted"], 60)
        self.assertEqual(service.publish(*args)["duplicates"], 60)
        cursor = 0; seen = []
        for number in range(5):
            route = f"/api/research/feedback/{cursor}/13"
            code, raw = self.call(app, route, authenticated=True)
            self.assertEqual(code, 200); page = json.loads(raw)
            seen.extend(event["sequence"] for event in page["events"])
            ack = dict(schema_version=1, domain=ACK_DOMAIN, producer_id=ACTOR,
                before_cursor=page["after_cursor"], through_cursor=page["next_cursor"],
                events=[dict(sequence=e["sequence"], event_id=e["payload"]["event"]["event_id"]) for e in page["events"]],
                disposition_sha256="d" * 64, sent_at=stamp(), nonce=f"{number:032x}")
            signed = canonical(sign(ack, self.key))
            headers = ((b"content-type", b"application/json"),)
            code, receipt = self.call(app, "/api/research/feedback/ack", method="POST", raw=signed, extra_headers=headers)
            self.assertEqual(code, 200)
            code, repeat = self.call(app, "/api/research/feedback/ack", method="POST", raw=signed, extra_headers=headers)
            self.assertEqual(code, 200); self.assertEqual(json.loads(receipt), json.loads(repeat))
            cursor = page["next_cursor"]
            if not page["has_more"]: break
        self.assertEqual(len(seen), 60); self.assertEqual(len(set(seen)), 60)
        self.assertFalse(page["has_more"])
        self.assertEqual(Feedback(store, {ACTOR: [ACTOR]}).page(ACTOR, cursor, 13)["ack_cursor"], cursor)
        # Existing reader composition, with a minimal immutable release fixture;
        # no generated git-index or unrelated package is written into the repo.
        artifact = self.root / "contract_vectors_v1.json"; artifact.write_bytes(b"{}")
        attach_read_routes(app, store.db, artifact_files={artifact.name: artifact},
            read_scope_policy={ACTOR: [ACTOR]}, source_commit="a" * 40)
        self.assertEqual(self.call(app, "/api/research/status", authenticated=True)[0], 200)
        code, raw = self.call(app, "/api/research/artifacts")
        self.assertEqual(code, 200)
        file_path = json.loads(raw)["files"][artifact.name]["url"]
        self.assertEqual(self.call(app, file_path, authenticated=True), (200, b"{}"))
        self.assertEqual(self.call(app, file_path)[0], 401)
        code, raw = self.call(app, "/api/research/pairing")
        self.assertEqual(code, 200); self.assertFalse(json.loads(raw)["pairing_enabled"])
        self.assertFalse((self.root / "14_ledgers/research_intake_v1/pairing_authority.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
