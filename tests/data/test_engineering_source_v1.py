"""PRIVATE synthetic frozen policy and real Ed25519. No API or strategy starts."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import importlib.util
import io
from pathlib import Path
import stat
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

HERE = Path(__file__).resolve().parents[1]
WORK = HERE
sys.path.insert(0, str(WORK))
spec = importlib.util.spec_from_file_location("candidate_engineering_source", HERE / "executor/engineering_source_v1.py")
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)
from producer.contract_v1 import ContractError, canonical, sha256, sign
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

NOW = datetime(2026, 10, 23, 6, tzinfo=timezone.utc)
POLICY = {"producer_core.py": "code", "requirements.txt": "dependency"}  # SYNTHETIC ONLY


class SourceReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.tmp.name).resolve()
        self.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        self.pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        self.receiver = s.SourceReviewReceiver(self.root / "review", lambda p: self.pub,
            producer_id="SYNTHETIC-only", frozen_files=POLICY, policy_state="FROZEN_BY_MAIN", clock=lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def bundle(self, *, files=None, manifest_raw=None, row_change=None, extra=(), info_change=None):
        files = files or {"producer_core.py": b'raise RuntimeError("MUST_NOT_EXECUTE")\n', "requirements.txt": b"example==1.0\n"}
        manifest = {"schema_version": 1, "source_kind": "producer_core", "base_source_set_sha256": "",
            "entrypoints": ["producer_core.py"], "files": [
                {"path": name, "role": POLICY.get(name, "code"), "bytes": len(raw), "sha256": sha256(raw)} for name, raw in files.items()]}
        if row_change: row_change(manifest)
        manifest_raw = canonical(manifest) if manifest_raw is None else manifest_raw
        members = [(s.MANIFEST, manifest_raw), *files.items(), *extra]
        output = io.BytesIO()
        with warnings.catch_warnings(), zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
            warnings.simplefilter("ignore", UserWarning)
            for name, raw in members:
                info = zipfile.ZipInfo(name, date_time=(2026, 10, 23, 0, 0, 0))
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.compress_type = zipfile.ZIP_STORED
                if info_change: info_change(info)
                archive.writestr(info, raw)
        return output.getvalue(), manifest_raw

    def envelope(self, raw, manifest_raw, *, nonce="1"*32, key=None, **changes):
        e = {"schema_version": 1, "domain": s.DOMAIN, "method": "POST", "path": s.PATH,
            "producer_id": "SYNTHETIC-only", "generated_at": "2026-10-23T06:00:00Z", "nonce": nonce,
            "archive_sha256": sha256(raw), "archive_bytes": len(raw), "manifest_sha256": sha256(manifest_raw)}
        e.update(changes)
        return canonical(sign(e, key or self.key))

    def receive(self, **kw):
        raw, manifest = self.bundle(**kw)
        return self.receiver.receive(self.envelope(raw, manifest), raw)

    def test_default_no_actual_inventory_cannot_construct_receiver(self):
        with self.assertRaisesRegex(ContractError, "not_frozen"):
            s.SourceReviewReceiver(self.root / "must-not-exist", lambda p: self.pub, producer_id="SYNTHETIC-only")
        self.assertFalse((self.root / "must-not-exist").exists())

    def test_first_and_same_nonce_and_fresh_nonce_are_one_source_same_receipt(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        first = self.receiver.receive(head, raw)
        repeat = self.receiver.receive(head, raw)
        fresh = self.receiver.receive(self.envelope(raw, manifest, nonce="2"*32), raw)
        self.assertFalse(first["duplicate"])
        self.assertTrue(repeat["duplicate"] and fresh["duplicate"])
        self.assertEqual(first["receipt_id"], repeat["receipt_id"])
        self.assertEqual(first["receipt_id"], fresh["receipt_id"])
        self.assertEqual(first["status"], "RECEIVED_FOR_REVIEW")
        self.assertEqual(len(list(self.receiver.sources.iterdir())), 1)
        self.assertEqual((self.receiver.sources / sha256(raw) / "archive.zip").read_bytes(), raw)
        self.assertFalse(any(p.name == "producer_core.py" for p in self.root.rglob("*")))

    def test_registered_key_lookup_is_used_and_unknown_producer_rejected(self):
        raw, manifest = self.bundle()
        with patch.object(self.receiver, "key_lookup", side_effect=ContractError("producer_not_registered")):
            with self.assertRaisesRegex(ContractError, "registered"):
                self.receiver.receive(self.envelope(raw, manifest), raw)

    def test_signature_domain_path_method_producer_and_time_are_bound(self):
        raw, manifest = self.bundle()
        other = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        bad = [self.envelope(raw, manifest, key=other)]
        for changes in ({"domain": "qf.research.read.v1"}, {"path": "/api/research/package"}, {"method": "GET"},
                        {"producer_id": "wrong"}, {"schema_version": True}, {"generated_at": "2026-10-23T06:00:01Z"},
                        {"generated_at": "2026-10-23T05:54:59Z"}, {"nonce": "pairing-nonce"}):
            bad.append(self.envelope(raw, manifest, **changes))
        for head in bad:
            with self.subTest(head=head), self.assertRaises(ContractError): self.receiver.receive(head, raw)
        self.assertFalse(list(self.receiver.sources.iterdir()))

    def test_nonce_cannot_authorize_a_different_valid_archive(self):
        self.receive()
        raw, manifest = self.bundle(files={"producer_core.py": b"# new source\n", "requirements.txt": b"example==1.0\n"})
        with self.assertRaisesRegex(ContractError, "nonce_replay"):
            self.receiver.receive(self.envelope(raw, manifest), raw)

    def test_duplicate_with_new_nonce_still_preserves_disk_reserve(self):
        raw, manifest = self.bundle()
        original = self.receiver.receive(self.envelope(raw, manifest), raw)
        with patch.object(self.receiver, "free_bytes", return_value=0):
            with self.assertRaisesRegex(ContractError, "source_disk_reserve"):
                self.receiver.receive(self.envelope(raw, manifest, nonce="2"*32), raw)
            # Exact already-bound retry performs no write and keeps its receipt.
            repeat = self.receiver.receive(self.envelope(raw, manifest), raw)
            self.assertEqual(original["receipt_id"], repeat["receipt_id"])
        self.assertFalse((self.receiver.nonces / ("2"*32 + ".json")).exists())

    def test_archive_manifest_and_each_file_hash_are_separately_checked(self):
        raw, manifest = self.bundle()
        for head in (self.envelope(raw, manifest, archive_sha256="0"*64), self.envelope(raw, manifest, manifest_sha256="0"*64)):
            with self.assertRaisesRegex(ContractError, "hash"): self.receiver.receive(head, raw)
        with self.assertRaisesRegex(ContractError, "file_hash"):
            self.receive(row_change=lambda m: m["files"][0].update(sha256="0"*64))
        self.assertFalse(list(self.receiver.nonces.iterdir()))

    def test_duplicate_json_keys_and_noncanonical_envelope_are_rejected(self):
        raw, manifest = self.bundle()
        duplicate = manifest.replace(b'"schema_version":1', b'"schema_version":1,"schema_version":1')
        bad_raw, bad_manifest = self.bundle(manifest_raw=duplicate)
        with self.assertRaises(ContractError): self.receiver.receive(self.envelope(bad_raw, bad_manifest), bad_raw)
        head = self.envelope(raw, manifest)
        for bad in (head+b" ", head.replace(b'"nonce":', b'"nonce":"0","nonce":')):
            with self.assertRaises(ContractError): self.receiver.receive(bad, raw)

    def test_zip_traversal_duplicates_symlink_directory_and_case_collisions_rejected(self):
        for extra in ((("../outside.py", b"x"),), (("producer_core.py", b"x"),), (("PRODUCER_CORE.py", b"x"),)):
            with self.subTest(extra=extra), self.assertRaises(ContractError): self.receive(extra=extra)
        def symlink(info):
            if info.filename == "producer_core.py": info.external_attr = (stat.S_IFLNK | 0o777) << 16
        def directory(info):
            if info.filename == "producer_core.py": info.external_attr = (stat.S_IFDIR | 0o755) << 16
        for change in (symlink, directory):
            with self.subTest(change=change), self.assertRaises(ContractError): self.receive(info_change=change)
        for path in ("C:/x.py", "a\\b.py", "./a.py", "/a.py", "a/../b.py", "NUL.py"):
            with self.subTest(path=path), self.assertRaises(ContractError): s.path_name(path)

    def test_compression_expansion_single_file_and_transport_stream_are_bounded(self):
        with self.assertRaisesRegex(ContractError, "file_limit"):
            self.receive(files={"producer_core.py": b"x"*(s.MAX_FILE+1), "requirements.txt": b"ok"})
        class Request:
            async def stream(self):
                yield b"x"*1_000_000
                yield b"y"*1_000_001
        with self.assertRaisesRegex(ContractError, "archive_limit"): asyncio.run(s.bounded_body(Request()))

    def test_only_uncompressed_zip_members_are_allowed(self):
        raw, manifest = self.bundle()
        self.receiver.validate_archive(raw, self.receiver.authenticate(self.envelope(raw, manifest)))
        for compression in (zipfile.ZIP_DEFLATED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            # Unsupported methods must fail on metadata, before any decoder.
            # Do not allocate an LZMA encoder merely to test that boundary.
            raw, manifest = self.bundle()
            changed = bytearray(raw)
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                position = archive.start_dir
                for item in archive.infolist():
                    struct.pack_into("<H", changed, item.header_offset + 8, compression)
                    self.assertEqual(changed[position:position+4], b"PK\x01\x02")
                    struct.pack_into("<H", changed, position + 10, compression)
                    name, extra, comment = struct.unpack_from("<HHH", changed, position + 28)
                    position += 46 + name + extra + comment
            changed = bytes(changed)
            with self.subTest(compression=compression), \
                    patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("decoder_must_not_run")), \
                    self.assertRaisesRegex(ContractError, "zip_member"):
                self.receiver.receive(self.envelope(changed, manifest), changed)
        self.assertFalse(list(self.receiver.nonces.iterdir()))

    def test_stored_member_with_forged_size_is_rejected_before_read(self):
        raw, manifest = self.bundle()
        changed = bytearray(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            item = archive.infolist()[1]
            position = archive.start_dir
            while changed[position+46:position+46+len(item.filename)] != item.filename.encode():
                name, extra, comment = struct.unpack_from("<HHH", changed, position + 28)
                position += 46 + name + extra + comment
            struct.pack_into("<I", changed, position + 24, 1)
            struct.pack_into("<I", changed, item.header_offset + 22, 1)
        changed = bytes(changed)
        with patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("reader_must_not_run")), \
                self.assertRaisesRegex(ContractError, "source_zip_member"):
            self.receiver.receive(self.envelope(changed, manifest), changed)
        self.assertFalse(list(self.receiver.nonces.iterdir()))

    def test_raw_zip_nul_name_cannot_alias_frozen_path(self):
        # ZipInfo.filename truncates at NUL; policy must inspect orig_filename.
        raw, manifest = self.bundle(files={"producer_core.pyXX": b"# SYNTHETIC\n",
                                           "requirements.txt": b"ok"},
                                    row_change=lambda m: m["files"][0].update(path="producer_core.py"))
        self.assertEqual(raw.count(b"producer_core.pyXX"), 2)
        changed = raw.replace(b"producer_core.pyXX", b"producer_core.py\0X")
        with zipfile.ZipFile(io.BytesIO(changed)) as archive:
            member = archive.getinfo("producer_core.py")
            self.assertNotEqual(member.orig_filename, member.filename)
        with self.assertRaisesRegex(ContractError, "source_zip_member"):
            self.receiver.receive(self.envelope(changed, manifest), changed)
        self.assertFalse(list(self.receiver.nonces.iterdir()))

    def test_only_strict_utf8_text_and_secret_free_templates(self):
        for content in (b"\xff", b"a\0b", b'api_key="actual-secret-literal"\n',
                        b"-----BEGIN " + b"PRIVATE KEY-----\nSYNTHETIC\n-----END PRIVATE KEY-----\n", b"https://u:password@example.test/source"):
            with self.subTest(content=content), self.assertRaises(ContractError):
                self.receive(files={"producer_core.py": content, "requirements.txt": b"ok"})
        for content in (b'api_key="ENV:API_KEY"\n', b'password="REDACTED"\n'): s.text_only(content)
        for path in ("keys/key.py", ".env", ".venv/setup.py", "data/a.py", "logs/a.py", "cache/a.py", "accounts/a.py"):
            with self.subTest(path=path), self.assertRaises(ContractError): s.path_name(path)

    def test_store_nonce_and_disk_capacities_fail_without_extra_source(self):
        self.receive()
        raw, manifest = self.bundle(files={"producer_core.py": b"# second\n", "requirements.txt": b"ok"})
        with patch.object(s, "MAX_SOURCES", 1), self.assertRaisesRegex(ContractError, "store_capacity"):
            self.receiver.receive(self.envelope(raw, manifest, nonce="2"*32), raw)
        with patch.object(s, "MAX_NONCES", 1), self.assertRaisesRegex(ContractError, "nonce_capacity"):
            self.receiver.receive(self.envelope(raw, manifest, nonce="2"*32), raw)
        with patch.object(self.receiver, "free_bytes", return_value=0), self.assertRaisesRegex(ContractError, "disk_reserve"):
            self.receiver.receive(self.envelope(raw, manifest, nonce="2"*32), raw)
        self.assertEqual(len(list(self.receiver.sources.iterdir())), 1)

    def test_interrupted_write_leaves_no_source_and_same_nonce_can_resume(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        actual = s.write_once
        def broken(path, data):
            if path.name == "archive.zip": raise OSError("SYNTHETIC-DISK-FAILURE")
            return actual(path, data)
        with patch.object(s, "write_once", side_effect=broken), self.assertRaises(OSError): self.receiver.receive(head, raw)
        self.assertFalse(list(self.receiver.sources.iterdir()))
        self.assertFalse(any(p.name.startswith(".source-stage-") for p in self.receiver.directory.iterdir()))
        self.assertFalse(self.receiver.receive(head, raw)["duplicate"])

    def test_nonce_is_complete_before_link_and_prelink_failure_can_retry(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        expected = canonical({"archive_sha256": sha256(raw)})
        nonce_path = self.receiver.nonces / ("1"*32 + ".json")
        def fail_before_publication(stage, target, **kwargs):
            self.assertEqual(Path(stage).read_bytes(), expected)
            self.assertEqual(Path(target), nonce_path)
            self.assertFalse(nonce_path.exists())
            raise OSError("SYNTHETIC-PRELINK-FAILURE")
        with patch.object(s.os, "link", side_effect=fail_before_publication), self.assertRaises(OSError):
            self.receiver.receive(head, raw)
        self.assertFalse(list(self.receiver.sources.iterdir()))
        self.assertFalse(list(self.receiver.nonces.iterdir()))
        self.assertFalse(self.receiver.receive(head, raw)["duplicate"])
        self.assertEqual(nonce_path.read_bytes(), expected)

    def test_unknown_partial_nonce_is_never_deleted_or_overwritten(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        nonce_path = self.receiver.nonces / ("1"*32 + ".json")
        for partial in (b"", b'{"archive_sha256":'):
            nonce_path.write_bytes(partial); nonce_path.chmod(0o600)
            with self.subTest(partial=partial), self.assertRaises(ContractError): self.receiver.receive(head, raw)
            self.assertEqual(nonce_path.read_bytes(), partial)
            self.assertFalse(list(self.receiver.sources.iterdir()))

    def test_concurrent_identical_sources_publish_only_one(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.receiver.receive(head, raw), range(4)))
        self.assertEqual(sum(not r["duplicate"] for r in results), 1)
        self.assertEqual(len({r["receipt_id"] for r in results}), 1)
        self.assertEqual(len(list(self.receiver.sources.iterdir())), 1)

    def test_review_storage_symlink_and_stale_staging_fail_closed(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        (self.receiver.directory / ".source-stage-SYNTHETIC").mkdir()
        with self.assertRaisesRegex(ContractError, "incomplete_review"): self.receiver.receive(head, raw)

    def test_duplicate_reverifies_stored_archive_and_does_not_overwrite_corruption(self):
        raw, manifest = self.bundle(); head = self.envelope(raw, manifest)
        self.receiver.receive(head, raw)
        stored = self.receiver.sources / sha256(raw) / "archive.zip"
        stored.write_bytes(b"SYNTHETIC-CORRUPTION")
        with self.assertRaisesRegex(ContractError, "existing_binding"): self.receiver.receive(head, raw)
        self.assertEqual(stored.read_bytes(), b"SYNTHETIC-CORRUPTION")

    def test_slow_body_has_a_total_deadline(self):
        class Request:
            async def stream(self):
                yield b"small"
                await asyncio.sleep(10)
                yield b"late"
        with patch.object(s, "BODY_TIMEOUT", .005), self.assertRaisesRegex(ContractError, "transport_timeout"):
            asyncio.run(s.bounded_body(Request()))

    def test_review_producers_are_in_distinct_storage_namespaces(self):
        second = s.SourceReviewReceiver(self.root / "review", lambda p: self.pub,
            producer_id="SYNTHETIC-other", frozen_files=POLICY, policy_state="FROZEN_BY_MAIN", clock=lambda: NOW)
        self.assertNotEqual(self.receiver.directory, second.directory)
        self.assertEqual(self.receiver.directory.parent, second.directory.parent)

    def test_symlinked_review_parent_is_rejected_before_creating_children(self):
        real = self.root / "real"; real.mkdir()
        alias = self.root / "alias"; alias.symlink_to(real, target_is_directory=True)
        with self.assertRaises(ContractError):
            s.SourceReviewReceiver(alias / "child", lambda p: self.pub, producer_id="SYNTHETIC-only",
                frozen_files=POLICY, policy_state="FROZEN_BY_MAIN", clock=lambda: NOW)
        self.assertFalse((real / "child").exists())


if __name__ == "__main__": unittest.main(verbosity=2)
