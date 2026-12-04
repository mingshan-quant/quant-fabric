#!/usr/bin/env python3
"""Deterministic source/data discriminator; never a backtest or admission receipt."""
import csv, hashlib, io, json, math, sys, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT/'originals/tools'), str(ROOT/'originals/producer')]
import alpha_factory as A

def sha(raw): return hashlib.sha256(raw).hexdigest()
def dump(name, value):
    (ROOT/name).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n')

pins = json.loads((ROOT/'source_pins.json').read_text())
verified = []
for item in pins['files']:
    raw = (ROOT/'originals'/item['path']).read_bytes()
    actual = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    assert actual == item['git_blob_sha1'], item['path']
    verified.append(dict(item, sha256=sha(raw)))

freeze = datetime(2026,12,4,2,34,tzinfo=timezone.utc)
closed = freeze.replace(hour=0,minute=0,second=0,microsecond=0)
holdout_start = closed-timedelta(weeks=4)
development_end = closed.replace(day=1)
overlap_days = (development_end-holdout_start).days
assert overlap_days == 25
base = A.enumerate_expressions()
extended = A.enumerate_expressions(fields=tuple(A.FIELDS))
canonical_set = {A._text(A.canonical(x.expr)) for x in extended}
prior_flow = [x.expr for x in extended if 'taker_imb' in A.fields_of(A.parse(x.expr))]
manual = 'rank_mul(delta(log_qvol,24),neg(taker_imb))'
manual_duplicate = A._text(A.canonical(manual)) in canonical_set
assert not manual_duplicate

raw_samples=[]
features=[]
prior1042=json.loads((ROOT/'originals/pr1042_evidence.json').read_text())
prior_sha_by_url={r['url']:r.get('sha256') for r in prior1042['requests'].values() if isinstance(r,dict) and 'url' in r}
sample_urls=json.loads((ROOT/'public/urls.json').read_text())
for path in sorted((ROOT/'public').glob('metrics_*.bin')):
    raw=path.read_bytes()
    assert sha(raw)==prior_sha_by_url[sample_urls[path.stem]], 'prior1042 raw archive changed'
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows=list(csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]))))
    timestamps=[r['create_time'] for r in rows]
    assert len(timestamps)==len(set(timestamps)), 'duplicate metrics clock'
    rows.sort(key=lambda r:r['create_time'])
    # Values are diagnostic only: source create_time does not prove historical known_at.
    for previous,row in zip(rows, rows[1:]):
        if (datetime.fromisoformat(row['create_time'])-datetime.fromisoformat(previous['create_time'])).total_seconds()!=300:
            continue
        oi=float(row['sum_open_interest']);before=float(previous['sum_open_interest'])
        ratio=float(row['count_long_short_ratio'])
        if oi>0 and before>0 and ratio>0:
            features.append({'source':path.name,'source_time':row['create_time'],
                             'oi_log_change_5m':math.log(oi/before),
                             'global_account_ls_log':math.log(ratio),
                             'historical_known_at':None,'fine_screen_ready':False})
    raw_samples.append({'file':path.name,'sha256':sha(raw),'rows':len(rows),
                        'min_time':rows[0]['create_time'],'max_time':rows[-1]['create_time'],
                        'input_sorted':timestamps==sorted(timestamps),'duplicate_times':0,
                        'fields':list(rows[0])})
dump('metrics_features_diagnostic.json',features)

configs=[]
for path in sorted((ROOT/'originals/producer').rglob('*.json')):
    d=json.loads(path.read_text())
    configs.append({'path':str(path.relative_to(ROOT/'originals')),
                    **{k:d.get(k) for k in ('training_interval','reserved_intervals','training_clock','fee_per_side')},
                    'pair_count':len(d.get('pairs',[])),'installed_status':'UNKNOWN'})

arms=[
 {'arm':'A','status':'PROTOTYPE_ONLY','candidate_expression':manual,
  'canonical_duplicate_in_current_templates':manual_duplicate,'production_trial_novelty':'UNKNOWN_NO_LEDGER'},
 {'arm':'B','status':'ORIGINAL_SPEC_OVERLAPS','original_development_end_exclusive':development_end.isoformat(),
  'holdout':[holdout_start.isoformat(),closed.isoformat()],'overlap_days':overlap_days,
  'repair':{'development_end_exclusive':holdout_start.isoformat(),
            'alternative_keep_full_November':'Prospective holdout after final development-dependent label; freeze before reading it'},
  'clean_holdout_access_history':'UNKNOWN','label_horizon_purge_hours':'MUST_BIND_TO_ACTUAL_STRATEGY'},
 {'arm':'C','status':'WAIT_PIT_TOP100_UNIVERSE','expression_count_reused':len(extended),
  'required':'Bind the original frozen strategy and user-required prior 30 complete days of quote-volume ranking among historically eligible USD-M symbols; retain delisted/missing symbols in denominator',
  'baseline_24h_eligibility':'Existing vec_panel_screen.eligible requires positive last-24h quote volume, which is not the required 30-day ranking',
  'revision':'v2 corrects unapproved 24h ranking in v1; no economic experiment or threshold-result comparison was run',
  'min_n_is_not_top_n':True,'node_research_configuration_pair_cap':30},
 {'arm':'D','status':'HISTORICAL_RAW_AVAILABLE_NOT_SCREEN_READY',
  'new_fields':['oi_log_change_5m','global_account_ls_log'],
  'raw_diagnostic_feature_rows':len(features),'implemented_taker_expression_count':len(prior_flow),
  'taker_is_new_field':False,'historical_known_at':'UNKNOWN',
  'retention_note':'A 30-day API limit does not imply a 30-day archive limit; archive samples retained here.'}
]
for arm in arms:
    arm.update({'included_in_denominator':True,'new_ready_fine_screen_observed':0,
                'fine_screen_pass_rate':None,'signed_latency_seconds':None,
                'holdout_net_return':None,'holdout_max_drawdown':None,
                'same_machine_arm_runtime_measured':False,'economic_verdict':'UNKNOWN'})
result={'schema':'U7_FOURARM_DISCRIMINATOR_V2','scope':'REAL_RAW_INPUT_AND_SOURCE_DIAGNOSTICS_ONLY',
 'proposal_freeze_utc':freeze.isoformat(),'source_main':pins['main'],
 'date_convention':'Complete UTC days; original proposal did not define intraday boundaries',
 'exact_anchor_overlap_seconds':(development_end-(freeze-timedelta(weeks=4))).total_seconds(),
 'effective_source_capture':'2026-12-04 after 11:34 JST; not backdated',
 'source_pins_verified':verified,'source_configuration_inventory':configs,
 'enumeration':{'base':len(base),'extended':len(extended),'fields':list(A.FIELDS),
                'taker_expressions':prior_flow,'ledger_deduplication':'UNKNOWN'},
 'raw_samples':raw_samples,'arms':arms,'arm_denominator':4,
 'prior_evidence_reuse':{'pull_request':1042,'head':'29fa104680eff97e295d440c2f75ecef375e3e06',
                         'metrics_raw_sha_equal':True,'metrics_rows_reobserved':576,'net_new_metrics_rows':0,
                         'adapter':'docs/research_evidence/20261203_gpt_six_item_review/capacity/metrics_adapter.py',
                         'new_delta':'Four-arm date overlap, zero-baseline false win, taker deduplication, 30-to-100 interface constraints'},
 'vacuous_win_counterexample':{'A_ready':0,'challenger_ready':0,'legacy_3x_test':0>=3*0,
                              'corrected_winner':False,'rule':'Require positive new ready output and comparable non-null economics; A=0 ratio undefined.'},
 'common_missing':['installed research slot and frozen trials','point-in-time 30/100 selection and historical eligibility',
                   'full market/funding/mark coverage','real fee observation','Freqtrade 2026.11 fine screen outputs',
                   'lookahead and recursive actual runs','unaltered trial ledger and holdout access lineage'],
 'winner':'NONE_UNDETERMINED'}
dump('RESULT.json',result)
dump('candidate_prototypes.json',{'scope':'NOT_ADMITTED_NOT_BACKTESTED','A':[manual],
 'D':[{'formula':'oi_log_change_5m * (-global_account_ls_log)','hypothesis':'Crowding against marginal position growth',
       'fields_new_to_factory':True,'production_trial_novelty':'UNKNOWN','evaluator_implemented':False}]})
print(json.dumps({'source_files_verified':len(verified),'base':len(base),'extended':len(extended),
 'existing_taker_expressions':len(prior_flow),'overlap_days':overlap_days,
 'raw_metric_rows':sum(x['rows'] for x in raw_samples),'diagnostic_feature_rows':len(features),
 'ready_fine_screen':[0,0,0,0],'winner':result['winner']},ensure_ascii=False))
