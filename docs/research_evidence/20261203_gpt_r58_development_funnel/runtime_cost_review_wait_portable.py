#!/usr/bin/env python3
"""Portable independent WAIT probe. No venue or production calls.

--original-root: full frozen main 25e028f checkout (original evaluator/model).
--source-root: full candidate checkout (new DEV selector and traced model).
No adjacent archived source or implicit r58 paths are used. Original research_batch
pure functions are AST-loaded with their own exact source pin to avoid archive IO.
"""
from argparse import ArgumentParser
from pathlib import Path
from datetime import datetime, timezone
import ast, fcntl, hashlib, importlib.util, json, math, os, re, sys, tempfile, types
import numpy as np
PINS={'tools/alpha_factory.py':'f7b5282f2d44d3e37b25173dedea701d178d9f65',
      'tools/run_research_block.py':'762d617559210e7b8fe41ec59256171a450a3054',
      'tools/vec_panel_screen.py':'a32b80be3fdc731d7c2b2ed55290c3ba68e67287',
      'tools/research_batch.py':'3aac949f955825f61f1e10b83651f01fe746c1c5'}
NEW={'core/producer/development_funnel.py':'8bde89ff99dee4ad3cf47b52aa101407d353cdd2e5da64f6249e6ea9090bc636',
     'tools/vec_panel_screen.py':'746d578cf14848c6d34eb4c0b6824be244bf6e1655aa4400aea627c88dab2f40'}
def digest(raw):return hashlib.sha256(raw).hexdigest()
def verify(root,pins,git=False):
    for rel,pin in pins.items():
        raw=(root/rel).read_bytes()
        got=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() if git else digest(raw)
        if got!=pin:raise ValueError('wrong_exact_source:'+rel+':'+got)
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec)
    sys.modules[name]=value;spec.loader.exec_module(value);return value
parser=ArgumentParser(description=__doc__)
parser.add_argument('--source-root',type=Path,required=True)
parser.add_argument('--original-root',type=Path,required=True)
args=parser.parse_args();original=args.original_root.resolve();candidate=args.source_root.resolve()
verify(original,PINS,git=True);verify(candidate,NEW)
# Pin both import names before alpha_factory runs: it cannot silently import the
# candidate vector model via sys.path. Pure batch functions retain original ASTs.
V=module('vec_panel_screen',original/'tools/vec_panel_screen.py')
RB=types.ModuleType('research_batch');RB.__file__=str(original/'tools/research_batch.py')
RB.__dict__.update(math=math,os=os,re=re,_ID=re.compile(r'[a-f0-9]{64}\Z'))
for node in ast.parse(Path(RB.__file__).read_bytes()).body:
    if isinstance(node,ast.FunctionDef) and node.name in {'bh','fdr_power','commit_new'}:
        exec(compile(ast.Module([node],[]),RB.__file__,'exec'),vars(RB))
sys.modules['research_batch']=RB
A=module('r58_original_alpha',original/'tools/alpha_factory.py')
assert A.V is V and Path(A.V.__file__).resolve()==original/'tools/vec_panel_screen.py'
assert A._RB is RB
F=module('r58_candidate_funnel',candidate/'core/producer/development_funnel.py')
canonical=lambda value:json.dumps(A._clean(value),sort_keys=True,separators=(',',':')).encode()
sha=lambda value:digest(canonical(value))
T,N=73,4;ms=np.arange(T,dtype=np.int64)*V.HOUR
opn=100*np.exp(np.arange(T)[:,None]*np.array([.002,.001,-.001,-.002]))
qvol=np.tile([2.,4.,1.,3.],(T,1));symbols=list('ABCD')
funding=[(np.array([],np.int64),np.array([]),np.array([])) for _ in range(N)]
known=np.ones((T,N),bool);known[50,0]=False
load=lambda *a,**k:(ms,opn,opn.copy(),qvol,funding,known,{'uncovered':[],'kept':symbols})
clock=lambda value:int(datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()*1000)
iso=lambda value:datetime.fromtimestamp(value/1000,timezone.utc).isoformat().replace('+00:00','Z')
def atomic(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(canonical(value))
P=types.SimpleNamespace(clock=clock,canonical=canonical,digest=digest,atomic=atomic)
B=types.SimpleNamespace(_iso=iso,SCOPE=A.SCOPE,bh=RB.bh)
L=types.SimpleNamespace(load=load,settlement_marks_verified=lambda report:True)
ns=dict(A=A,B=B,L=L,P=P,HOUR=V.HOUR,ALPHA=.05,SEED=1,WAITS={},EXACT_FUNDING_MARKS='EXACT_SETTLEMENT_INDEX',
        SCHEMA='QF_RESEARCH_BLOCK_RUN_V1',COUNTS=('coordinates','effective_tests','net_new_effective','independent_clusters','survivors_fdr'),
        expressions=lambda generator:[('ret_1h','same'),('log_qvol','same')],kline_extra_options=lambda generator:{},
        inputs_of=lambda *a:(sha({'synthetic':'known-one-missing-held-funding-hour'}),None,{}),
        _sha=sha,_utc=lambda:'2026-12-03T10:25:00Z',json=json,fcntl=fcntl,os=os,list_survivors=lambda state:0)
names={'two_stage','run_alpha','run_block','_null_result_fingerprint','screened','family_test_id',
       'select_family_result','family_results','by_survivors','append','commit'}
for node in ast.parse((original/'tools/run_research_block.py').read_bytes()).body:
    if isinstance(node,ast.FunctionDef) and node.name in names:
        exec(compile(ast.Module([node],[]),str(original/'tools/run_research_block.py'),'exec'),ns)
spec=dict(generator='alpha:same',warmup_hours=48,params=dict(rebalances=[24],quantile=.25,rho_max=.7),
          schemas={'tool':'QF_ALPHA_FACTORY_V1'},draws={'draws':5,'confirm':5},fee_bps=1.,capital=100.,min_n=2,
          window=[iso(48*V.HOUR),iso(72*V.HOUR)],pool=symbols)
attempt=ns['run_block'](Path('/synthetic-readonly'),spec,{},[])
assert attempt[1:4]==('WAIT','VERDICT_UNKNOWN',None),attempt[1:4]
actual=attempt[4]['tool'];complete=[r for r in actual['rows'] if r['status']=='COMPLETE'];incomplete=[r for r in actual['rows'] if r['status']=='INCOMPLETE']
assert len(complete)==len(incomplete)==1 and complete[0]['net_usdt']>0
with tempfile.TemporaryDirectory() as td:
    state=Path(td);(state/'receipts').mkdir();block={'block_id':sha(spec),'spec':spec}
    line,_=ns['commit'](state,block,attempt,.01,[]);raw=(state/'receipts'/f"{block['block_id']}.json").read_bytes()
    receipt=json.loads(raw)
    assert receipt['status']=='WAIT' and receipt['output']['rows']==A._clean(actual['rows'])
    assert ns['screened'](line) is True
    selected=F.select_for_fine([(line,raw)],per_family_k=1)
    assert len(selected['current'])==1,selected
    row=selected['current'][0]
    assert row['question_id']==complete[0]['id'] and row['qualification']=='NOT_GRANTED'
    assert row['allocation_score']['status']=='UNKNOWN'
    print(json.dumps({'status':'PASS','checks':6,'original_main':'25e028f08be389aaa9bd9f0a2354fb02833223fa',
       'original_git_blobs':PINS,'candidate_sha256':NEW,'model_source':'ORIGINAL_MAIN_VECTOR_NOT_CANDIDATE',
       'raw_block_status':line['status'],'raw_wait_reason':line['wait_reason'],
       'complete':complete,'incomplete':incomplete,'selector':selected,
       'seams':['Synthetic public arrays/archive loader and coverage report','Manifest fingerprint fixture',
                'Canonical disk IO adapter; original commit builds receipt','Original batch pure functions AST',
                'Survivor publication omitted after original receipt/line durable'],
       'scope':'Original evaluator to candidate selector; no actual field candidate/live qualification/venue call'},ensure_ascii=False,indent=2))
