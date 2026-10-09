"""One pinned capsule cashflow comparison; no controller/SQL/backtest invocation."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import io
import zipfile

ROOT = Path('/opt/quant-fabric')
PINS = {
    'qf_native_execution_artifact.py': '8651304c8cb57b61ed1d8ba7b03e3e064eeff988673e8bd7d86307887c0d56a4',
    'qf_native_execution_contract.py': '765ea4a24297f2337ecc8178439c94ebc8369621c785eeaefa1264f73dfee673',
    'qf_research_cashflow.py': 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b',
}


def bounded(path, pin, limit):
    if path.resolve() != path or path.stat().st_size > limit:
        raise ValueError('physical_source_bound')
    raw = path.read_bytes()
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('source_identity:' + path.name)
    return raw


def audit(event, args):
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'os.spawn', 'os.exec')):
        raise RuntimeError('no_network_or_subprocess')
    if event == 'open':
        path, mode, flags = args
        if isinstance(path, (str, bytes, os.PathLike)):
            p = os.fsdecode(path)
            if p.endswith(('.key', '.env', '.pem')) or '/.ssh/' in p or '/09_configs/hermes/' in p:
                raise RuntimeError('secret_not_needed')
        if ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))):
            raise RuntimeError('no_write')
    if event in ('os.remove', 'os.rmdir', 'os.mkdir', 'os.rename', 'os.link', 'os.symlink', 'os.chmod', 'os.chown', 'os.truncate'):
        raise RuntimeError('no_write:' + event)


def differences(a, b, path=''):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(a.keys() | b.keys()):
            if key not in a or key not in b:
                out.append({'path': path + '/' + key, 'reported': a.get(key), 'recomputed': b.get(key),
                            'missing': 'reported' if key not in a else 'recomputed'})
            else:
                out.extend(differences(a[key], b[key], path + '/' + key))
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append({'path': path + '/length', 'reported': len(a), 'recomputed': len(b)})
        for i, (left, right) in enumerate(zip(a, b)):
            out.extend(differences(left, right, path + '/' + str(i)))
    elif a != b:
        row = {'path': path, 'reported': a, 'recomputed': b}
        try:
            left, right = Decimal(str(a)), Decimal(str(b))
            if left.is_finite() and right.is_finite():
                row['numeric_equal'] = left == right
        except Exception:
            pass
        out.append(row)
    return out


def main():
    producer_mode = sys.argv[1:] == ['--producer-v120']
    if sys.argv[1:] and not producer_mode:
        raise ValueError('only_fixed_producer_version_supported')
    source_root = ROOT / '10_scripts'
    pins = dict(PINS)
    if producer_mode:
        source_root = ROOT / '11_packages/staged_corrected_release_v120/tree'
        pins['qf_research_cashflow.py'] = '9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e'
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source_root))
    sys.addaudithook(audit)
    signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError('15s_bound')))
    signal.alarm(15)
    source_raw = {name: bounded(source_root / name, pin, 131072) for name, pin in pins.items()}
    producer_binding = None
    if producer_mode:
        release = source_root.parent
        manifest = json.loads(bounded(release / 'local-worker-client_windows_v1_manifest.json',
            '1893aef9222c1f379e1a64c2097ec49f3dc1ad340ab2e01f19baf153399a51ae', 262144))
        package = bounded(release / 'local-worker-client_windows_v1.zip',
            '925f5554a916baef48d45529a187b44de1633a2b120c73c97815526e4886f90b', 16777216)
        member_pins = dict(pins, **{'local_worker_client.py': 'bf07a55d57a5dd0856492228ebf7534f2ff427a5c6cceefc3cde004633e2a448'})
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            for name, pin in member_pins.items():
                entries = [item for item in archive.infolist() if Path(item.filename).name == name]
                if len(entries) != 1 or entries[0].file_size > 1048576:
                    raise ValueError('exact_release_member')
                member = archive.read(entries[0])
                if hashlib.sha256(member).hexdigest() != pin:
                    raise ValueError('release_member_pin:' + name)
        if manifest['package_hash'] != '925f5554a916baef48d45529a187b44de1633a2b120c73c97815526e4886f90b' or manifest['source_hash'] != member_pins['local_worker_client.py']:
            raise ValueError('historical_manifest_binding')
        producer_binding = {'release_path': str(release), 'manifest_sha256': '1893aef9222c1f379e1a64c2097ec49f3dc1ad340ab2e01f19baf153399a51ae',
            'package_hash': manifest['package_hash'], 'source_hash': manifest['source_hash'],
            'worker_version': manifest['worker_version'], 'exact_zip_members_verified': member_pins,
            'canonical_ledger_requeried': False}
    task = json.loads(bounded(ROOT / '11_packages/research_programs/economic-loop-btc-turnover-20260919-r1/throttle12.identity-r1.task.json',
                             '96a119fd3c6220fd7e3962782ebf5d59510464a8603ce8a1325a84b4821220ff', 100000))
    evidence = json.loads(bounded(ROOT / '03_evidence/inbox/2026-09-19T16-46-14_local-01_422a1d44c67b_freqtrade_min_backtest_local-01_20260919T164612Z.json',
                                 'dea57ab62f3648fc092c83c2e995ab0ebc18d591efe2b030823ac110a2100c69', 1000000))
    capsule = bounded(ROOT / '03_evidence/inbox/2026-09-19T16-46-10_local-01_79b8143c8aaa_native_execution_sources_0b5916d5d7d7e5fec8c3887354c89cbc29ade3a35fb659741b516a682f419c70.zip',
                      '0b5916d5d7d7e5fec8c3887354c89cbc29ade3a35fb659741b516a682f419c70', 33554432)
    import qf_native_execution_artifact as artifact
    import qf_native_execution_contract as contract
    import qf_research_cashflow as cashflow
    modules = (artifact, contract, cashflow)
    identities = [{'path': m.__file__, 'sha256': hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()}
                  for m in modules]
    if any(row['sha256'] != pins[Path(row['path']).name] for row in identities):
        raise ValueError('loaded_module_drift')
    ev = evidence.get('evidence', evidence)
    structured = ev['structured_backtest_result']
    _, parts = artifact.read_capsule(capsule)
    export = cashflow.load_export_bytes(parts['stats.json'])
    run = contract.check_execution(export, artifact.json_object(parts['export_metadata.json']), task['params'],
        task['params']['strategy_class'], parts['strategy.py'], artifact.json_object(parts['runtime_audit.json'])['freqtrade_version'],
        summary=structured, expected_run_seconds=tuple(artifact.execution_window(ev['backtest_command'])))
    original, current = structured['trade_cashflow_evidence'], run['cashflow']
    reproduced = artifact.recompute_native_execution(capsule, task['params'], structured,
                                                     artifact.execution_window(ev['backtest_command']))
    diff = differences(original, current)
    if len(diff) > 1024 or len(json.dumps(diff)) > 262144:
        raise ValueError('difference_export_bound')
    attestation = evidence.get('producer_attestation') or ev.get('producer_attestation') or {}
    result = {'observed_utc': datetime.now(timezone.utc).isoformat(), 'loaded_sources': identities,
        'reported_cashflow_sha256': original['canonical_sha256'], 'current_cashflow_sha256': current['canonical_sha256'],
        'reported_self_hash_matches': hashlib.sha256(cashflow.canonical_bytes({k: v for k, v in original.items() if k != 'canonical_sha256'})).hexdigest() == original['canonical_sha256'],
        'differences': diff, 'reported_totals': original.get('totals'), 'current_totals': current.get('totals'),
        'current_status': current['status'], 'current_valid': current['valid'], 'current_complete': current['complete'],
        'cashflow_count': original['count'], 'whole_cashflow_equal': original == current,
        'whole_native_report_equal': reproduced == structured['native_execution_conformance']['report'],
        'reproduced_native_conformant': reproduced['conformant'], 'producer_release_binding': producer_binding,
        'reported_contract': original.get('contract'), 'producer_attestation_runtime_identity': attestation.get('runtime_identity'),
        'top_level_evidence_keys': list(evidence), 'producer_versions': {k: ev.get(k) for k in ('python_version', 'freqtrade_version')},
        'parser_version': structured.get('parser_version'),
        'Provider_calls': 0, 'production_writes': False, 'canonical_or_SQL_read': False}
    print(json.dumps(result, ensure_ascii=True))


if __name__ == '__main__':
    main()
