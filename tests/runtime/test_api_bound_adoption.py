"""Exercise the deployed adopter's status binding and systemd drop renderer."""
from pathlib import Path
import ast, copy, types, unittest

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
        raw=b'[Service]\nEnvironmentFile=/protected/existing.env\nEnvironment=QF_RESEARCH_READ_V1=0\nExecStart=old\nEnvironment=QF_RESEARCH_READ_SOURCE_COMMIT=old\n'
        render=self.ns['candidate_drop'];base=Path('/fixed/release')
        legacy=render(raw,base);self.assertIn(b'Environment=QF_RESEARCH_READ_V1=0\n',legacy)
        self.pins['enable_research_read']=True;changed=render(raw,base)
        self.assertEqual(changed.count(b'QF_RESEARCH_READ_V1='),1)
        self.assertIn(b'QF_RESEARCH_READ_V1=1\n',changed)
        self.assertIn(b'EnvironmentFile=/protected/existing.env\n',changed)
        self.assertNotIn(b'ExecStart=old',changed);self.assertNotIn(b'SOURCE_COMMIT=old',changed)
        self.assertIn(b'QF_RESEARCH_READ_SOURCE_COMMIT='+b'a'*40,changed)
        self.assertIn(b'--release /fixed/release --scope /fixed/release/API_OWNER_SCOPE.json',changed)

    def test_rendered_flag_reaches_the_actual_bootstrap_environment_consumer(self):
        source=ROOT/'runtime/hub/research_api_bootstrap_v1.py'
        bootstrap=types.ModuleType('actual_api_bootstrap_for_adoption')
        bootstrap.__file__=str(source);exec(compile(source.read_bytes(),str(source),'exec'),bootstrap.__dict__)
        env={name:'0' for name in bootstrap.FLAG_FIELDS}
        env['QF_RESEARCH_INTAKE_V1']='1'
        env.update({name:'a'*64 for name in bootstrap.HASH_FIELDS})
        env.update({name:'/opt/quant-fabric/public-fixture' for name in bootstrap.PATH_FIELDS})
        env['QF_RESEARCH_READ_SOURCE_COMMIT']='c'*40
        self.pins['enable_research_read']=True
        rendered=self.ns['candidate_drop'](b'[Service]\nEnvironment=QF_RESEARCH_READ_V1=0\n',Path('/fixed/release'))
        for line in rendered.decode().splitlines():
            if line.startswith('Environment='):
                name,value=line[len('Environment='):].split('=',1);env[name]=value
        actual=bootstrap.environment('tls',env)
        self.assertEqual(actual['QF_RESEARCH_READ_V1'],'1')
        self.assertEqual(actual['QF_RESEARCH_READ_SOURCE_COMMIT'],self.pins['source_commit'])

if __name__=='__main__':unittest.main()
