"""Bounded source readout for one operational receipt; no state writes."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path('/opt/quant-fabric')
PROGRAM = 'economic-loop-c01-finite-governed-successor-08-run-01'
POLICY = 'economic-loop-c01-finite-governed-successor-08'


def read(path):
    size = path.stat().st_size
    if size > 4 * 1024 * 1024:
        raise ValueError('read bound exceeded: ' + str(path))
    raw = path.read_bytes()
    return raw, {'path': str(path), 'bytes': len(raw),
                 'sha256': hashlib.sha256(raw).hexdigest()}


def select(value, identity):
    if isinstance(value, dict):
        if identity in value and isinstance(value[identity], dict):
            return value[identity]
        if value.get('program_id') == identity or value.get('policy_id') == identity:
            return value
        for child in value.values():
            found = select(child, identity)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = select(child, identity)
            if found is not None:
                return found
    return None


def main():
    manifest = json.loads((HERE / 'source-manifest.json').read_text())
    pins = []
    for relative, expected in manifest['local_files'].items():
        _, pin = read(HERE / relative)
        if pin['sha256'] != expected['sha256']:
            raise ValueError('input changed: ' + relative)
        pins.append(pin)
    review = json.loads((HERE / 'independent/verification.json').read_text())
    for relative in manifest['hub_source_paths']:
        _, pin = read(ROOT / relative)
        if pin['sha256'] != review['input_file_pins'][relative]['sha256']:
            raise ValueError('Hub source mismatch: ' + relative)
        pins.append(pin)
    raw, pin = read(ROOT / '14_ledgers/research_program_state.json')
    pins.append(pin)
    ledger = json.loads(raw)
    current = select(ledger, PROGRAM)
    if current is None:
        raise ValueError('program identity missing')
    interpretation = current.get('evidence', {}).get('trial', {}).get('development_interpretation', {})
    raw, pin = read(ROOT / '14_ledgers/research_development_supply_state.json')
    pins.append(pin)
    supply = json.loads(raw)
    output = {
        'read_at_utc': datetime.now(timezone.utc).isoformat(),
        'actual_source_pins': pins,
        'qualification': (HERE / 'independent/shortqualification.md').read_text(),
        'current_program': {key: current.get(key) for key in
                            ('program_id', 'status', 'updated_at', 'tasks', 'next_action')},
        'program_ledger_generated_at': ledger.get('generated_at'),
        'development_interpretation': {key: interpretation.get(key) for key in
            ('classification', 'verdict', 'formal_acceptance', 'independent_economic_evidence',
             'interpretation_id', 'source_task_id', 'source_content_sha256', 'oos_promotion_eligible')},
        'supply': {key: supply.get(key) for key in
                   ('generated_at', 'status', 'policy_id', 'next_action', 'reopen_conditions')},
        'policy_selection': select(supply, POLICY),
        'canonical_sql': 'NOT_RETRIED_NOT_PROVED_BY_THIS_READOUT',
        'scope': 'operational evidence source extraction; no authority or writes',
    }
    encoded = json.dumps(output, ensure_ascii=False, sort_keys=True)
    if len(encoded.encode()) > 16000:
        output['policy_selection'] = 'OMITTED_OUTPUT_BOUND; no eligibility inference'
        encoded = json.dumps(output, ensure_ascii=False, sort_keys=True)
    print(encoded)


if __name__ == '__main__':
    main()
