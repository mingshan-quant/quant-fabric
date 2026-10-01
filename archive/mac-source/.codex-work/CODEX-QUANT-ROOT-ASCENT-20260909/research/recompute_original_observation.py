"""Freeze a Builder read-only replay, separating arithmetic from protocol validity."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
PINS = {
    D/'research/original_export_consumer_77876.py': '77876edb1e695453e5f997a0961b5e421130325d06965f743b1c0c9bccff3c27',
    R/'10_scripts/original_export_custody.py': '4a8de1391c1859d21938dbe38a4fceaa8a0ed0d7135a04e752c76918d1bb9b14',
    R/'10_scripts/development_economic_interpretation.py': '1f75b7a1287edcde5a776474f0de790aeef3eb404802d52893d65bf16c5547f6',
    D/'worker-v106/qf_research_cashflow.py': '9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e',
    R/'11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json': '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79',
}


def main():
    for path, expected in PINS.items():
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('recompute_source_identity:'+str(path))
    sys.path[:0] = [str(R/'10_scripts'), str(D/'worker-v106')]
    spec = importlib.util.spec_from_file_location('original_recovery_reader', next(iter(PINS)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    program = json.loads(list(PINS)[-1].read_bytes())
    value = module.recovered_outcome(program, R)
    if value is None:
        raise ValueError('original_recovery_not_received')
    cash, reference = value
    settings = reference['native_execution_settings']
    report = dict(task_id='CODEX-QUANT-ROOT-ASCENT-20260909',
        recorded_at=datetime.now(timezone.utc).isoformat(),
        source_pins={str(path):sha for path,sha in PINS.items()},
        cashflow=cash, reference=reference, writer='Codex Builder',
        observation_class='RECOVERED_DEVELOPMENT_EXECUTION_NOT_NEW_EXPERIMENT',
        original_execution_identity_preserved=True, arithmetic_recomputed=True,
        protocol_initial_balance_match=settings['starting_balance_matches_requested'],
        protocol_qualified_result=False if settings['starting_balance_matches_requested'] is False else None,
        new_economic_execution=False, independent_economic_evidence=False,
        oos_or_forward_evidence=False, economic_acceptance=False, canonical_write=False,
        no_sample=(cash['count']['observed'] == 0),
        no_sample_scope='no_trade_observation_not_mechanism_rejection_or_fee_drag_proof',
        controller_advance_authorized=False,
        next_consumer='Hermes independent research governance; Builder bounded input/signal audit')
    raw = (json.dumps(report, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()
    path = D/'research'/('original-recompute-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({'path':str(path), 'sha256':hashlib.sha256(raw).hexdigest(),
        'trades':cash['count']['observed'], 'arithmetic_status':cash['status'],
        'protocol_qualified_result':report['protocol_qualified_result'],
        'canonical_write':False, 'independent_acceptance':False}))


if __name__ == '__main__':
    main()
