"""Real installed source bytes; no repository-path fallback or business keys."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'core/producer'), str(ROOT/'core/runner')]
from producer import node_runtime_v1 as Node, freqai_historical_run as History


class InstalledResearch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()/'installed'; self.root.mkdir()
        files = {}
        for name in Node.SOURCE_FILES+Node.LOCAL_EXTRAS:
            target = Node.installed_source_name(name)
            path = self.root/target; path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, path); path.chmod(0o644)
            raw = path.read_bytes()
            files[target] = dict(git_path=name, bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(), mode='100644')
        self.manifest = dict(source_commit='1'*40, source_tag='r53-mini-research-layout',
            files=files, engine_image=Node.LOCAL_IMAGE, engine_profile=Node.LOCAL_ENGINE)
        self.env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1',
            QF_NATIVE_SOURCE_COMMIT=self.manifest['source_commit'],
            QF_NATIVE_SOURCE_TAG=self.manifest['source_tag'])
        self.env.pop('PYTHONPATH', None)
        self.write_manifest()
        self.pins = {p:dict(bytes=(ROOT/p).stat().st_size,
            sha256=hashlib.sha256((ROOT/p).read_bytes()).hexdigest()) for p in History.SOURCES}

    def write_manifest(self):
        path = self.root/'NODE_SOURCE_MANIFEST.json'
        path.write_text(json.dumps(self.manifest))
        self.env['QF_NODE_SOURCE_MANIFEST_SHA256'] = hashlib.sha256(path.read_bytes()).hexdigest()

    def isolated(self, code):
        # -I and an unrelated cwd exclude this checkout and the user's site.
        entry = """import json, pathlib, sys
r=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer'),str(r/'runner')]
from producer import freqai_research as F, freqai_historical_run as H
"""
        result = subprocess.run([sys.executable, '-I', '-B', '-c', entry+code, str(self.root)],
            env=self.env, cwd=self.tmp.name, text=True, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_flat_installed_layout_dispatches_and_resolves_all_frozen_source_origins(self):
        (self.root/'pins.json').write_text(json.dumps(self.pins))
        observed = self.isolated("""
from producer import paired_backtest as P, research_evaluation, backtest_observation
pins=json.loads((r/'pins.json').read_text());paths=H.pinned_sources(r,pins)
assert paths['core/producer/supply_core.py']==r/'producer/supply_core.py'
assert paths['core/runner/research_item.py']==r/'runner/research_item.py'
assert (r/'core/producer/development_funnel.py').is_file()
assert not (r/'core/producer/supply_core.py').exists()
assert not (r/'core/runner').exists()
for backend,schema,identity in [
 ('NATIVE_FREQAI_BACKTEST','QF_NATIVE_FREQAI_HISTORY_V1',{'model_recipe':{'identifier':'test','alpha':1}}),
 ('NATIVE_RULE_BACKTEST','QF_NATIVE_RULE_HISTORY_V1',{'timeframe':'4h'}),
 ('PAIRED_COST_BACKTEST','QF_PAIRED_COST_PLAN_V1',{'document_sha256':'a'*64})]:
 plan={'schema':schema,'recipe_identity':identity,'sources':{}}
 p=r/'plan.json';p.write_text(json.dumps(plan));raw=p.read_bytes()
 spec=dict(backend=backend,hypothesis='source-layout validation, not research',
  data_use='SEEN_DEVELOPMENT',source_sha256=F.digest(pathlib.Path(F.__file__).read_bytes()),
  as_of='2026-11-18T00:00:00Z',ready_at='2026-11-18T00:00:00Z',
  inputs={'plan':dict(path=str(p),bytes=len(raw),sha256=F.digest(raw))})
 assert len(F._offline_spec_key(spec))==64
print(json.dumps({'resolved':len(paths),'dispatches':3,'development_funnel_only':True}))
""")
        self.assertEqual(observed, dict(resolved=len(self.pins), dispatches=3, development_funnel_only=True))

    def test_checkout_layout_keeps_the_original_logical_paths(self):
        env = os.environ.pop('QF_NODE_SOURCE_MANIFEST_SHA256', None)
        try:
            paths = History.pinned_sources(ROOT, self.pins)
        finally:
            if env is not None:os.environ['QF_NODE_SOURCE_MANIFEST_SHA256'] = env
        self.assertEqual(paths['core/runner/research_item.py'], ROOT/'core/runner/research_item.py')

    def test_installed_paired_consumer_persists_decision_and_claims_the_next_member(self):
        result = self.isolated("""
from unittest.mock import patch
from producer import runtime_context_v1 as R
runtime=r/'scratch';(runtime/'state').mkdir(parents=True)
def pin(p):return dict(path=str(p),bytes=p.stat().st_size,sha256=F.digest(p.read_bytes()))
sources={n:{k:v for k,v in pin(r/n).items() if k!='path'} for n in
 ('producer/paired_backtest.py','producer/research_evaluation.py','producer/freqai_research.py')}
for number in (1,2):
 leg=dict(market='PERP',symbol='BTCUSDT',side='SHORT',quantity=str(number),
  filled_fraction='1',entry_open='100',exit_open='100',exit_at='2025-01-01T01:00:00Z',
  entry_source_ref='synthetic/open',exit_source_ref='synthetic/exit')
 doc=dict(schema='QF_PAIRED_COST_SCENARIO_V1',data_use='SEEN_DEVELOPMENT',
  initial_capital_usdt='1000',valuation_grid=dict(start='2025-01-01T00:00:00Z',
  end='2025-01-01T01:00:00Z',step_seconds=1800),
  cost_model=dict(basis='SUPPLIED_ESTIMATES_NOT_ACTUAL_FILLS',fee_per_side={'SPOT':'.001','PERP':'.001'},
  adverse_slippage_fraction='0',source_ref='synthetic/fee'),funding=[],
  opportunities=[dict(opportunity_id='a',decision_at='2025-01-01T00:00:00Z',
  entry_at='2025-01-01T00:01:00Z',inputs=[dict(available_at='2025-01-01T00:00:00Z',
  source_ref='synthetic/closed')],legs=[dict(leg,market='SPOT',side='LONG'),leg])],
  marks=[dict(at='2025-01-01T00:30:00Z',market=market,symbol='BTCUSDT',price='100',
  source_ref='synthetic/mark')for market in ('SPOT','PERP')])
 d=r/f'document{number}.json';d.write_text(json.dumps(doc))
 p=r/f'plan{number}.json';p.write_text(json.dumps(dict(schema='QF_PAIRED_COST_PLAN_V1',
  recipe_identity=dict(document_sha256=pin(d)['sha256']),document=pin(d),sources=sources)))
 spec=dict(backend='PAIRED_COST_BACKTEST',hypothesis='installed consumer validation, not research',
  data_use='SEEN_DEVELOPMENT',source_sha256=F.digest(pathlib.Path(F.__file__).read_bytes()),
  as_of='2025-01-02T00:00:00Z',ready_at='2025-01-02T00:00:00Z',inputs=dict(plan=pin(p)))
 F.append_trial(runtime,f'validation{number}',dict(kind=F.OFFLINE_BATCH_KIND,state='READY',spec=spec))
# Only resource telemetry is a fixture; claims, source checks, evaluator and
# RESULT/DECIDED writes are the installed originals, in this temporary root.
with patch.object(R,'execution_guard',return_value=dict(ok=True)):
 for name in ('validation1','validation2'):
  selected=F.next_registered_evaluation(runtime);assert selected['experiment_id']==name
  out=F.run_registered_batch(runtime,[name],parent_decision_record_id=selected.get('parent_decision_record_id'))
  assert out['experiments'][0]['state']=='DECIDED',(out,(runtime/'records/qfthin_research.jsonl').read_text())
rows=[json.loads(s)for s in(runtime/'records/qfthin_research.jsonl').read_text().splitlines()]
records,_=F._offline_records(runtime,['validation1','validation2'])
assert [float(records[n]['result']['result']['output']['net_pnl_usdt'])for n in records]==[-.4,-.8]
assert records['validation2']['latest']['result']['state']=='DECIDED'
child=next(x for x in rows if x['experiment_id']=='validation2'and x['result']['state']=='RUNNING')
assert child['result']['parent_decision_record_id']==records['validation1']['latest']['record_id']
assert F.next_registered_evaluation(runtime) is None
assert all(not x['latest']['result']['decision']['ranking_eligible']for x in records.values())
print(json.dumps({'decided':len(records),'rows':len(rows),'parent_link':True}))
""")
        self.assertEqual(result, dict(decided=2, rows=8, parent_link=True))

    def refusal(self, code, error):
        (self.root/'pins.json').write_text(json.dumps(self.pins))
        self.assertEqual(self.isolated(code+"""
try:H.pinned_sources(r,json.loads((r/'pins.json').read_text()))
except ValueError as e:print(json.dumps(str(e)))
else:raise AssertionError('invalid installed source accepted')
"""), error)

    def test_registered_return_preparation_uses_only_installed_sources(self):
        result = self.isolated("""
from importlib import import_module
from producer import node_runtime_v1 as N
manifest = N._local_source_contract(r)
names = ('producer.generated_return_probe', 'generated_return_package', 'generated_return_replay', 'generated_return_risk')
for name in names:
    assert pathlib.Path(import_module(name).__file__).resolve() == r/'producer'/(name.split('.')[-1]+'.py')
risk = import_module('generated_return_risk')
wire = import_module('producer.signed_wire_contract_v1')
assert risk.strict_json is wire.strict_json
assert manifest['files']['producer/signed_wire_contract_v1.py']['git_path'] == 'producer/contract_v1.py'
assert manifest['files']['producer/contract_v1.py']['git_path'] == 'core/producer/contract_v1.py'
assert risk.strict_json(b'{"ok":true}') == {'ok': True}
for raw, reason in ((b'{"k":1,"k":1}', 'duplicate_key'), (b'{"r":0.25}', 'float_or_constant_forbidden'),
                    (b'{"n":9007199254740992}', 'unsafe_integer')):
    try: risk.strict_json(raw)
    except wire.ContractError as error: assert str(error) == reason
    else: raise AssertionError(raw)
print(json.dumps({'modules':len(names)}))
""")
        self.assertEqual(result, {'modules': 4})
        self.refusal("(r/'producer/signed_wire_contract_v1.py').unlink()\n", 'local_source_extra_or_missing_files')

    def test_missing_dynamic_backend_cannot_fall_back_to_repository(self):
        self.refusal("(r/'producer/paired_backtest.py').unlink()\n", 'local_source_extra_or_missing_files')

    def test_raw_funding_model_is_in_the_install_contract_and_flat_runtime(self):
        policy = json.loads((ROOT/'producer/node_installation_v1.json').read_bytes())
        self.assertEqual(policy['source_files'], list(Node.SOURCE_FILES))
        result = self.isolated("""
from producer import node_runtime_v1 as N, research_funding_clock as C
N._local_source_contract(r)
assert pathlib.Path(C.__file__).resolve()==r/'producer/research_funding_clock.py'
print(json.dumps({'method':C.CONTRACT,'flat':True}))
""")
        self.assertEqual(result,dict(method='RAW_MS_FUNDING_EXIT_ENTRY_V1',flat=True))
        self.refusal("(r/'producer/research_funding_clock.py').unlink()\n", 'local_source_extra_or_missing_files')

    def test_manifest_origin_mismatch_is_rejected_even_with_recomputed_manifest_pin(self):
        self.manifest['files']['runner/research_item.py']['git_path']='unrelated/research_item.py'
        self.write_manifest()
        self.refusal('', 'historical_source_origin')

    def test_frozen_plan_pin_must_match_actual_installed_bytes(self):
        self.pins['core/runner/research_item.py']['sha256']='0'*64
        self.refusal('', 'historical_input_changed')

    def test_mutated_installed_source_is_rejected_before_use(self):
        self.refusal("(r/'runner/research_item.py').write_text('changed')\n", 'local_source_bytes_mode')

    def test_extra_old_core_copy_is_not_used_to_satisfy_a_missing_origin(self):
        # The resolver cannot use a stale checkout copy outside the flat target.
        self.manifest['files']['runner/research_item.py']['git_path']='unrelated/research_item.py'
        self.write_manifest()
        self.refusal("p=r/'core/runner/research_item.py';p.parent.mkdir(parents=True);p.write_bytes((r/'runner/research_item.py').read_bytes())\n",
            'historical_source_origin')

    def test_missing_or_symlinked_manifest_does_not_turn_installation_into_checkout(self):
        self.refusal("(r/'NODE_SOURCE_MANIFEST.json').unlink()\n", 'local_manifest_regular')
        self.write_manifest()
        self.refusal("(r/'NODE_SOURCE_MANIFEST.json').unlink();(r/'NODE_SOURCE_MANIFEST.json').symlink_to(r/'missing')\n",
            'local_manifest_regular')


if __name__ == '__main__':unittest.main(verbosity=2)
