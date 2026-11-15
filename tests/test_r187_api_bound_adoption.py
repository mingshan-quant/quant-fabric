"""Exercise the deployed adopter's status binding and systemd drop renderer."""
from pathlib import Path
import ast, copy, unittest

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'deploy/owner_r187/R187_API_ADOPT_FIXED_CANDIDATE.py'

class BoundAdoption(unittest.TestCase):
    def setUp(self):
        tree=ast.parse(SOURCE.read_bytes())
        definitions=[n for n in tree.body if isinstance(n,ast.FunctionDef)
                     and n.name in ('live_status_matches','candidate_drop')]
        self.pins={'source_commit':'a'*40,'scope_sha256':'b'*64}
        self.ns={'PINS':self.pins};exec(compile(ast.Module(body=definitions,type_ignores=[]),str(SOURCE),'exec'),self.ns)
        self.status=dict(actual_loaded_live=False,phase='ON',new_entries_allowed=False,
            manage_existing=True,run_id='live-current',source_commit='c'*40,
            open_trade_count='UNKNOWN',open_order_count='UNKNOWN')

    def test_failed_current_runtime_requires_the_exact_frozen_status(self):
        check=self.ns['live_status_matches'];self.assertFalse(check(self.status))
        self.pins['live_status']=copy.deepcopy(self.status);self.assertTrue(check(self.status))
        for key,value in [('open_trade_count',0),('run_id','live-other'),
                          ('source_commit','d'*40),('new_entries_allowed',True)]:
            with self.subTest(key=key):self.assertFalse(check(dict(self.status,**{key:value})))
        self.pins['live_status']['new_entries_allowed']=True
        self.assertFalse(check(self.pins['live_status']))

    def test_legacy_loaded_flat_precondition_is_preserved(self):
        check=self.ns['live_status_matches']
        old=dict(self.status,actual_loaded_live=True,open_trade_count=0,open_order_count=0)
        self.assertTrue(check(old));self.assertFalse(check(dict(old,open_order_count=1)))

    def test_fee_read_opt_in_preserves_other_unit_fields_and_replaces_old_source(self):
        raw=b'[Service]\nEnvironmentFile=/protected/existing.env\nEnvironment=QF_EXECUTION_COMMISSION_READ_V1=0\nExecStart=old\nEnvironment=QF_RESEARCH_READ_SOURCE_COMMIT=old\n'
        render=self.ns['candidate_drop'];base=Path('/fixed/release')
        legacy=render(raw,base);self.assertIn(b'Environment=QF_EXECUTION_COMMISSION_READ_V1=0\n',legacy)
        self.pins['execution_commission_read']=True;changed=render(raw,base)
        self.assertEqual(changed.count(b'QF_EXECUTION_COMMISSION_READ_V1='),1)
        self.assertIn(b'QF_EXECUTION_COMMISSION_READ_V1=1\n',changed)
        self.assertIn(b'EnvironmentFile=/protected/existing.env\n',changed)
        self.assertNotIn(b'ExecStart=old',changed);self.assertNotIn(b'SOURCE_COMMIT=old',changed)
        self.assertIn(b'QF_RESEARCH_READ_SOURCE_COMMIT='+b'a'*40,changed)
        self.assertIn(b'--release /fixed/release --scope /fixed/release/API_OWNER_SCOPE.json',changed)

if __name__=='__main__':unittest.main()
