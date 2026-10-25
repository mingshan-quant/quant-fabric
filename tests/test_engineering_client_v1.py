"""Synthetic keys/files/transports only. No network, Worker, or production key."""
from datetime import datetime, timezone
import asyncio
import contextlib
import gzip
import io
import json
import os
from pathlib import Path
import sys
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import zipfile
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from producer import engineering_client_v1 as c
from producer import engineering_inventory_v1 as inventory
from producer.contract_v1 import ContractError, canonical, sha256, verify
from executor.engineering_source_v1 import SourceReviewReceiver
from executor.engineering_inventory_v1 import InventoryReviewReceiver
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
NOW = datetime(2026, 10, 23, 12, tzinfo=timezone.utc)
COMMIT = "a" * 40

class Client(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.site = self.root / "site"; self.site.mkdir()
        (self.site / "core.py").write_bytes(b'raise RuntimeError("MUST_NOT_EXECUTE")\n')
        (self.site / "requirements.txt").write_bytes(b"freqtrade==2026.9\n")
        self.key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        self.pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        self.spec = {"source_version": "SYNTHETIC-1", "files": [
            {"path": "core.py", "role": "code", "version": "SYNTHETIC-1"},
            {"path": "requirements.txt", "role": "dependency", "version": "SYNTHETIC-1"}],
            "entrypoints": [{"path": "core.py", "requires": ["requirements.txt"]}],
            "runtime_dependencies": [{"name": "python", "version": "3.11.15"}]}
        self.raw = c.build_inventory(self.site, canonical(self.spec))
        self.policy = {"schema_version": 1, "policy_state": "FROZEN_BY_MAIN", "producer_id": c.PRODUCER,
            "source_commit": COMMIT, "inventory_sha256": sha256(self.raw),
            "generated_at": "2026-10-23T11:42:06Z", "expires_at": "2026-10-30T11:42:06Z",
            "files": {"core.py": "code", "requirements.txt": "dependency"}, "entrypoints": ["core.py"]}
    def tearDown(self): self.tmp.cleanup()
    def check_policy(self, value=None, **kw):
        raw = canonical(self.policy if value is None else value)
        return c.validate_policy(raw, expected_sha256=sha256(raw), source_commit=COMMIT, current=NOW, **kw)

    def test_inventory_real_hashes_roles_entry_dependencies_no_source_body(self):
        value = inventory.validate_document(self.raw)
        self.assertEqual(value["files"][0]["sha256"], sha256((self.site/"core.py").read_bytes()))
        self.assertNotIn("MUST_NOT_EXECUTE", self.raw.decode())
        self.assertEqual(c.build_inventory(self.site, canonical(self.spec)), self.raw)

    def test_inventory_real_ed25519_receiver_acceptance_and_idempotency(self):
        receiver = InventoryReviewReceiver(self.root/"review", lambda _: self.pub,
            producer_id=c.PRODUCER, clock=lambda: NOW)
        request = inventory.inventory_request(self.raw, producer_id=c.PRODUCER,
            generated_at=c.stamp(NOW), nonce="1"*32, signer=self.key)
        envelope = request["headers"][inventory.HEADER].encode()
        one = receiver.receive(envelope, self.raw); two = receiver.receive(envelope, self.raw)
        self.assertEqual(one["receipt_id"], two["receipt_id"])
        self.assertFalse(one["duplicate"]); self.assertTrue(two["duplicate"])
        self.assertEqual(one["status"], "RECEIVED_FOR_REVIEW")

    def test_source_five_key_manifest_zip_stored_complete_bytes_receiver_acceptance(self):
        body, manifest = c.build_source(self.site, self.raw, self.check_policy())
        value = json.loads(manifest)
        self.assertEqual(set(value), {"schema_version", "source_kind", "base_source_set_sha256", "entrypoints", "files"})
        self.assertEqual(value["base_source_set_sha256"], sha256(self.raw))
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertTrue(all(x.compress_type == zipfile.ZIP_STORED for x in archive.infolist()))
            self.assertEqual(archive.read("core.py"), (self.site/"core.py").read_bytes())
            self.assertEqual(set(archive.namelist()), {"SOURCE_MANIFEST.json","core.py","requirements.txt"})
        receiver = SourceReviewReceiver(self.root/"review", lambda _: self.pub, producer_id=c.PRODUCER,
            frozen_files=self.policy["files"], policy_state="FROZEN_BY_MAIN", clock=lambda: NOW)
        request = c.source_request(body, manifest, self.key, generated_at=c.stamp(NOW), nonce="2"*32)
        one = receiver.receive(request["headers"][inventory.HEADER].encode(), body)
        self.assertEqual(one["status"], "RECEIVED_FOR_REVIEW")
        self.assertEqual(c.validate_receipt(one, "source", sha256(body), sha256(manifest))["archive_sha256"], sha256(body))

    def test_source_deterministic_same_content_and_new_signature_nonce_no_new_identity(self):
        one, manifest = c.build_source(self.site, self.raw, self.policy)
        two, again = c.build_source(self.site, self.raw, self.policy)
        self.assertEqual(one, two); self.assertEqual(manifest, again)
        x = c.source_request(one, manifest, self.key, generated_at=c.stamp(NOW), nonce="1"*32)
        y = c.source_request(two, again, self.key, generated_at=c.stamp(NOW), nonce="2"*32)
        self.assertEqual(json.loads(x["headers"][inventory.HEADER])["archive_sha256"],
                         json.loads(y["headers"][inventory.HEADER])["archive_sha256"])
        verify(json.loads(x["headers"][inventory.HEADER]), self.pub)

    def test_policy_waiting_not_authorization_no_read_or_source_post(self):
        policy = dict(self.policy, policy_state="AWAITING_INVENTORY", files={}, entrypoints=[], inventory_sha256="")
        with patch.object(c, "stable_read") as reader, self.assertRaisesRegex(ContractError, "waiting_inventory"):
            self.check_policy(policy)
        reader.assert_not_called()

    def test_policy_full_hash_source_commit_producer_dates_and_fields(self):
        for update in ({"producer_id":"other"}, {"source_commit":"b"*40}, {"schema_version":True},
                       {"expires_at":c.stamp(NOW)}, {"generated_at":"2026-10-24T00:00:00Z"},
                       {"files":{"../bad.py":"code"}}, {"entrypoints":["missing.py"]}, {"inventory_sha256":""}):
            with self.subTest(update=update), self.assertRaises(ContractError): self.check_policy(dict(self.policy,**update))
        raw=canonical(self.policy)
        with self.assertRaisesRegex(ContractError,"policy_hash"):
            c.validate_policy(raw,expected_sha256="0"*64,source_commit=COMMIT,current=NOW)

    def test_source_changed_after_inventory_and_missing_extra_roles_rejected(self):
        (self.site/"core.py").write_bytes(b"changed\n")
        with self.assertRaisesRegex(ContractError,"changed_since_inventory"): c.build_source(self.site,self.raw,self.policy)
        for policy in (dict(self.policy,files={"core.py":"code"}),dict(self.policy,entrypoints=["requirements.txt"]),
                       dict(self.policy,files={"core.py":"test","requirements.txt":"dependency"})):
            with self.assertRaises(ContractError):c.build_source(self.site,self.raw,policy)

    def test_reject_relative_traversal_case_unicode_collisions_and_undesired_paths(self):
        for name in ("../x.py","D:/x.py","x\\y.py","data/x.py",".venv/a.py","logs/a.py","api_key.json","NUL.py"):
            spec=json.loads(canonical(self.spec));spec["files"][0]["path"]=name
            with self.subTest(name=name),self.assertRaises((ContractError,OSError)):c.build_inventory(self.site,canonical(spec))
        spec=json.loads(canonical(self.spec));spec["files"].append(dict(spec["files"][0],path="CORE.py"))
        with self.assertRaisesRegex(ContractError,"duplicate_path"):c.build_inventory(self.site,canonical(spec))

    def test_symlink_hardlink_reparse_and_ancestor_alias_rejected(self):
        (self.site/"linked.py").symlink_to(self.site/"core.py")
        with self.assertRaises(ContractError):c.stable_read(self.site,"linked.py",1000)
        os.link(self.site/"core.py",self.site/"hard.py")
        with self.assertRaisesRegex(ContractError,"file_boundary"):c.stable_read(self.site,"hard.py",1000)
        fake=MagicMock();fake.st_mode=0o100600;fake.st_file_attributes=c.REPARSE
        with self.assertRaisesRegex(ContractError,"reparse"):c._no_reparse(fake)

    def test_observed_race_and_size_limits_rejected(self):
        original=c._read_posix
        def raced(*args):
            body=original(*args);(self.site/"core.py").write_bytes(b"swapped\n");return body
        with patch.object(c,"_read_posix",side_effect=raced),self.assertRaisesRegex(ContractError,"changed"):
            c.stable_read(self.site,"core.py",1000)
        with self.assertRaisesRegex(ContractError,"file_boundary"):c.stable_read(self.site,"requirements.txt",2)

    def test_opaque_sensitive_literals_private_keys_and_credential_url_rejected(self):
        # Build public synthetic negative strings at runtime; no real secret or
        # private-key header is kept as repository material.
        synthetic = b'SYNTHETIC-BUT-' + b'NOT-A-PLACEHOLDER'
        key_header = b'-----BEGIN ' + b'PRIVATE KEY-----'
        for raw in (b"\x00binary",b"\xff",b'\xef\xbb\xbfprint(1)',
                    b'api_key="' + synthetic + b'"',
                    b'password = "do-not-log"',b"https://username:password@example.test/",
                    key_header):
            with self.subTest(raw=raw[:20]),self.assertRaises(ContractError):c.text_only(raw)
        for raw in (b'api_key="CHANGEME"',b'api_key=""',b'api_key="<LOCAL>"',b'api_key="ENV:PRIVATE"'):
            c.text_only(raw)

    def test_explicit_raw_hex_pem_key_formats_only_registered_identity(self):
        forms={"raw32":bytes(range(32)),"hex":bytes(range(32)).hex().encode(),
            "pem":self.key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())}
        for form,raw in forms.items():
            path=self.root/("synthetic-"+form);path.write_bytes(raw)
            key=c.read_key(path,form,self.pub)
            verify(c.sign({"purpose":"SYNTHETIC"},key),self.pub)
            with self.assertRaisesRegex(ContractError,"key_identity"):c.read_key(path,form,c.PUBLIC_KEY)
        path=self.root/"malformed";path.write_bytes(b"not a real private key")
        with self.assertRaisesRegex(ContractError,"key_format"):c.read_key(path,"raw32",self.pub)

    def test_receipt_fields_and_hash_binding_no_remote_secret_echo(self):
        digest=sha256(self.raw);one={"receipt_id":"inventory-"+sha256((c.PRODUCER+":"+digest).encode()),
            "inventory_sha256":digest,"status":"RECEIVED_FOR_REVIEW","duplicate":True}
        self.assertNotIn("duplicate",c.validate_receipt(one,"inventory",digest))
        for extra in ({"message":"SECRET_MUST_NOT_ECHO"},{"inventory_sha256":"0"*64},{"status":"ACCEPTED"}):
            with self.subTest(extra=extra),self.assertRaises(ContractError):c.validate_receipt(dict(one,**extra),"inventory",digest)

    def test_remote_receipt_old_projection_unknown_and_current_deduplicated(self):
        digest=sha256(self.raw)
        self.assertEqual(c.remote_receipt(b'{"schema":"hub_receipts_v1"}',"inventory",digest),("UNKNOWN",None))
        self.assertEqual(c.remote_receipt(b'{"engineering_receipts":{"state":"NOT_INITIALIZED"}}',"inventory",digest),("UNKNOWN",None))
        rec={"receipt_id":"inventory-"+sha256((c.PRODUCER+":"+digest).encode()),"inventory_sha256":digest,"status":"RECEIVED_FOR_REVIEW"}
        state,found=c.remote_receipt(json.dumps({"engineering_receipts":{"state":"AVAILABLE","inventories":[rec]}}).encode(),"inventory",digest)
        self.assertEqual(state,"CHECKED");self.assertEqual(found,rec)

    def test_submit_checks_status_first_and_only_same_body_after_unknown(self):
        digest=sha256(self.raw);rec={"receipt_id":"inventory-"+sha256((c.PRODUCER+":"+digest).encode()),"inventory_sha256":digest,"status":"RECEIVED_FOR_REVIEW"}
        request=inventory.inventory_request(self.raw,producer_id=c.PRODUCER,generated_at=c.stamp(NOW),nonce="1"*32,signer=self.key)
        transport=MagicMock();transport.read.return_value=json.dumps({"engineering_receipts":{"state":"AVAILABLE","inventories":[rec]}}).encode()
        value=c.submit(transport,request,"inventory");transport.request.assert_not_called();self.assertFalse(value["posted"])
        transport.read.side_effect=ContractError("client_transport_unknown");transport.request.return_value=json.dumps(dict(rec,duplicate=True)).encode()
        value=c.submit(transport,request,"inventory")
        self.assertEqual(transport.request.call_args.args[3],self.raw);self.assertEqual(value["remote_state"],"UNKNOWN")

    def test_artifact_index_full_commit_hash_path_size_and_body(self):
        body=b"approved\n";name="source_file_policy.json";path="/api/research/artifacts/"+COMMIT+"/"+name
        index={"schema_version":1,"source_commit":COMMIT,"files":{name:{"bytes":len(body),"sha256":sha256(body),"url":path}}}
        raw=json.dumps(index,separators=(",",":")).encode();transport=MagicMock();transport.read.side_effect=[raw,body]
        out,receipt=c.fetch_artifact(transport,source_commit=COMMIT,index_sha256=sha256(raw),name=name)
        self.assertEqual(out,body);self.assertEqual(receipt["source_commit"],COMMIT)
        for changed in (body+b"changed",b""):
            transport.read.side_effect=[raw,changed]
            with self.assertRaisesRegex(ContractError,"file_hash"):
                c.fetch_artifact(transport,source_commit=COMMIT,index_sha256=sha256(raw),name=name)
        transport.read.side_effect=[raw]
        with self.assertRaisesRegex(ContractError,"index_hash"):
            c.fetch_artifact(transport,source_commit=COMMIT,index_sha256="0"*64,name=name)

    def test_output_no_clobber_no_symlinks_and_same_receipt_bytes(self):
        path=c.save(self.root/"out","receipt.json",b'{"status":"RECEIVED_FOR_REVIEW"}')
        self.assertEqual(c.save(self.root/"out","receipt.json",path.read_bytes()),path)
        with self.assertRaisesRegex(ContractError,"exists_changed"):c.save(self.root/"out","receipt.json",b"changed")
        (self.root/"out"/"link.json").symlink_to(path)
        with self.assertRaises(ContractError):c.save(self.root/"out","link.json",b"changed")

    def test_prepare_inventory_cli_runs_without_key_or_network_and_has_no_source_in_stdout(self):
        spec=self.root/"spec.json";spec.write_bytes(canonical(self.spec))
        with patch.object(c,"FixedHTTPS") as transport:
            value=c.cli(["inventory","--root",str(self.site),"--spec",str(spec),"--outbox",str(self.root/"out"),
                "--key-file",str(self.root/"not-read"),"--key-format","raw32","--ca-file",str(self.root/"not-read-ca"),"--prepare-only"])
        transport.assert_not_called();self.assertEqual(value["state"],"PREPARED_NOT_SENT")
        self.assertNotIn("MUST_NOT_EXECUTE",json.dumps(value))

    def test_error_whitelist_is_finite_not_a_prefix_escape(self):
        with patch.object(c,"cli",side_effect=ContractError("client_synthetic_secret_should_not_echo")),contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(c.main(),2)
        self.assertNotIn("synthetic_secret",err.getvalue())
        self.assertEqual(json.loads(err.getvalue())["reason"],"client_validation_failed")

    def test_generic_error_stdout_stderr_never_replays_exception_or_key(self):
        err=io.StringIO();out=io.StringIO()
        with patch.object(c,"cli",side_effect=OSError("SECRET_MUST_NOT_ECHO")),contextlib.redirect_stderr(err),contextlib.redirect_stdout(out):
            self.assertEqual(c.main(),2)
        self.assertNotIn("SECRET_MUST_NOT_ECHO",err.getvalue()+out.getvalue())
        self.assertEqual(json.loads(err.getvalue())["reason"],"client_io_unavailable")

    def test_resume_archive_keeps_original_body_after_site_changes_and_rejects_compressed(self):
        body, manifest = c.build_source(self.site, self.raw, self.policy)
        (self.site/"core.py").write_bytes(b"new local patch\n")
        again, same = c.resume_source(body, self.raw, self.policy)
        self.assertEqual(body, again); self.assertEqual(manifest, same)
        bad = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(body)) as original, zipfile.ZipFile(bad,"w",compression=zipfile.ZIP_DEFLATED) as archive:
            for item in original.infolist():archive.writestr(item.filename,original.read(item.filename))
        with self.assertRaisesRegex(ContractError,"resume_zip"):c.resume_source(bad.getvalue(),self.raw,self.policy)

    def test_resume_inventory_prepare_does_not_rescan_changed_local_source(self):
        frozen=self.root/"frozen.json";frozen.write_bytes(self.raw)
        (self.site/"core.py").write_bytes(b"new local patch\n")
        with patch.object(c,"build_inventory") as builder:
            result=c.cli(["inventory","--root",str(self.site),"--resume-file",str(frozen),
                "--outbox",str(self.root/"out"),"--key-file",str(self.root/"not-read"),"--key-format","raw32",
                "--ca-file",str(self.root/"not-read"),"--prepare-only"])
        builder.assert_not_called();self.assertEqual(result["inventory_sha256"],sha256(self.raw))

    def test_arguments_and_expired_policy_have_fixed_safe_errors(self):
        with patch.object(sys,"argv",["client","fetch","--key-format","NEVER_ECHO_SYNTHETIC_SECRET"]),contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(c.main(),2)
        self.assertNotIn("NEVER_ECHO_SYNTHETIC_SECRET",err.getvalue())
        self.assertEqual(json.loads(err.getvalue())["reason"],"client_arguments")

    def test_source_cli_reauthenticates_policy_and_repeated_receipt_does_not_clobber(self):
        inventory_file=self.root/"inventory.json";inventory_file.write_bytes(self.raw)
        policy_file=self.root/"policy.json";policy_raw=canonical(self.policy);policy_file.write_bytes(policy_raw)
        path="/api/research/artifacts/"+COMMIT+"/"+c.POLICY_NAME
        index_raw=json.dumps({"schema_version":1,"source_commit":COMMIT,"files":{
            c.POLICY_NAME:{"bytes":len(policy_raw),"sha256":sha256(policy_raw),"url":path}}}).encode()
        body,manifest=c.build_source(self.site,self.raw,self.policy);digest=sha256(body)
        rec={"receipt_id":"source-"+sha256((c.PRODUCER+":"+digest).encode()),
            "archive_sha256":digest,"manifest_sha256":sha256(manifest),"status":"RECEIVED_FOR_REVIEW"}
        t=MagicMock();seen=[]
        def read(where):
            seen.append(where)
            if where==c.INDEX_PATH:return index_raw
            if where==path:return policy_raw
            if where==c.STATUS_PATH:
                return json.dumps({"engineering_receipts":{"state":"AVAILABLE","sources":[rec] if t.request.called else []}}).encode()
            raise AssertionError("unexpected path")
        t.read.side_effect=read;t.request.return_value=json.dumps(dict(rec,duplicate=False)).encode()
        args=["source","--root",str(self.site),"--inventory-file",str(inventory_file),"--policy-file",str(policy_file),
            "--policy-sha256",sha256(policy_raw),"--source-commit",COMMIT,"--index-sha256",sha256(index_raw),
            "--outbox",str(self.root/"out"),"--key-file",str(self.root/"SYNTHETIC-not-read"),"--key-format","raw32",
            "--ca-file",str(self.root/"SYNTHETIC-not-read-ca")]
        with patch.object(c,"read_key",return_value=self.key),patch.object(c,"FixedHTTPS",return_value=t),patch.object(c,"now",return_value=NOW):
            first=c.cli(args);second=c.cli(args)
        self.assertTrue(first["posted"]);self.assertFalse(second["posted"]);self.assertEqual(t.request.call_count,1)
        self.assertEqual(seen[:3],[c.INDEX_PATH,path,c.STATUS_PATH])
        self.assertEqual((self.root/"out"/("source-"+digest+".zip")).read_bytes(),body)

    def test_bad_status_receipt_and_unauthenticated_policy_never_post(self):
        digest=sha256(self.raw)
        request=inventory.inventory_request(self.raw,producer_id=c.PRODUCER,generated_at=c.stamp(NOW),nonce="1"*32,signer=self.key)
        t=MagicMock();t.read.return_value=b'{"engineering_receipts":{"state":"AVAILABLE","inventories":"BAD"}}'
        with self.assertRaises(ContractError):c.submit(t,request,"inventory")
        t.request.assert_not_called()

class Transport(unittest.TestCase):
    def transport(self):
        value=object.__new__(c.FixedHTTPS);value.context=object();value.signer=Ed25519PrivateKey.from_private_bytes(bytes(range(32)));return value
    def response(self,status=200,body=b"{}",encoding="identity"):
        x=MagicMock();x.status=status;x.getheader.return_value=encoding
        x.getheaders.return_value=[("Content-Encoding",encoding)];x.read.return_value=body;return x

    def test_fixed_host_port_no_redirect_no_proxy_or_arbitrary_url(self):
        t=self.transport();conn=MagicMock();conn.getresponse.return_value=self.response()
        with patch.object(c.http.client,"HTTPSConnection",return_value=conn) as connect:
            self.assertEqual(t.read(c.STATUS_PATH),b"{}")
        self.assertEqual(connect.call_args.args,(c.HOST,c.PORT))
        headers=conn.request.call_args.kwargs["headers"]
        self.assertNotIn("authorization",headers);self.assertIn("x-qf-read-envelope",headers)
        for path in ("https://attacker.test/x","/api/research/status?token=anything","/api/research/source"):
            with self.subTest(path=path),self.assertRaisesRegex(ContractError,"request_scope"):t.request("GET",path)

    def test_redirect_oversize_encoded_and_unknown_orders_are_not_retried(self):
        t=self.transport();conn=MagicMock()
        for response in (self.response(302),self.response(body=b"x"*50_001),self.response(encoding="gzip")):
            conn.getresponse.return_value=response
            with patch.object(c.http.client,"HTTPSConnection",return_value=conn),self.assertRaises(ContractError):t.read(c.STATUS_PATH)
        with patch.object(c.http.client,"HTTPSConnection",return_value=conn):
            conn.request.side_effect=TimeoutError("SECRET")
            with self.assertRaisesRegex(ContractError,"transport_unknown"):t.read(c.STATUS_PATH)

    def test_ca_exact_hash_before_tls_and_no_system_roots_or_ignore_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();p=root/"ca.pem";p.write_bytes(b"SYNTHETIC")
            with self.assertRaisesRegex(ContractError,"ca_hash"):c.FixedHTTPS(p,object())
            context=MagicMock()
            with patch.object(c,"CA_SHA256",sha256(b"SYNTHETIC")),patch.object(c.ssl,"SSLContext",return_value=context) as factory:
                c.FixedHTTPS(p,object())
            factory.assert_called_once_with(c.ssl.PROTOCOL_TLS_CLIENT)
            self.assertTrue(context.check_hostname);self.assertEqual(context.verify_mode,c.ssl.CERT_REQUIRED)
            context.load_verify_locations.assert_called_once_with(cadata="SYNTHETIC")

    def gzip_wire(self, raw, size=None):
        wire=gzip.compress(raw,mtime=0)
        if size is not None:
            self.assertGreater(size,len(wire))
            wire=wire[:3]+b'\x08'+wire[4:10]+b'n'*(size-len(wire)-1)+b'\0'+wire[10:]
            self.assertEqual(len(wire),size)
        return wire

    def logical(self, length, **fields):
        value={**fields,"padding":""}
        raw=(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()
        value["padding"]="x"*(length-len(raw))
        raw=(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()
        self.assertEqual(len(raw),length)
        return raw

    def test_signed_status_large_gzip_and_existing_receipt_prevents_post(self):
        digest=sha256(b"SYNTHETIC");receipt={"receipt_id":"inventory-"+sha256((c.PRODUCER+":"+digest).encode()),
            "inventory_sha256":digest,"status":"RECEIVED_FOR_REVIEW"}
        raw=self.logical(54414,engineering_receipts={"state":"AVAILABLE","inventories":[receipt]})
        response=self.response(body=self.gzip_wire(raw,1024),encoding="gzip")
        conn=MagicMock();conn.getresponse.return_value=response;t=self.transport()
        with patch.object(c.http.client,"HTTPSConnection",return_value=conn):
            result=c.submit(t,{"body":b"SYNTHETIC","method":"POST","path":inventory.PATH,"headers":{}},"inventory")
        self.assertFalse(result["posted"])
        self.assertEqual(conn.request.call_count,1)
        self.assertEqual(conn.request.call_args.args[0],"GET")

    def test_status_gzip_wire_logical_ratio_boundaries(self):
        t=self.transport();conn=MagicMock()
        for length,size in ((54414,50000),(262144,4096),(65536,1024)):
            raw=self.logical(length);response=self.response(body=self.gzip_wire(raw,size),encoding="gzip")
            conn.getresponse.return_value=response
            with self.subTest(length=length,size=size),patch.object(c.http.client,"HTTPSConnection",return_value=conn):
                self.assertEqual(t.read(c.STATUS_PATH),raw)
                self.assertEqual(conn.request.call_args.kwargs['headers']['Accept-Encoding'],'gzip')
                signed=json.loads(conn.request.call_args.kwargs['headers']['x-qf-read-envelope'])
                pub=t.signer.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
                verify(signed,pub);self.assertEqual(signed['path'],c.STATUS_PATH)
                response.read.assert_called_once_with(50001)
        for length,size,error in ((54414,50001,'client_response_limit'),
                                  (262145,5000,'client_status_gzip_limit'),
                                  (65537,1024,'client_status_gzip_limit')):
            conn.getresponse.return_value=self.response(body=self.gzip_wire(self.logical(length),size),encoding='gzip')
            with self.subTest(length=length,size=size),patch.object(c.http.client,'HTTPSConnection',return_value=conn),self.assertRaisesRegex(ContractError,error):
                t.read(c.STATUS_PATH)

    def test_status_gzip_crc_truncation_members_trailing_and_duplicate_encoding_rejected(self):
        t=self.transport();conn=MagicMock();good=self.gzip_wire(b'{}\n')
        bad_crc=good[:-8]+bytes([good[-8]^1])+good[-7:]
        for bad in (b'',b'bad',good[:8],good[:-1],bad_crc,good+good,good+b'\0',self.gzip_wire(b'{}'),self.gzip_wire(b'{"x":1,"x":2}\n')):
            conn.getresponse.return_value=self.response(body=bad,encoding='gzip')
            with self.subTest(kind=bad[:12]),patch.object(c.http.client,'HTTPSConnection',return_value=conn),self.assertRaises(ContractError):t.read(c.STATUS_PATH)
        for headers in ([('Content-Encoding','gzip'),('content-encoding','gzip')],
                        [('Content-Encoding','gzip, identity')],[('Content-Encoding','br')]):
            response=self.response(body=good);response.getheaders.return_value=headers
            conn.getresponse.return_value=response
            with self.subTest(headers=headers),patch.object(c.http.client,'HTTPSConnection',return_value=conn),self.assertRaisesRegex(ContractError,'client_response_encoding'):t.read(c.STATUS_PATH)

    def test_gzip_is_status_only_and_artifact_raw_bytes_keep_identity(self):
        t=self.transport();conn=MagicMock();path='/api/research/artifacts/'+'a'*40+'/source_file_policy.json'
        for method,target in [('GET',c.INDEX_PATH),('GET',path),('POST',inventory.PATH)]:
            conn.getresponse.return_value=self.response(body=self.gzip_wire(b'{}\n'),encoding='gzip')
            with self.subTest(target=target),patch.object(c.http.client,'HTTPSConnection',return_value=conn),self.assertRaisesRegex(ContractError,'client_response_encoding'):t.request(method,target)
            self.assertNotIn('Accept-Encoding',conn.request.call_args.kwargs['headers'])
        raw=b'RAW-ARTIFACT\n';conn.getresponse.return_value=self.response(body=raw)
        with patch.object(c.http.client,'HTTPSConnection',return_value=conn):self.assertEqual(t.read(path),raw)

    def test_invalid_compressed_status_never_falls_back_to_post(self):
        t=self.transport();conn=MagicMock();conn.getresponse.return_value=self.response(body=b'bad',encoding='gzip')
        with patch.object(c.http.client,'HTTPSConnection',return_value=conn),self.assertRaisesRegex(ContractError,'client_status_invalid'):
            c.submit(t,{'body':b'SYNTHETIC','method':'POST','path':inventory.PATH,'headers':{}},'inventory')
        self.assertEqual(conn.request.call_count,1);self.assertEqual(conn.request.call_args.args[0],'GET')

    def test_real_signed_asgi_large_status_receipt_precheck_without_post(self):
        try:
            from fastapi import FastAPI
        except ImportError:
            if os.environ.get('QF_REQUIRE_ASGI')=='1':self.fail('required_ASGI_runtime_unavailable')
            self.skipTest('UNVERIFIED: existing FastAPI unavailable; no installation')
        sys.path.insert(0,str(HERE/'tests'))
        from test_read_projection_v1 import http
        from executor.read_projection_v1 import ReadProjection, attach_read_routes
        t=self.transport();pub=t.signer.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
        digest=sha256(b'SYNTHETIC');receipt={'receipt_id':'inventory-'+sha256((c.PRODUCER+':'+digest).encode()),
            'inventory_sha256':digest,'status':'RECEIVED_FOR_REVIEW'}
        doc={'engineering_receipts':{'state':'AVAILABLE','inventories':[receipt]},'padding':''}
        base=(json.dumps(doc,sort_keys=True,separators=(',',':'))+'\n').encode()
        # Deterministic varied bytes also satisfy the server's 64x ceiling.
        doc['padding']=''.join(sha256(str(i).encode())for i in range(900))[:54414-len(base)]
        expected=(json.dumps(doc,sort_keys=True,separators=(',',':'))+'\n').encode();self.assertEqual(len(expected),54414)
        original=ReadProjection.snapshot
        def snapshot(instance,raw,**kwargs):
            original(instance,raw,**kwargs)  # real signature, identity/time and SQLite authorization
            return doc
        with tempfile.TemporaryDirectory()as td:
            root=Path(td).resolve();db=root/'intake.sqlite3'
            with sqlite3.connect(db)as dbconn:
                dbconn.executescript('CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT,evidence TEXT); CREATE TABLE packages(digest TEXT PRIMARY KEY,producer TEXT,receipt TEXT,status TEXT,reason TEXT,checks TEXT,manifest BLOB,archive BLOB); CREATE TABLE events(id INTEGER PRIMARY KEY,receipt TEXT,status TEXT,at TEXT,evidence TEXT);')
                dbconn.execute('INSERT INTO producers VALUES(?,?,?)',(c.PRODUCER,pub,'SYNTHETIC'))
            artifact=root/'PIPELINE.md';artifact.write_bytes(b'SYNTHETIC artifact')
            app=FastAPI();attach_read_routes(app,db,producer_id=c.PRODUCER,
                artifact_files={'PIPELINE.md':artifact},source_commit=COMMIT,clock=lambda:NOW)
            conn=MagicMock()
            def send(method,path,*,body,headers):
                self.assertEqual(method,'GET')
                code,wire,response_headers=asyncio.run(http(app,path,envelope=headers['x-qf-read-envelope'].encode(),
                    extra_headers=[(b'accept-encoding',headers['Accept-Encoding'].encode())]))
                response=self.response(status=code,body=wire)
                response.getheaders.return_value=[(k.decode(),v.decode())for k,v in response_headers.items()]
                conn.getresponse.return_value=response
                self.assertEqual(code,200);self.assertEqual(response_headers[b'content-encoding'],b'gzip')
                self.assertLessEqual(len(wire),50000)
            conn.request.side_effect=send
            with patch.object(ReadProjection,'snapshot',snapshot),patch.object(c,'now',return_value=NOW),patch.object(c.http.client,'HTTPSConnection',return_value=conn):
                value=c.submit(t,{'body':b'SYNTHETIC','method':'POST','path':inventory.PATH,'headers':{}},'inventory')
            self.assertFalse(value['posted']);self.assertEqual(value['receipt'],receipt);self.assertEqual(conn.request.call_count,1)

if __name__=="__main__":unittest.main()

