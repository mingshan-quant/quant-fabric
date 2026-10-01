import ast
from pathlib import Path
import re
import unittest
from pydantic import BaseModel, Field


def load(path):
    tree=ast.parse(Path(path).read_text())
    selected=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in {'observed_worker_http_health','HeartbeatRequest'}]
    ns={'BaseModel':BaseModel,'Field':Field,'re':re}
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(path),'exec'),ns)
    return ns


class Tests(unittest.TestCase):
    def setUp(self):
        self.old=load(Path(__file__).with_name('main.preimage.py'))
        self.new=load(Path(__file__).with_name('main.py'))

    def test_before_drops_after_receives(self):
        raw={'node_id':'local-01','hub_http_health':{'last_failure_type':'TimeoutError','last_failure':'The read operation timed out'}}
        self.assertNotIn('hub_http_health',self.old['HeartbeatRequest'](**raw).model_dump())
        new=self.new['HeartbeatRequest'](**raw)
        report=self.new['observed_worker_http_health'](new.hub_http_health)
        self.assertEqual(report['last_failure_type'],'TimeoutError')
        self.assertFalse(report['authority'])

    def test_malformed_is_not_heartbeat_failure(self):
        for raw in (None, [],'bad',3):
            record=self.new['HeartbeatRequest'](node_id='local-01',hub_http_health=raw)
            self.assertEqual(self.new['observed_worker_http_health'](record.hub_http_health)['classification'],'UNAVAILABLE')

    def test_secret_and_arbitrary_fields_not_exposed(self):
        for secret in ('Bearer fixture','lease_token=fixture','https://fixture.invalid/?x=secret','password: fixture'):
            out=self.new['observed_worker_http_health']({'last_failure':secret,'lease_token':'fixture','verified':True})
            self.assertEqual(out['last_failure'],'[REDACTED_DIAGNOSTIC]')
            self.assertNotIn('lease_token',out)
            self.assertNotIn('verified',out)

    def test_bounds_and_counter(self):
        f=self.new['observed_worker_http_health']
        self.assertEqual(len(f({'last_failure':'x'*999})['last_failure']),500)
        for n in (-1, True, '3',1000001):
            self.assertNotIn('consecutive_failures',f({'consecutive_failures':n}))
        self.assertEqual(f({'consecutive_failures':3})['consecutive_failures'],3)

    def test_no_other_api_behavior_changed(self):
        def normalized(path):
            tree=ast.parse(path.read_text())
            tree.body=[n for n in tree.body if not isinstance(n,ast.FunctionDef) or n.name!='observed_worker_http_health']
            for n in ast.walk(tree):
                if isinstance(n,ast.ClassDef) and n.name=='HeartbeatRequest':
                    n.body=[x for x in n.body if not isinstance(x,ast.AnnAssign) or x.target.id!='hub_http_health']
                if isinstance(n,ast.Dict):
                    pairs=[(k,v) for k,v in zip(n.keys,n.values) if not isinstance(k,ast.Constant) or k.value!='hub_http_health']
                    n.keys=[k for k,v in pairs];n.values=[v for k,v in pairs]
            return ast.dump(tree)
        d=Path(__file__).parent
        self.assertEqual(normalized(d/'main.py'),normalized(d/'main.preimage.py'))

if __name__=='__main__':unittest.main(verbosity=2)
