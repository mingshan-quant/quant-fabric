"""Finite A2 review regressions. Real Ed25519; no deployment or source execution.

FastAPI absence is an explicit ASGI UNVERIFIED skip. These tests need no pip,
listener, Worker credentials, production DB, new client or release activation.
"""
import asyncio
import copy
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from producer.contract_v1 import ContractError, canonical, sha256, sign, strict_json
from producer import engineering_inventory_v1 as inventory
from executor import engineering_policy_v1 as policy
from executor import engineering_source_v1 as source
from executor import engineering_inventory_v1 as inventory_receiver
from executor import read_projection_v1 as read

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None
try:
    from fastapi import FastAPI
    from executor import api_v1 as api
except ImportError:
    FastAPI = None

NOW = datetime(2026, 10, 23, 12, tzinfo=timezone.utc)
STAMP = "2026-10-23T12:00:00Z"
COMMIT = "3" * 40
FILES = {"producer_core.py": "code", "requirements.txt": "dependency"}
TEXT = {"producer_core.py": b'raise RuntimeError("MUST_NOT_EXECUTE")\n',
        "requirements.txt": b"synthetic==1.0\n"}
INVENTORY_RAW = inventory.inventory_document(source_version="SYNTHETIC", files=[
    {"path": n, "role": FILES[n], "bytes": len(raw), "sha256": sha256(raw),
     "version": "SYNTHETIC"} for n, raw in TEXT.items()],
    entrypoints=[{"path": "producer_core.py", "requires": ["requirements.txt"]}],
    runtime_dependencies=[])
INVENTORY = sha256(INVENTORY_RAW)


def frozen(**changes):
    value = {"schema_version": 1, "policy_state": "FROZEN_BY_MAIN",
        "producer_id": policy.PRODUCER, "source_commit": COMMIT,
        "inventory_sha256": INVENTORY, "generated_at": "2026-10-23T11:00:00Z",
        "expires_at": "2026-10-24T11:00:00Z", "files": dict(FILES),
        "entrypoints": ["producer_core.py"]}
    value.update(changes)
    return value


def pending(**changes):
    return frozen(policy_state="AWAITING_INVENTORY", inventory_sha256="", files={},
                  entrypoints=[], **changes)


def archive(*, base=INVENTORY, entries=None):
    manifest = {"schema_version": 1, "source_kind": "producer_core",
        "base_source_set_sha256": base,
        "entrypoints": ["producer_core.py"] if entries is None else entries,
        "files": [{"path": name, "role": FILES[name], "bytes": len(raw),
                   "sha256": sha256(raw)} for name, raw in TEXT.items()]}
    manifest_raw = canonical(manifest)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as z:
        for name, raw in [(source.MANIFEST, manifest_raw), *TEXT.items()]:
            info = zipfile.ZipInfo(name, date_time=(2026, 10, 23, 0, 0, 0))
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(info, raw)
    return output.getvalue(), manifest_raw


class Fixture:
    def setup_fixture(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        self.other = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        self.pub = self.key.public_key().public_bytes(serialization.Encoding.Raw,
                                                      serialization.PublicFormat.Raw).hex()
        self.lookups = []

    def lookup(self, producer):
        self.lookups.append(producer)
        if producer != policy.PRODUCER:
            raise ContractError("producer_not_registered")
        return self.pub

    def receiver(self, value=None):
        chosen = frozen() if value is None else value
        if chosen["policy_state"] == "FROZEN_BY_MAIN":
            inv = inventory_receiver.InventoryReviewReceiver(self.root / "review", self.lookup,
                producer_id=policy.PRODUCER, clock=lambda: NOW)
            request = inventory.inventory_request(INVENTORY_RAW, producer_id=policy.PRODUCER,
                generated_at=STAMP, nonce="a" * 32, signer=self.key)
            inv.receive(request["headers"][inventory.HEADER].encode(), INVENTORY_RAW)
        return policy.PolicySourceReceiver(self.root / "review", self.lookup,
            canonical(chosen), source_commit=COMMIT,
            clock=lambda: NOW)

    def envelope(self, raw, manifest, *, key=None, **changes):
        value = {"schema_version": 1, "domain": source.DOMAIN, "method": "POST",
            "path": source.PATH, "producer_id": policy.PRODUCER,
            "generated_at": STAMP, "nonce": "5" * 32,
            "archive_sha256": sha256(raw), "archive_bytes": len(raw),
            "manifest_sha256": sha256(manifest)}
        value.update(changes)
        return canonical(sign(value, key or self.key))


class PolicyShape(unittest.TestCase):
    def test_exact_pending_schema_and_immutable_commit(self):
        self.assertEqual(policy.validate_policy(canonical(pending()), COMMIT), pending())
        for commit in ("2" * 40, "main", "", None):
            with self.subTest(commit=commit), self.assertRaisesRegex(ContractError, "commit"):
                policy.validate_policy(canonical(pending()), commit)

    def test_pending_cannot_smuggle_inventory_files_or_entries(self):
        for changes in ({"inventory_sha256": INVENTORY}, {"files": FILES},
                        {"entrypoints": ["producer_core.py"]}):
            value = pending(); value.update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ContractError, "pending"):
                policy.validate_policy(canonical(value), COMMIT)

    def test_schema_duplicate_boolean_and_unbounded_policy_rejected(self):
        raw = canonical(frozen())
        duplicate = raw.replace(b'"schema_version":1', b'"schema_version":1,"schema_version":1')
        for bad in (duplicate, canonical(frozen(schema_version=True)),
                    canonical(frozen(expires_at="2026-11-24T11:00:00Z")),
                    canonical(frozen(expires_at="2026-10-23T11:00:00Z")),
                    canonical(frozen(unrecognized="not-approval"))):
            with self.subTest(bad=bad[:40]), self.assertRaises(ContractError):
                policy.validate_policy(bad, COMMIT)

    def test_entrypoints_are_unique_existing_executable_text_roles(self):
        for entries in ([], ["missing.py"], ["requirements.txt"],
                        ["producer_core.py", "producer_core.py"]):
            with self.subTest(entries=entries), self.assertRaises(ContractError):
                policy.validate_policy(canonical(frozen(entrypoints=entries)), COMMIT)


@unittest.skipIf(Ed25519PrivateKey is None, "cryptography unavailable; signed policy tests UNVERIFIED")
class SignedPolicy(Fixture, unittest.TestCase):
    def setUp(self): self.setup_fixture()

    def test_pending_authenticates_real_registered_signature_before_policy_denial(self):
        receiver = self.receiver(pending()); raw, manifest = archive()
        with self.assertRaisesRegex(ContractError, "signature_invalid"):
            receiver.authenticate(self.envelope(raw, manifest, key=self.other))
        with self.assertRaisesRegex(ContractError, "source_inventory_not_frozen"):
            receiver.authenticate(self.envelope(raw, manifest))
        self.assertEqual(self.lookups, [policy.PRODUCER, policy.PRODUCER])
        self.assertFalse((self.root / "review").exists())

    def test_expired_and_future_policy_deny_even_valid_signature_without_publication(self):
        for times in ({"generated_at": "2026-10-22T11:00:00Z", "expires_at": STAMP},
                      {"generated_at": "2026-10-23T12:00:01Z", "expires_at": "2026-10-24T12:00:01Z"}):
            receiver = self.receiver(frozen(**times)); raw, manifest = archive()
            with self.subTest(times=times), self.assertRaisesRegex(ContractError, "expired_or_not_yet_valid"):
                receiver.receive(self.envelope(raw, manifest), raw)
            self.assertFalse(list(receiver.receiver.nonces.iterdir()))
            self.assertFalse(list(receiver.receiver.sources.iterdir()))

    def test_frozen_policy_wrong_commit_rejected_before_store_constructor(self):
        with self.assertRaisesRegex(ContractError, "source_policy_commit"):
            policy.PolicySourceReceiver(self.root / "review", self.lookup,
                canonical(frozen(source_commit="6" * 40)), source_commit=COMMIT,
                clock=lambda: NOW)
        self.assertFalse((self.root / "review").exists())

    def test_exact_inventory_and_entrypoints_required_before_nonce_or_receipt(self):
        receiver = self.receiver()
        for base, entries in (("7" * 64, ["producer_core.py"]),
                              (INVENTORY, ["requirements.txt"])):
            raw, manifest = archive(base=base, entries=entries)
            with self.subTest(base=base, entries=entries), self.assertRaisesRegex(
                    ContractError, "source_policy_inventory_binding"):
                receiver.receive(self.envelope(raw, manifest), raw)
            self.assertFalse(list(receiver.receiver.nonces.iterdir()))
            self.assertFalse(list(receiver.receiver.sources.iterdir()))

    def test_one_review_receipt_no_extraction_execution_or_trust(self):
        receiver = self.receiver(); raw, manifest = archive()
        head = self.envelope(raw, manifest)
        result = receiver.receive(head, raw)
        again = receiver.receive(head, raw)
        self.assertEqual(result["status"], "RECEIVED_FOR_REVIEW")
        self.assertEqual(result["receipt_id"], again["receipt_id"])
        self.assertTrue(again["duplicate"])
        self.assertEqual((receiver.receiver.sources / sha256(raw) / "archive.zip").read_bytes(), raw)
        self.assertFalse(list(self.root.rglob("producer_core.py")))

    def test_old_inventory_hash_cannot_authorize_changed_source_bytes(self):
        receiver = self.receiver()
        with patch.dict(TEXT, {"producer_core.py": b"print('different source')\n"}):
            raw, manifest = archive()
        with self.assertRaisesRegex(ContractError, "inventory_content_binding"):
            receiver.receive(self.envelope(raw, manifest), raw)
        self.assertFalse(list(receiver.receiver.nonces.iterdir()))
        self.assertFalse(list(receiver.receiver.sources.iterdir()))

    def test_missing_received_inventory_is_not_authorized_by_policy_alone(self):
        receiver = self.receiver(); raw, manifest = archive()
        (self.root / "review" / policy.PRODUCER / "inventories" / INVENTORY / "inventory.json").unlink()
        with self.assertRaisesRegex(ContractError, "inventory_unavailable"):
            receiver.receive(self.envelope(raw, manifest), raw)
        self.assertFalse(list(receiver.receiver.nonces.iterdir()))

    def test_receiving_signed_inventory_does_not_mutate_pending_policy(self):
        receiver = self.receiver(pending()); before = copy.deepcopy(receiver.policy)
        inv = inventory_receiver.InventoryReviewReceiver(self.root / "review", self.lookup,
            producer_id=policy.PRODUCER, clock=lambda: NOW)
        body = inventory.inventory_document(source_version="SYNTHETIC", files=[
            {"path": "producer_core.py", "role": "code", "bytes": len(TEXT["producer_core.py"]),
             "sha256": sha256(TEXT["producer_core.py"]), "version": "SYNTHETIC"}],
            entrypoints=[{"path": "producer_core.py", "requires": []}], runtime_dependencies=[])
        request = inventory.inventory_request(body, producer_id=policy.PRODUCER,
            generated_at=STAMP, nonce="8" * 32, signer=self.key)
        self.assertEqual(inv.receive(request["headers"][inventory.HEADER].encode(), body)["status"],
                         "RECEIVED_FOR_REVIEW")
        self.assertEqual(receiver.policy, before)
        self.assertIsNone(receiver.receiver)
        raw, manifest = archive()
        with self.assertRaisesRegex(ContractError, "not_frozen"):
            receiver.receive(self.envelope(raw, manifest), raw)


class ReceiptProjection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / "fixed-root"

    def put(self, kind, digest, **changes):
        row = {"receipt_id": ("inventory-" if kind == "inventories" else "source-") + "9" * 64,
            "status": "RECEIVED_FOR_REVIEW",
            ("inventory_sha256" if kind == "inventories" else "archive_sha256"): digest}
        if kind == "sources": row["manifest_sha256"] = "a" * 64
        row.update(changes)
        folder = self.root / policy.PRODUCER / kind / digest
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "receipt.json").write_bytes(canonical(row))
        return folder, row

    def test_only_fixed_receipt_paths_and_fields_no_source_or_inventory_body(self):
        a, inv = self.put("inventories", "b" * 64)
        b, src = self.put("sources", "c" * 64)
        (a / "inventory.json").write_bytes(b"SYNTHETIC-NO-RETURN-INVENTORY")
        (b / "archive.zip").write_bytes(b"SYNTHETIC-NO-RETURN-SOURCE")
        (b / "manifest.json").write_bytes(b"SYNTHETIC-NO-RETURN-MANIFEST")
        calls = []; original = read._file_snapshot
        def capture(path):
            calls.append(Path(path))
            return original(path)
        with patch.object(read, "_file_snapshot", side_effect=capture):
            result = read.engineering_receipts(self.root, policy.PRODUCER)
        self.assertEqual(result, {"state": "AVAILABLE", "inventories": [inv], "sources": [src]})
        self.assertEqual(set(calls), {a / "receipt.json", b / "receipt.json"})
        self.assertNotIn("SYNTHETIC-NO-RETURN", json.dumps(result))

    def test_missing_fixed_producer_not_initialized_does_not_read_other_namespace(self):
        self.put("sources", "c" * 64)
        self.assertEqual(read.engineering_receipts(self.root, "OTHER-PRODUCER")["state"], "NOT_INITIALIZED")

    def test_unknown_fields_hash_mismatch_and_bad_status_unavailable(self):
        for changes in ({"archive_sha256": "d" * 64}, {"status": "APPROVED"},
                        {"source_text": "SYNTHETIC-NO-RETURN"}, {"receipt_id": "x" * 129}):
            folder, row = self.put("sources", "c" * 64, **changes)
            with self.subTest(changes=changes):
                self.assertEqual(read.engineering_receipts(self.root, policy.PRODUCER),
                    {"state": "UNAVAILABLE", "inventories": [], "sources": []})

    def test_non_object_or_duplicate_receipt_json_unavailable(self):
        folder, row = self.put("sources", "c" * 64)
        for raw in (b'[]', b'{"status":1,"status":2}', b'{'):
            (folder / "receipt.json").write_bytes(raw)
            with self.subTest(raw=raw):
                self.assertEqual(read.engineering_receipts(self.root, policy.PRODUCER)["state"], "UNAVAILABLE")

    def test_receipt_hardlink_and_root_symlink_are_rejected(self):
        folder, row = self.put("sources", "c" * 64)
        import os
        os.link(folder / "receipt.json", folder / "same-receipt.json")
        self.assertEqual(read.engineering_receipts(self.root, policy.PRODUCER)["state"], "UNAVAILABLE")
        (folder / "same-receipt.json").unlink()
        alias = self.root.parent / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.assertEqual(read.engineering_receipts(alias, policy.PRODUCER)["state"], "UNAVAILABLE")

    def test_ninth_store_directory_or_non_digest_name_is_unavailable(self):
        for i in range(9): self.put("sources", format(i, "064x"))
        self.assertEqual(read.engineering_receipts(self.root, policy.PRODUCER)["state"], "UNAVAILABLE")
        import shutil
        shutil.rmtree(self.root)
        folder, row = self.put("sources", "c" * 64)
        (folder.parent / "unbounded-name").mkdir()
        self.assertEqual(read.engineering_receipts(self.root, policy.PRODUCER)["state"], "UNAVAILABLE")


async def http(app, path, body=b"", *, headers=None, method="POST", forbid_body=False):
    sent = []; count = 0
    async def receive():
        nonlocal count
        count += 1
        if forbid_body: raise AssertionError("body_read_before_authorization")
        if count > 1: return {"type": "http.disconnect"}
        return {"type": "http.request", "body": body, "more_body": False}
    async def send(value): sent.append(value)
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": method, "scheme": "https", "path": path, "raw_path": path.encode(),
        "query_string": b"", "headers": [(k.lower().encode(), v.encode())
            for k, v in (headers or {}).items()],
        "client": ("127.0.0.1", 1), "server": ("SYNTHETIC", 443)}
    await app(scope, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return status, json.loads(raw), count


@unittest.skipIf(FastAPI is None or Ed25519PrivateKey is None,
    "FastAPI or cryptography unavailable; real ASGI engineering handoff UNVERIFIED")
class ASGI(Fixture, unittest.TestCase):
    def setUp(self): self.setup_fixture()

    def test_pending_and_expired_gate_authenticate_without_reading_body(self):
        raw, manifest = archive()
        for value, reason in ((pending(), "source_inventory_not_frozen"),
                (frozen(generated_at="2026-10-22T11:00:00Z", expires_at=STAMP),
                 "source_policy_expired_or_not_yet_valid")):
            app = FastAPI(); app.include_router(source.source_router(self.receiver(value)))
            for key, code in ((self.other, 401), (self.key, 422)):
                headers = {"content-type": "application/zip",
                    source.HEADER.decode(): self.envelope(raw, manifest, key=key).decode()}
                status, result, reads = asyncio.run(http(app, source.PATH, raw,
                    headers=headers, forbid_body=True))
                self.assertEqual((status, reads), (code, 0))
                self.assertEqual(result["detail"], "signature_invalid" if code == 401 else reason)

    def test_business_default_flag_zero_keeps_original_routes_and_does_not_construct_engineering(self):
        app = FastAPI(); app.get("/original-health")(lambda: {"ok": True})
        with patch.dict("os.environ", {"QF_RESEARCH_ENGINEERING_V1": "0",
                "QF_RESEARCH_READ_V1": "0"}, clear=True), patch.object(policy,
                "PolicySourceReceiver", side_effect=AssertionError("must_not_construct")):
            api.attach(app, self.root)
        paths = set(app.openapi()["paths"])
        self.assertTrue({"/api/research/package", "/api/research/daily_summary",
                         "/api/research/pairing", "/original-health"} <= paths)
        self.assertNotIn(source.PATH, paths); self.assertNotIn(inventory.PATH, paths)
        self.assertEqual(app.state.research_engineering_status, "DISABLED")
        self.assertFalse((self.root / "14_ledgers/research_engineering_v1").exists())
        self.assertEqual(asyncio.run(http(app, "/original-health", method="GET"))[0], 200)
        self.assertEqual(asyncio.run(http(app, "/api/research/package", b"invalid",
            headers={"content-type": "application/zip"}))[0], 422)

    def test_bad_fixed_policy_does_not_take_down_original_business(self):
        app = FastAPI(); app.get("/original-health")(lambda: {"ok": True})
        with patch.dict("os.environ", {"QF_RESEARCH_ENGINEERING_V1": "1",
                "QF_RESEARCH_READ_V1": "0"}, clear=True), patch.object(policy,
                "PolicySourceReceiver", side_effect=ContractError("source_policy_commit")):
            api.attach(app, self.root)
        self.assertEqual(app.state.research_engineering_status, "UNAVAILABLE_CHECK_FIXED_RELEASE")
        self.assertEqual(asyncio.run(http(app, "/original-health", method="GET"))[0], 200)
        self.assertEqual(asyncio.run(http(app, "/api/research/package", b"invalid",
            headers={"content-type": "application/zip"}))[0], 422)

    def test_signed_status_contains_only_fixed_receipts_not_raw_source(self):
        db = self.root / "intake.sqlite3"
        with sqlite3.connect(db) as connection:
            connection.executescript("CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT,evidence TEXT);"
                "CREATE TABLE packages(digest TEXT PRIMARY KEY,producer TEXT,receipt TEXT,status TEXT,"
                "reason TEXT,checks TEXT,manifest BLOB,archive BLOB);"
                "CREATE TABLE events(id INTEGER PRIMARY KEY,receipt TEXT,status TEXT,at TEXT,evidence TEXT);")
            connection.execute("INSERT INTO producers VALUES(?,?,?)", (policy.PRODUCER, self.pub, "SYNTHETIC"))
        fixed = self.root / "fixed-engineering" / policy.PRODUCER / "sources" / ("a" * 64)
        fixed.mkdir(parents=True)
        receipt = {"receipt_id": "source-" + "c" * 64, "archive_sha256": "a" * 64,
                   "manifest_sha256": "b" * 64, "status": "RECEIVED_FOR_REVIEW"}
        (fixed / "receipt.json").write_bytes(canonical(receipt))
        (fixed / "archive.zip").write_bytes(b"SYNTHETIC-SOURCE-MUST-NOT-RETURN")
        artifact = self.root / "PIPELINE.md"; artifact.write_bytes(b"SYNTHETIC PUBLIC PIPELINE")
        app = FastAPI()
        read.attach_read_routes(app, db, artifact_files={"PIPELINE.md": artifact},
            source_commit=COMMIT, engineering_root=self.root / "fixed-engineering", clock=lambda: NOW)
        envelope = canonical(sign({"schema_version": 1, "domain": read.DOMAIN,
            "method": "GET", "path": read.STATUS_PATH, "query": "", "producer_id": policy.PRODUCER,
            "generated_at": STAMP, "nonce": "d" * 32}, self.key))
        status, value, _ = asyncio.run(http(app, read.STATUS_PATH, method="GET",
            headers={read.HEADER: envelope.decode()}))
        self.assertEqual(status, 200)
        self.assertEqual(value["engineering_receipts"]["sources"], [receipt])
        self.assertNotIn("SYNTHETIC-SOURCE-MUST-NOT-RETURN", json.dumps(value))
        self.assertEqual(asyncio.run(http(app, read.STATUS_PATH, method="GET"))[0], 401)


if __name__ == "__main__": unittest.main()
