"""Explicit new template from pinned exposed-development provenance, no grant."""
import copy
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD_PIN = '35970ffff84d748c4c1366576dcf365109e9e37f1b1cf6174eedcc7f5fdc7a56'
OLD_REL = ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/'
           'continuation-01/successor-allocation-01/template-successor04.json')


def make(old_raw, renderer):
    if hashlib.sha256(old_raw).hexdigest() != OLD_PIN:
        raise ValueError('old_template_identity')
    original = json.loads(old_raw)
    value = copy.deepcopy(original)
    value['materializer']['dsl_source'] = renderer
    value['model_observations'].append(dict(
        kind='existing_exposed_development_trial_raw_cashflow_recompute_v1',
        not_instructions=True, economic_acceptance=False, independent_oos=False,
        task_id='economic-loop-c01-finite-governed-successor-10-run-02-trial-001',
        executed_trades=4240, original_frozen_capacity=1000,
        original_conformance='INVALID_trade_limit_exceeded_preserved',
        raw_capsule_sha256='dbedee1e11359858fa127fd467d1dad7bea42ec0ced4b18e38d89a5648f868ef',
        recompute_receipt_sha256='686d2d196676e0a8f7a46e9798ac6f4c21a0d1ee31d7d685b84416c2d0a29ad7',
        recompute_is_not_new_execution=True,
        pure_price_usdt='-6.7882', funding_usdt='1.1247043043068553',
        fees_usdt='384.29779970', native_net_usdt='-389.96129542',
        slippage_baseline_net_usdt='-774.25909512', alternative_stress_net_usdt='-1158.55689482',
        fees_and_funding_not_counted_twice=True,
        interpretation_scope='This exposed parameter hypothesis lacks price edge; '
            'does not prove all related mechanisms invalid. No automatic rerun, promotion or cap increase.'))
    preserved = {k: v for k, v in original.items() if k not in ('materializer', 'model_observations')}
    if {k: v for k, v in value.items() if k not in ('materializer', 'model_observations')} != preserved:
        raise ValueError('unrelated_template_change')
    return value


if __name__ == '__main__':
    root = Path('/opt/quant-fabric')
    if not HERE.is_relative_to(root) or HERE.resolve() != HERE:
        raise ValueError('actual_hub_candidate_only')
    manifest = HERE.parent / 'predecessor-source-r35/review/manifest.json'
    mraw = manifest.read_bytes()
    if hashlib.sha256(mraw).hexdigest() != 'af48c3b5813aad5503c6b7033bd5fc59c953ba921f9b880837720dd581b1aef0':
        raise ValueError('fixed_source_candidate_manifest')
    pins = json.loads(mraw)['consumer_migration_scope']['replacement_source_pins']
    renderer = dict(path='10_scripts/deterministic_hypothesis_dsl.py',
                    sha256=pins['deterministic_hypothesis_dsl.py'])
    if hashlib.sha256((root / renderer['path']).read_bytes()).hexdigest() != renderer['sha256']:
        raise ValueError('live_renderer_identity')
    raw = (json.dumps(make((root / OLD_REL).read_bytes(), renderer), sort_keys=True,
                      ensure_ascii=False, indent=2) + '\n').encode()
    target = HERE / 'template-current34.json'
    if target.exists():
        if target.read_bytes() != raw:
            raise ValueError('immutable_candidate_template')
    else:
        with target.open('xb') as stream:
            stream.write(raw)
    print(json.dumps(dict(path=str(target.relative_to(root)), sha256=hashlib.sha256(raw).hexdigest(),
        bytes=len(raw), production_adopted=False, independently_reviewed=False,
        source_only_template_not_allocation=True)))
