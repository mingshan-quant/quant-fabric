"""Current resource validator negative properties; no actual calls or files."""
import ast
from datetime import datetime,timezone,timedelta
import json
from pathlib import Path
import types
import unittest
from unittest.mock import Mock

HERE=Path(__file__).resolve().parent
class Now(datetime):
    @classmethod
    def now(cls,tz=None):return cls(2026,9,30,14,48,tzinfo=timezone.utc)

def require(ok,why):
    if not ok:raise ValueError(why)

def fixture():
    tree=ast.parse((HERE/'resource_runtime.py').read_bytes());constants={}
    for node in tree.body:
        if isinstance(node,ast.Assign)and isinstance(node.targets[0],ast.Name)and node.targets[0].id in('LIMITS','PHASES'):
            constants[node.targets[0].id]=ast.literal_eval(node.value)
    root=Path('/isolated');resource=root/'resource.json'
    reference=lambda name:{'path':name,'sha256':'fixed-'+name}
    rows=[{'intent':reference('old-'+str(i)),'receipt':reference('capture-'+str(i))}for i in range(24)]
    inv={r['intent']['path']:{}for r in rows};inv['failed24']={}
    failure={k:reference(k)for k in('config','received','outcome','invocation')};failure['intent']=reference('failed24')
    value={'limits':constants['LIMITS'],'runtime':reference('code'),'expires_at':'2026-09-30T15:44:00+00:00',
        'created_at':'2026-09-30T14:44:00+00:00','upper_authorization_expires_at':'2026-10-02T07:27:28+00:00',
        'parent':reference('parent'),'source':reference('source'),'original_config':reference('config'),
        'history':reference('history'),'pre_submission_failure':reference('failure')}
    def checked(ref):
        data={'history':rows,'failure':failure,'config':{'expires_at':'2026-10-02T07:27:28+00:00'}}.get(ref['path'],{})
        return json.dumps(data).encode()
    R=types.SimpleNamespace(retained=lambda:(None,types.SimpleNamespace(inventory=lambda r:inv)),
        raw=lambda p:json.dumps(value).encode(),require=require,checked=checked,
        ref=lambda p:reference('resource')if p==resource else reference('code'))
    C=types.SimpleNamespace(verify_capture=Mock())
    namespace=dict(constants,ROOT=root,RESOURCE=resource,R=R,C=C,datetime=Now,timezone=timezone,
        timedelta=timedelta,Path=Path,json=json,__file__=str(HERE/'resource_runtime.py'),
        intent=lambda phase:root/('new-'+phase))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='validate')
    exec(compile(ast.Module(body=[node],type_ignores=[]),'actual_current_validator','exec'),namespace)
    return namespace['validate'],value,rows,inv

class Tests(unittest.TestCase):
    def test_actual25_debits_and_only_two_named_slots(self):
        f,v,rows,inv=fixture();self.assertEqual(len(f()[3]),25)
        for phase in('qualification','runtime'):
            inv['new-'+phase]={'resource_revision':{'path':'resource','sha256':'fixed-resource'}}
        self.assertEqual(len(f()[3]),27);inv['unrelated']={}
        with self.assertRaises(ValueError):f()
    def test_duplicate_capture_not_inventory(self):
        f,v,rows,inv=fixture();rows[1]=rows[0]
        with self.assertRaisesRegex(ValueError,'distinct24'):f()
    def test_window_must_not_exceed_real_upper(self):
        f,v,rows,inv=fixture();v['expires_at']='2026-10-03T07:27:28+00:00'
        with self.assertRaises(ValueError):f()
    def test_window_not_more_than60min(self):
        f,v,rows,inv=fixture();v['expires_at']='2026-09-30T16:00:00+00:00'
        with self.assertRaises(ValueError):f()
    def test_expired_window(self):
        f,v,rows,inv=fixture();v['expires_at']='2026-09-30T14:47:00+00:00'
        with self.assertRaises(ValueError):f()

if __name__=='__main__':unittest.main()
