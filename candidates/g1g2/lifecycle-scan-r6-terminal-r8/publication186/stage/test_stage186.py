"""Scratch-only tests: no SSH, service, network, or production target."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("stager", HERE / "main_stage186.py")
stager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stager)
ROOT = next(p for p in HERE.parents if p.name == "g1g2-ascent-20260926")
OLD = ROOT / "factory-governance-sop219-20261009/budget100-continuation/adoption-handoff-20261010/stage_files.py"
PREFLIGHT = ROOT / "r10-r2-business-continuation-20261010/windows-adoption/stage174-minimal-r2/stage174.py"


class Stage(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.target = self.base / "nested" / "target"
        code = stager.build_remote(OLD.read_bytes(), PREFLIGHT.read_bytes())
        self.assertEqual(code.count("TARGET=" + repr(stager.TARGET)), 1)
        self.code = code.replace("TARGET=" + repr(stager.TARGET), "TARGET=" + repr(str(self.target)))

    def row(self, name="a/file", raw=b"fixed source\n"):
        return {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "base64": base64.b64encode(raw).decode()}

    def run_rows(self, rows):
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-c", self.code],
                              input=json.dumps(rows).encode(), capture_output=True, timeout=5)

    def test_exact_repeat(self):
        for _ in range(2):
            self.assertEqual(self.run_rows([self.row()]).returncode, 0)
        self.assertEqual((self.target / "a/file").read_bytes(), b"fixed source\n")

    def test_bad_hash_no_root(self):
        row = self.row(); row["sha256"] = "0" * 64
        self.assertNotEqual(self.run_rows([row]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_traversal_no_root(self):
        self.assertNotEqual(self.run_rows([self.row("../escape")]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_duplicate_no_root(self):
        self.assertNotEqual(self.run_rows([self.row(), self.row()]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_symlink_parent_no_write(self):
        outside = self.base / "outside"; outside.mkdir()
        (self.base / "nested").symlink_to(outside, target_is_directory=True)
        self.assertNotEqual(self.run_rows([self.row()]).returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])

    def test_foreign_content_preserved(self):
        self.target.mkdir(parents=True, mode=0o700)
        (self.target / "x").write_bytes(b"old")
        self.assertNotEqual(self.run_rows([self.row("x")]).returncode, 0)
        self.assertEqual((self.target / "x").read_bytes(), b"old")

    def test_old_writer_pin(self):
        with self.assertRaises(ValueError):
            stager.build_remote(OLD.read_bytes() + b"\n", PREFLIGHT.read_bytes())



import ast
import io
import types
from unittest.mock import patch

def module(name):
    path = HERE / name
    obj = types.ModuleType(name)
    obj.__file__ = str(path)
    exec(compile(path.read_bytes(), str(path), 'exec'), obj.__dict__)
    return obj

class Boundaries(Stage):
    # Only new bindings and selected original R2 counterexamples are replayed.
    def test_parent_collision_preflight(self):
        self.assertNotEqual(self.run_rows([self.row('a'), self.row('a/b')]).returncode, 0)
        self.assertFalse(self.target.exists())

    def test_target_is186_publisher_root(self):
        sup = module('orchestration/run_publication186.py')
        self.assertEqual(stager.TARGET, str(sup.HUB))
        self.assertEqual(sup.PUBLISHER_SHA, '166d5abdd6c1fd84cf9a2d722f133350f8b964ce901ed0f806370e722f163732')
        self.assertEqual(sup.SUBSET_SHA, '115ab808ae6040b3c36ecf9ae41dc20ef9f832a04884a20ac5f864b92cfd8602')

    def test_stager_literal_delta_only(self):
        relation = json.loads((HERE / 'SOURCE_RELATION.json').read_text())
        original = Path(relation['sources']['stager']['path']).read_text()
        expected = original.replace('release185-v7', 'release186-terminal-r8').replace('185','186')
        self.assertEqual(expected, (HERE / 'main_stage186.py').read_text())

    def test_supervisor_literal_delta_and_limits(self):
        rel = json.loads((HERE / 'SOURCE_RELATION.json').read_text())
        original = Path(rel['sources']['supervisor']['path']).read_text()
        expected = original.replace('release185-v7','release186-terminal-r8').replace('185','186')
        expected = expected.replace('29b7a51c38480e315b8010e8315f1b4debf0d412f9d31a3f6a357ad2751e53e6',
                                    '166d5abdd6c1fd84cf9a2d722f133350f8b964ce901ed0f806370e722f163732')
        expected = expected.replace('2544c4cefa54f26042fe8d33b447b0fb3cafee54f37f2cec7d066fe10c175548',
                                    '115ab808ae6040b3c36ecf9ae41dc20ef9f832a04884a20ac5f864b92cfd8602')
        self.assertEqual(expected, (HERE / 'orchestration/run_publication186.py').read_text())
        sup = module('orchestration/run_publication186.py')
        self.assertEqual((sup.DEADLINE, sup.LIMIT), (180, 2097152))
        guard = sup.DigestStream(limit=3)
        guard.add(b'abc', True)
        with self.assertRaisesRegex(ValueError, 'bounded_log_overflow'):
            guard.add(b'd', True)
        with self.assertRaisesRegex(ValueError, 'review_sha_required'):
            sup.command('not-a-hash')

    def test_original_supervisor_wrong_extension_before_publisher(self):
        sup = module('orchestration/run_publication186.py')
        pub = self.base / 'publication'
        (pub / 'review').mkdir(parents=True)
        raw = b'{"orchestration_support":{}}'
        (pub / 'review/results.json').write_bytes(raw)
        (self.base / 'run_publication186.py').write_bytes(b'fixture')
        with self.assertRaisesRegex(ValueError, 'exact_independent_supervisor_extension_required'):
            sup.reviewed_launch(hashlib.sha256(raw).hexdigest(), base=self.base, publication=pub)
        self.assertFalse((pub / 'publish_worker186.py').exists())

    def test_outer_is_plan_only_and_no_task_phases(self):
        outer = module('outer_launch186.py')
        cmd = outer.command('qf186-publication-20261012-001', 'publication', 'a'*64)
        self.assertIn('--no-block', cmd)
        self.assertIn('--property=Restart=no', cmd)
        self.assertIn('--property=TimeoutStartSec=210', cmd)
        self.assertIn(stager.TARGET+'/orchestration/run_publication186.py', cmd)
        for unit, phase in [('qf185-publication-old','publication'),('qf186-ok','ingest')]:
            with self.assertRaises(ValueError):
                outer.command(unit, phase, 'a'*64)

    def test_intent_survives_timeout_and_blocks_retry(self):
        packet = self.base / 'packet.json'
        packet.write_text(json.dumps([self.row()]))
        receipt = self.base / 'receipt.json'
        argv = ['stage','--packet',str(packet),'--packet-sha256',hashlib.sha256(packet.read_bytes()).hexdigest(),
                '--receipt',str(receipt),'--original-stage',str(OLD),
                '--original-preflight',str(PREFLIGHT),'--original-preflight-sha256',
                hashlib.sha256(PREFLIGHT.read_bytes()).hexdigest()]
        with patch.object(sys,'argv',argv), patch.object(stager.subprocess,'run',side_effect=subprocess.TimeoutExpired('fixture',60)) as run, patch('sys.stdout',new_callable=io.StringIO):
            self.assertEqual(stager.main(),1)
            self.assertTrue(receipt.with_name('receipt.json.intent.json').exists())
            with self.assertRaisesRegex(ValueError,'receipt_exists_reconcile_first'):
                stager.main()
            self.assertEqual(run.call_count,1)
        self.assertFalse(json.loads(receipt.read_text())['full_readback_equal'])

    def test_frozen186_and_packet_exact(self):
        packet = module('prepare_packet186.py')
        frozen = json.loads((packet.RELEASE / 'FREEZE.json').read_text())
        self.assertEqual(hashlib.sha256((packet.RELEASE/'FREEZE.json').read_bytes()).hexdigest(),
                         'eddd198d782195dea79b05ae1f62140d4fe77cee637fad950af1c7dcfa863816')
        for row in frozen['members']:
            raw = (packet.RELEASE / row['path']).read_bytes()
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(row['size_bytes'],row['sha256']))
        rows = packet.runtime_rows()
        self.assertEqual(len(rows),18)
        self.assertEqual(rows,json.loads((HERE / 'RUNTIME_PACKET.json').read_text()))
        self.assertNotIn('review/results.json',{r['name'] for r in rows})
        for item in rows:
            compile(base64.b64decode(item['base64']),item['name'],'exec') if item['name'].endswith('.py') else None

    def test_receipts_no_activation_no_secret_export(self):
        obs = module('read_publication186.py')
        self.assertFalse(hasattr(obs,'activation'))
        self.assertEqual(str(obs.RELEASE),stager.TARGET)
        self.assertEqual(obs.IDENTITY_SHA,'e8f24155a8d48a37fb34e9a1e304e77b818b15f29a72e949bb0211c4f95a689c')
        with self.assertRaises(obs.Held):
            obs.unit_command('qf185-publication-old.service')
        rec = obs.safe_record('orchestration/runlogs/publication-1/stdout',b'SECRET',{})
        self.assertNotIn('SECRET',json.dumps(rec))
        self.assertEqual(rec['bytes'],6)
        with self.assertRaises(obs.Held):
            obs.identity(b'{}')
        rel=json.loads((HERE / 'SOURCE_RELATION.json').read_text())
        old=ast.parse(Path(rel['sources']['observer']['path']).read_text())
        new=ast.parse((HERE/'read_publication186.py').read_text())
        oldf={n.name:n for n in old.body if isinstance(n,ast.FunctionDef)}
        newf={n.name:n for n in new.body if isinstance(n,ast.FunctionDef)}
        for name in ('signature','ancestors','read','sample','digest_info','safe_record','parse_unit','unit_read','receipt_paths','emit'):
            self.assertEqual(ast.dump(oldf[name]),ast.dump(newf[name]),name)

if __name__ == '__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Boundaries)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
                      'SSH_executed':False,'production_write':False,'future_generation_created':False}))
    raise SystemExit(0 if result.wasSuccessful() else 1)
