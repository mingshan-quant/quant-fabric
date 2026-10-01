"""Exercise the real read-only proposal interface and archive authentication."""
import json
import importlib.util
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17'
sys.path.insert(0,str(ROOT/'10_scripts'))
bs=importlib.util.spec_from_file_location('_descriptor_probe_bootstrap',ROOT/'10_scripts/research_consumer_bootstrap.py')
B=importlib.util.module_from_spec(bs);bs.loader.exec_module(B)
scope=json.loads((BASE/'layout-resume-r24/review/consumer_migration_scope.json').read_bytes())
B.install(ROOT,scope['replacement_source_pins'])
import research_development_supply as S
import research_supply_versions as V
import research_proposal_layout_resume as L
policy=S.load(ROOT/scope['policy']['path'])
V.verify_current(ROOT,policy)
interface=S._proposal_interface(policy,ROOT)
ref,spec=L.qualification(ROOT,policy)
request,old,received,derived,receipt,path=L.authenticated(ROOT,policy,spec)
adjusted=json.loads(json.dumps(received))
adjusted['model']['freqtrade_followup']['execution_contract']=derived
interface.validate_received(ROOT,policy,request,adjusted['model'])
print(json.dumps({'status':'ACTUAL_PROPOSAL_INTERFACE_READ_ONLY_PASS',
    'whole_source_count':len(scope['replacement_source_pins']),
    'consumer_version_count':len(V.consumer_descriptor(ROOT)['sources']),
    'old_reject_status':old['status'],'request_sequence':request['sequence'],
    'order_derivation_only':receipt,'new_model_calls':0,'canonical_write':False,
    'materialization_publication_dispatch':False,'economic_result':None},ensure_ascii=False))
