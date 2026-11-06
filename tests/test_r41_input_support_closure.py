"""Execute current fixed support; no historical source whitelist or order IO."""
from datetime import timezone
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from tools.build_input_support import build,SELECT
ROOT=Path(__file__).resolve().parents[1]

class SupportClosure(unittest.TestCase):
    def test_staged_utc_and_complete_dependency_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp).resolve()/'support';manifest=build(ROOT,out,live=True)
            spec=importlib.util.spec_from_file_location('staged_support',out/'qf_daily_readonly_support.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            self.assertEqual(module.utc('2026-10-25T15:08:24.514Z').tzinfo,timezone.utc)
            for value in ('2026-10-25T23:08:24+08:00','2026-02-30T00:00:00Z',None):
                with self.subTest(value=value),self.assertRaises(module.ContractError):module.utc(value)
            from executor.native_prepare_profile import LIVE_SUPPORT
            self.assertEqual(set(manifest),LIVE_SUPPORT)
            self.assertTrue(callable(module.collect_native));self.assertTrue(callable(module.public_quotes))
            self.assertNotIn('executor/account_native_root.py',manifest)
            receipt=json.loads((out/'BUILD_RECEIPT.json').read_bytes())
            self.assertEqual(receipt['daily_support_sha256'],manifest)
            self.assertEqual(receipt['source_sha256'],{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in SELECT})
            for relative,names in SELECT.items():
                source=ast.parse((ROOT/relative).read_text());emitted=ast.parse((out/'qf_daily_readonly_support.py').read_text())
                for name in names:
                    before=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name==name)
                    after=next(n for n in emitted.body if isinstance(n,ast.FunctionDef) and n.name==name)
                    self.assertEqual(ast.dump(before),ast.dump(after))
    def test_missing_or_symlinked_source_fails_before_output(self):
        for kind in ('missing','symlink'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as temp:
                source=Path(temp).resolve()/'source';source.mkdir()
                for relative in SELECT:
                    p=source/relative;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,p)
                p=source/'executor/freqtrade_supervisor.py';p.unlink()
                if kind=='symlink':p.symlink_to(ROOT/'executor/freqtrade_supervisor.py')
                out=Path(temp).resolve()/'out'
                with self.assertRaises(ValueError):build(source,out)
                self.assertFalse(out.exists())
if __name__=='__main__':unittest.main()
