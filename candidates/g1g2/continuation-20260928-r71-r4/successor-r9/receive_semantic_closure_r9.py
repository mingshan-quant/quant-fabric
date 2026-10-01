"""Receive native correction custody only; never authorize or register resources."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import socket
import tarfile

ROOT = Path('/opt/quant-fabric')
HUB = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration'
GOV = HUB / 'material-contract-r9/semantic-closure'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def parse_final(text):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('duplicate_json_key')
            value[key] = item
        return value

    def reject_constant(value):
        raise ValueError('nonfinite_json:' + value)

    stripped = text.strip()
    if stripped.startswith('```json\n') and stripped.endswith('\n```'):
        stripped = stripped[8:-4]
    obj = json.loads(stripped, object_pairs_hook=unique, parse_constant=reject_constant)
    required = {'schema', 'supersedes', 'findings', 'corrected_preconditions',
                'allocation_effect', 'resource_gap', 'receiver', 'next_action',
                'economic_delta', 'not_engineering_acceptance'}
    assert isinstance(obj, dict) and required <= set(obj), 'incomplete_native_correction'
    assert type(obj['economic_delta']) is int and obj['economic_delta'] == 0
    assert obj['not_engineering_acceptance'] is True
    assert 'c6ed5ffe2b34e51579e4fd6a450c5bd4677bf75231bedaee1803e745ed995af0' in json.dumps(obj['supersedes'])
    return obj


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    out = HUB / 'handoff-semantic-r9-20260929'
    assert not out.exists(), 'reconcile_existing_receipt'
    wrapper = json.loads((GOV / 'wrapper.stdout').read_bytes())
    cap = Path(wrapper['receipt']).parent
    assert cap.is_relative_to(GOV / 'capture')
    receipt = json.loads((cap / 'receipt.json').read_bytes())
    execution = receipt['execution']
    result_path = cap / receipt['result_slice']['file']
    raw_result = result_path.read_bytes()
    assert sha(raw_result) == receipt['result_slice']['sha256']
    result = json.loads(raw_result)
    assert result['session_id'] == receipt['session_id']
    parsed, parse_error = None, None
    complete = (execution['raw_complete'] is True and execution['native_exit_code'] == 0
                and result['exit_code'] == 0)
    if complete:
        try:
            parsed = parse_final(result['text'])
        except (AssertionError, ValueError, TypeError, KeyError) as exc:
            parse_error = type(exc).__name__ + ':' + str(exc)
    files = [p for p in GOV.iterdir() if p.is_file()] + [p for p in cap.iterdir() if p.is_file()]
    assert len(files) < 30 and sum(p.stat().st_size for p in files) < 4 * 1024 * 1024
    out.mkdir()
    rows = []
    for path in files:
        assert path.resolve() == path and path.is_relative_to(GOV)
        raw = path.read_bytes()
        assert b'PRIVATE KEY-----' not in raw
        dst = out / 'sources' / path.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(raw)
        rows.append({'path': str(path), 'member': str(dst.relative_to(out)),
                     'sha256': sha(raw), 'bytes': len(raw)})
    receiving = {'schema': 'native_correction_custody_receipt_v1',
        'at_utc': datetime.now(timezone.utc).isoformat(), 'receiver': 'CODEX_MAIN_INTEGRATOR',
        'execution': execution, 'session_id': receipt['session_id'], 'native_result_sha256': sha(raw_result),
        'native_complete': complete, 'structured_correction_received': parsed is not None,
        'parse_error': parse_error, 'correction': parsed, 'sources': rows,
        'scope': 'custody and same-contract repair intake only',
        'engineering_acceptance': False, 'registry_acceptance': False,
        'resource_registration': False, 'economic_execution': False}
    (out / 'receiving.json').write_text(json.dumps(receiving, ensure_ascii=False, indent=2))
    archive = out.with_suffix('.tar.gz')
    with tarfile.open(archive, 'x:gz') as stream:
        stream.add(out, arcname=out.name)
    print(json.dumps({'native_complete': complete, 'structured_received': parsed is not None,
        'parse_error': parse_error, 'sources': len(rows), 'archive': str(archive),
        'sha256': sha(archive.read_bytes()), 'bytes': archive.stat().st_size}))


if __name__ == '__main__':
    main()
