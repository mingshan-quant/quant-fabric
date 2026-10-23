"""Full CLI against real synthetic storage/Ed25519 boundaries; no HTTP."""
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import subprocess
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import engineering_client_v1 as c
from producer import engineering_inventory_v1 as inv
from producer.contract_v1 import ContractError,canonical,sha256,strict_json
from executor.engineering_inventory_v1 import InventoryReviewReceiver
from executor.engineering_policy_v1 import PolicySourceReceiver
from executor.read_projection_v1 import ReadProjection,engineering_receipts
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
NOW=datetime(2026,10,23,12,tzinfo=timezone.utc)
COMMIT="b"*40

class Wire:
    def __init__(self,root,key,policy):
        self.root=root;self.key=key;self.policy=policy;self.posts=0;self.lose_ack=False
        self.public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
        self.db=root/"intake.sqlite3"
        conn=sqlite3.connect(self.db)
        conn.executescript("""CREATE TABLE producers(producer TEXT,pubkey TEXT);
        CREATE TABLE packages(digest TEXT,receipt TEXT,status TEXT,reason TEXT,checks TEXT,manifest TEXT,producer TEXT);
        CREATE TABLE events(id INTEGER,receipt TEXT,status TEXT,at TEXT,evidence TEXT);""")
        conn.execute("INSERT INTO producers VALUES(?,?)",(c.PRODUCER,self.public));conn.commit();conn.close()
        self.projection=ReadProjection(self.db,clock=lambda:NOW)
        self.directory=root/"engineering"
        self.inventory=InventoryReviewReceiver(self.directory,lambda _:self.public,producer_id=c.PRODUCER,clock=lambda:NOW)
        self.set_policy(policy)
    def set_policy(self,policy):
        self.policy=policy
        self.source=PolicySourceReceiver(self.directory,lambda _:self.public,canonical(policy),
            source_commit=policy["source_commit"],clock=lambda:NOW)
    def index(self):
        p="/api/research/artifacts/"+self.policy["source_commit"]+"/"+c.POLICY_NAME
        body=canonical(self.policy)
        return json.dumps({"schema_version":1,"source_commit":self.policy["source_commit"],
            "file_authentication":"registered_producer_signed_GET","files":{
                c.POLICY_NAME:{"bytes":len(body),"sha256":sha256(body),"url":p}}}).encode()
    def read(self,path):
        envelope=c.build_read_envelope(producer_id=c.PRODUCER,path=path,
            generated_at=c.stamp(NOW),nonce="a"*32,private_key=self.key)
        raw=canonical(envelope)
        if path==c.STATUS_PATH:
            view=self.projection.snapshot(raw)
            view["engineering_receipts"]=engineering_receipts(self.directory,c.PRODUCER)
            return json.dumps(view,ensure_ascii=False,allow_nan=False).encode()
        self.projection.authenticate(raw,path)
        if path==c.INDEX_PATH:return self.index()
        if path=="/api/research/artifacts/"+self.policy["source_commit"]+"/"+c.POLICY_NAME:return canonical(self.policy)
        raise ContractError("client_http_rejected")
    def request(self,method,path,headers,body):
        self.posts+=1
        header=headers[inv.HEADER].encode()
        if path==inv.PATH:result=self.inventory.receive(header,body)
        elif path==c.SOURCE_PATH:result=self.source.receive(header,body)
        else:raise AssertionError("wrong scope")
        if self.lose_ack:self.lose_ack=False;raise ContractError("client_transport_unknown")
        return json.dumps(result).encode()

class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve()
        self.site=self.root/"site";self.site.mkdir();(self.site/"core.py").write_bytes(b"print('SYNTHETIC')\n")
        self.key=Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        self.spec={"source_version":"SYNTHETIC-1","files":[{"path":"core.py","role":"code","version":"SYNTHETIC-1"}],
            "entrypoints":[{"path":"core.py","requires":[]}],"runtime_dependencies":[{"name":"python","version":"3.11.15"}]}
        self.specpath=self.root/"spec.json";self.specpath.write_bytes(canonical(self.spec))
        self.raw=c.build_inventory(self.site,canonical(self.spec))
        self.policy={"schema_version":1,"policy_state":"AWAITING_INVENTORY","producer_id":c.PRODUCER,
            "source_commit":COMMIT,"inventory_sha256":"","generated_at":"2026-10-23T11:42:06Z",
            "expires_at":"2026-10-30T11:42:06Z","files":{},"entrypoints":[]}
        self.wire=Wire(self.root,self.key,self.policy)
        self.base=["--outbox",str(self.root/"out"),"--key-file",str(self.root/"SYNTHETIC-key-not-read"),
            "--key-format","raw32","--ca-file",str(self.root/"SYNTHETIC-ca-not-read")]
    def tearDown(self):self.temp.cleanup()
    def cli(self,args):
        with patch.object(c,"read_key",return_value=self.key),patch.object(c,"FixedHTTPS",return_value=self.wire),patch.object(c,"now",return_value=NOW):
            return c.cli(args+self.base)
    def freeze(self,raw=None,commit=COMMIT):
        raw=self.raw if raw is None else raw
        policy={**self.policy,"policy_state":"FROZEN_BY_MAIN","source_commit":commit,"inventory_sha256":sha256(raw),
            "files":{"core.py":"code"},"entrypoints":["core.py"]}
        self.wire.set_policy(policy)
        directory=self.root/("stage-"+commit[0]);directory.mkdir(exist_ok=True)
        path=directory/"source_file_policy.json";path.write_bytes(canonical(policy))
        return policy,path
    def source_args(self,policy,path,raw=None):
        inventory=path.parent/"inventory.json";inventory.write_bytes(self.raw if raw is None else raw)
        return ["source","--root",str(self.site),"--inventory-file",str(inventory),
            "--policy-file",str(path),"--policy-sha256",sha256(canonical(policy)),
            "--source-commit",policy["source_commit"],"--index-sha256",sha256(self.wire.index())]

    def test_lost_post_ack_status_finds_actual_inventory_same_digest_no_second_post(self):
        self.wire.lose_ack=True
        with self.assertRaisesRegex(ContractError,"transport_unknown"):
            self.cli(["inventory","--root",str(self.site),"--spec",str(self.specpath)])
        self.assertEqual(self.wire.posts,1)
        file=self.root/"out"/("inventory-"+sha256(self.raw)+".json")
        result=self.cli(["inventory","--root",str(self.site),"--resume-file",str(file)])
        self.assertFalse(result["posted"]);self.assertEqual(self.wire.posts,1)
        self.assertEqual(result["receipt"]["inventory_sha256"],sha256(self.raw))


    def test_lost_source_ack_is_found_from_engineering_projection_before_retransmit(self):
        self.cli(["inventory","--root",str(self.site),"--spec",str(self.specpath)])
        policy,path=self.freeze();self.wire.lose_ack=True
        args=self.source_args(policy,path)
        with self.assertRaisesRegex(ContractError,"transport_unknown"):self.cli(args)
        self.assertEqual(self.wire.posts,2)
        result=self.cli(args)
        self.assertFalse(result["posted"]);self.assertEqual(self.wire.posts,2)
        self.assertEqual(len(engineering_receipts(self.wire.directory,c.PRODUCER)["sources"]),1)

    def test_inventory_pending_policy_not_approval_then_frozen_full_source_and_feedback(self):
        self.cli(["inventory","--root",str(self.site),"--spec",str(self.specpath)])
        self.assertIsNone(self.wire.source.receiver)
        policy,path=self.freeze()
        one=self.cli(self.source_args(policy,path));two=self.cli(self.source_args(policy,path))
        self.assertTrue(one["posted"]);self.assertFalse(two["posted"])
        self.assertEqual(self.wire.posts,2)
        feedback=self.cli(["feedback"])
        raw=(self.root/"out"/("feedback-"+feedback["sha256"]+".json")).read_bytes()
        view=json.loads(raw)
        self.assertEqual(view["engineering_receipts"]["state"],"AVAILABLE")
        self.assertEqual(len(view["engineering_receipts"]["inventories"]),1)
        self.assertEqual(len(view["engineering_receipts"]["sources"]),1)

    def test_main_fixed_policy_missing_actual_inventory_rejects_even_valid_source_signature(self):
        policy,_=self.freeze()
        body,manifest=c.build_source(self.site,self.raw,policy)
        request=c.source_request(body,manifest,self.key,generated_at=c.stamp(NOW),nonce="1"*32)
        with self.assertRaisesRegex(ContractError,"inventory_unavailable"):
            self.wire.source.receive(request["headers"][inv.HEADER].encode(),body)

    def test_forged_old_inventory_hash_with_new_source_bytes_rejected_server_side(self):
        self.cli(["inventory","--root",str(self.site),"--spec",str(self.specpath)])
        policy,_=self.freeze()
        (self.site/"core.py").write_bytes(b"changed real patch\n")
        newraw=c.build_inventory(self.site,canonical(self.spec))
        fake={**policy,"inventory_sha256":sha256(newraw)}
        body,manifest=c.build_source(self.site,newraw,fake)
        m=strict_json(manifest);m["base_source_set_sha256"]=sha256(self.raw);manifest=canonical(m)
        rebuilt=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(body)) as z,zipfile.ZipFile(rebuilt,"w") as out:
            for item in z.infolist():out.writestr(item,manifest if item.filename=="SOURCE_MANIFEST.json" else z.read(item.filename))
        request=c.source_request(rebuilt.getvalue(),manifest,self.key,generated_at=c.stamp(NOW),nonce="2"*32)
        with self.assertRaisesRegex(ContractError,"inventory_content_binding"):
            self.wire.source.receive(request["headers"][inv.HEADER].encode(),rebuilt.getvalue())

    def test_new_patch_new_inventory_forward_policy_preserves_old_receipts(self):
        self.cli(["inventory","--root",str(self.site),"--spec",str(self.specpath)])
        policy,path=self.freeze();one=self.cli(self.source_args(policy,path))
        (self.site/"core.py").write_bytes(b"actual later patch\n")
        newraw=c.build_inventory(self.site,canonical(self.spec))
        with self.assertRaisesRegex(ContractError,"changed_since_inventory"):self.cli(self.source_args(policy,path))
        self.cli(["inventory","--root",str(self.site),"--spec",str(self.specpath)])
        nextpolicy,nextpath=self.freeze(newraw,"c"*40);two=self.cli(self.source_args(nextpolicy,nextpath,newraw))
        self.assertNotEqual(one["receipt"]["receipt_id"],two["receipt"]["receipt_id"])
        view=engineering_receipts(self.wire.directory,c.PRODUCER)
        self.assertEqual(len(view["inventories"]),2);self.assertEqual(len(view["sources"]),2)

    def test_template_commit_placeholder_fails_materialization_is_required(self):
        value={**self.policy,"source_commit":"BUILD_MATERIALIZES_ACTUAL_COMMIT"}
        with self.assertRaisesRegex(ContractError,"policy_commit"):
            PolicySourceReceiver(self.root/"unused",lambda _:self.wire.public,canonical(value),source_commit=COMMIT,clock=lambda:NOW)

    def test_zip_bootstrap_has_all_portable_dependencies_and_cli_help_without_site_packages(self):
        archive=self.root/"client.zip"
        names=["producer/__init__.py","producer/contract_v1.py","producer/engineering_inventory_v1.py",
            "producer/pairing_client_v1.py","producer/engineering_client_v1.py","producer/market_compatibility_v1.py"]
        here=Path(__file__).resolve().parents[1]
        with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for name in names:z.writestr(name,(here/name).read_bytes())
        self.assertLess(archive.stat().st_size,50000)
        script="import sys;sys.path.insert(0,"+repr(str(archive))+");import runpy;runpy.run_module('producer.engineering_client_v1',run_name='__main__')"
        run=subprocess.run([sys.executable,"-S","-c",script,"--help"],capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr);self.assertIn("compat-refresh",run.stdout)

if __name__=="__main__":unittest.main()

