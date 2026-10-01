"""Streamed on stdin, never installed remotely. Bounded reads and health GET only."""
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import urllib.request

ROOT = Path('/opt/quant-fabric')
H4 = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4'
EPOCH = H4 / 'future-receiver-r7/freeze/successor11-terminal-r7-20261001'
STATE = ROOT / '09_configs/research_settlement_receiver_state'
NATURAL = 'a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be'
SIGNATURE = ROOT / '15_hub_acceptance/0a46b121c1d52cc9d1ae9f27ee9b7dacc4496c06df946224d6b3323c8d11971f.2c906f2a8c7c49839cbc4fc27d5d2b1e.json'
LIMIT = 2097152
FILES = {}
CHECKS = []
COMMANDS = []
FAILURES = []
SERVICES = ('quant-fabric-self-operating-daemon.service', 'cloud-hub-api.service', 'cloud-hub-api-tls.service')


def audit(event, args):
    if event == 'open':
        path, mode, flags = args
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            raise RuntimeError('REMOTE_WRITES_DENIED')
        if isinstance(path, (str, bytes, os.PathLike)):
            name = os.fsdecode(path)
            if name.endswith('.key') or '/.env' in name or 'private_key' in name:
                raise RuntimeError('SECRET_READ_DENIED')
    if event in ('os.mkdir', 'os.remove', 'os.rename', 'os.chmod', 'os.rmdir', 'os.symlink', 'os.link', 'os.system'):
        raise RuntimeError('REMOTE_MUTATION_DENIED:' + event)
    if event == 'subprocess.Popen':
        argsv = args[1]
        allowed = (argsv[0] == 'systemctl' and argsv[1] in ('show', 'list-units')) or argsv == ['ss', '-ltn']
        if not allowed:
            raise RuntimeError('REMOTE_DISPATCH_DENIED')


sys.dont_write_bytecode = True
sys.addaudithook(audit)


def check(name, ok, **detail):
    CHECKS.append(dict(name=name, passed=bool(ok), **detail))


def read(path, retain=False):
    path = Path(path)
    if path in (Path('/etc/systemd/system/cloud-hub-api-tls.service'),):
        allowed = True
    else:
        allowed = path.is_relative_to(ROOT)
    if not allowed or path.resolve() != path:
        raise ValueError('nonphysical_or_foreign_path:' + str(path))
    if not path.exists():
        FILES[str(path)] = dict(exists=False)
        return None
    stat = path.stat()
    if not path.is_file() or stat.st_size > LIMIT:
        FILES[str(path)] = dict(exists=True, bytes=stat.st_size, read=False, skipped='NONFILE_OR_OVER_2MIB')
        return None
    with path.open('rb') as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('size_drift')
    row = dict(exists=True, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
               mode=oct(stat.st_mode & 0o777), inode=stat.st_ino, mtime_ns=stat.st_mtime_ns,
               unchanged_during_read=path.stat().st_mtime_ns == stat.st_mtime_ns)
    if retain or FILES.get(str(path), {}).get('base64'):
        row['base64'] = base64.b64encode(raw).decode()
    FILES[str(path)] = row
    return raw


def value(path, retain=True):
    raw = read(path, retain)
    if raw is None:
        raise ValueError('missing_or_oversized:' + str(path))
    return json.loads(raw)


def refpath(ref):
    relative = Path(ref['path'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('invalid_ref')
    return ROOT / relative


def pinned(ref, label, retain=False):
    p = refpath(ref)
    raw = read(p, retain)
    ok = raw is not None and hashlib.sha256(raw).hexdigest() == ref['sha256']
    check(label, ok, path=str(p), expected=ref['sha256'], actual=FILES[str(p)].get('sha256'))
    return raw


def command(args):
    try:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=8)
        row = dict(args=args, returncode=result.returncode, stdout=result.stdout[:32768], stderr=result.stderr[:2000])
    except Exception as exc:
        row = dict(args=args, error=type(exc).__name__ + ':' + str(exc))
    COMMANDS.append(row)
    return row


def health(url, context=None):
    row = dict(url=url, method='GET', certificate_trust_verified=context is None)
    try:
        with urllib.request.urlopen(url, timeout=5, context=context) as response:
            raw = response.read(65537)
            row.update(status=response.status, bytes=len(raw), response=raw[:65536].decode('utf-8', 'replace'))
            if hasattr(response, 'fp') and context is not None:
                row['certificate_trust_verified'] = False
    except Exception as exc:
        row['error'] = type(exc).__name__ + ':' + str(exc)
    return row


def main():
    started = datetime.now(timezone.utc).isoformat()
    assert socket.gethostname() == 'cloud-hub-01', 'WRONG_HOST'
    assert ROOT.resolve() == ROOT
    manifest = value(EPOCH / 'manifest.json')
    inputs = value(EPOCH / 'main-input.json')
    config = value(ROOT / '09_configs/research_settlement_receiver.json')
    proposed = value(EPOCH / 'receiver-config.proposed.json')
    deployment = value(EPOCH / 'deployment.json')
    actor = value(EPOCH / 'actor-receipt.json')
    registry_event = value(EPOCH / 'registry-event.json')
    signature = value(SIGNATURE)
    check('H61_signature_exact_user_pin', FILES[str(SIGNATURE)]['sha256'] ==
          '212ead5f0b5242b81869be9df1de662446dd2680703c02c46e781cfc3310ac0b')
    check('deployment_exact_user_pin', FILES[str(EPOCH / 'deployment.json')]['sha256'] ==
          '5116b2ec37d2bb1127a515ee9808fad5cfced2ca3e0a37fb54e632f6bf3eaffc')
    check('live_config_exact_proposed_bytes', read(ROOT / '09_configs/research_settlement_receiver.json') ==
          read(EPOCH / 'receiver-config.proposed.json'))
    for relative, digest in deployment['after'].items():
        pinned(dict(path=relative, sha256=digest), 'deployment_after:' + relative)
    pinned(config['relay'], 'candidate_relay_pin')
    check('live_relay_exact_candidate_bytes', read(ROOT / '10_scripts/research_settlement_relay.py') ==
          read(refpath(config['relay'])))
    for row in manifest['files']:
        pinned({k: row[k] for k in ('path', 'sha256')}, 'manifest_file:' + row['path'])
    check('manifest_matches_H61_and_config', FILES[str(EPOCH / 'manifest.json')]['sha256'] ==
          signature['manifest_sha256'] == config['engineering_manifest']['sha256'])
    pinned(config['operating_resource_revision'], 'resource_revision', True)
    resource = value(refpath(config['operating_resource_revision']))
    selected = value(refpath(resource['main_selected_upper']))
    check('selected_four_N_plus_three', selected['max_events'] == 4 and
          selected['limits']['additional_calls'] == 3 and selected['limits']['global_total'] ==
          selected['limits']['historical_debits'] + 3 and selected['limits']['parallel'] == 1 and
          selected['limits']['paid_retries'] == 0, limits=selected['limits'])
    check('unchanged_absolute_expiry', datetime.fromisoformat(config['expires_at']) ==
          datetime.fromisoformat('2026-10-02T07:27:28.466267Z'))
    source_raw = pinned(inputs['source_manifest'], 'dynamic_source_manifest', True)
    source = json.loads(source_raw)
    pins = source['consumer_migration_scope']['replacement_source_pins']
    check('source24_count', len(pins) == 24, count=len(pins), source=inputs['source_manifest'])
    for name, digest in pins.items():
        pinned(dict(path='10_scripts/' + name, sha256=digest), 'source24:' + name,
               retain=name in ('active_root_contract.py',))
    for key in ('entrypoints', 'import_modules'):
        for name, item in source['consumer_owner_scope'][key].items():
            p, digest = (Path(name), item) if key == 'entrypoints' else (Path(item['path']), item['sha256'])
            if not p.is_relative_to(ROOT):
                raise ValueError('foreign_owner')
            pinned(dict(path=str(p.relative_to(ROOT)), sha256=digest), 'source_owner:' + str(p))
    policy_ref = inputs['epoch']['policy']
    policy = json.loads(pinned(policy_ref, 'original_policy11', True))
    event = value(refpath(inputs['epoch']['event']))
    check('exact_natural_event_id', event['event_id'] == NATURAL, actual=event['event_id'])
    for ref in event['decisions']:
        pinned(ref, 'original_terminal_decision:' + ref['path'], True)
    decision002 = value(refpath(event['decisions'][1]))
    check('original002_literal_rejection', decision002.get('status') == 'PROPOSAL_REJECTED', status=decision002.get('status'))
    history = value(refpath(inputs['historical_intents']))
    receipts = value(refpath(inputs['historical_receipts']))
    for ref in history + receipts:
        pinned(ref, 'original_history:' + ref['path'])
    check('original3receipts_count', len(receipts) == 3, count=len(receipts))
    registry = value(ROOT / '09_configs/research_programs_v1.json')
    pointer = registry.get('development_supply', {})
    check('original_policy11_still_current', pointer.get('enabled') is True and
          {k: pointer.get(k) for k in ('path', 'sha256')} == policy_ref)
    old_registry = read(EPOCH / 'original-registry.preimage.json', True)
    check('original_registry_preimage_still_equal_live', old_registry == read(ROOT / '09_configs/research_programs_v1.json'))
    for path in ('14_ledgers/research_development_supply_state.json', '14_ledgers/research_program_state.json'):
        read(ROOT / path, True)
    projection = value(ROOT / '14_ledgers/canonical_delivery_registry_state.json')
    for manifest_path, sigpath, expected_event in ((EPOCH / 'manifest.json', SIGNATURE, registry_event),):
        rows = [r for r in projection.get('deliveries', []) if r.get('manifest_path') == str(manifest_path)]
        check('current_original_registry_exact_event', rows == [expected_event], rows=rows)
        check('actor_manifest_signature_registry_bindings', actor['manifest'] == config['engineering_manifest']
              and refpath(actor['signature']) == sigpath and actor['signature']['sha256'] == FILES[str(sigpath)]['sha256']
              and actor['registry_readback']['sha256'] == FILES[str(EPOCH / 'registry-event.json')]['sha256'])
    source_rows = [r for r in projection.get('deliveries', []) if r.get('manifest_path') == str(refpath(inputs['source_manifest']))]
    check('source_current_canonical_row', len(source_rows) == 1 and source_rows[0].get('canonical_accepted') is True
          and source_rows[0].get('canonical_revalidation_required') is False
          and source_rows[0].get('manifest_sha256') == inputs['source_manifest']['sha256'], rows=source_rows)
    if len(source_rows) == 1:
        source_sig = Path(source_rows[0]['acceptance_evidence_path'])
        source_signature = value(source_sig)
        check('source_signature_exact_projection_hash', FILES[str(source_sig)]['sha256'] == source_rows[0]['acceptance_evidence_sha256'])
        check('source_signature_root_binding', source_signature['active_root_sha256'] == signature['active_root_sha256'] == manifest['active_root_sha256'])
    ledger_raw = read(ROOT / '14_ledgers/canonical_delivery_registry.jsonl')
    if ledger_raw is not None:
        ledger_rows = [json.loads(line) for line in ledger_raw.splitlines() if line.strip()]
        target_rows = [r for r in ledger_rows if r.get('manifest_path') == str(EPOCH / 'manifest.json')]
        check('registry_event_latest_exact_ledger_row', bool(target_rows) and target_rows[-1] == registry_event,
              matching_event_count=sum(r.get('event_id') == registry_event['event_id'] for r in ledger_rows))
    qcontrol = ROOT / resource['purposes']['qualification']['control']
    natural = STATE / NATURAL
    observation = {}
    for label, directory in (('original_natural', natural), ('paid_engineering_qualification', qcontrol)):
        observation[label] = dict(directory=str(directory), exists=directory.exists(), files=[])
        if directory.exists():
            paths = sorted(p for p in directory.rglob('*') if p.is_file())
            if len(paths) > 64:
                raise ValueError('event_scope_file_bound')
            for p in paths:
                read(p, True)
                observation[label]['files'].append(str(p))
    read(EPOCH / 'qualification-native-outcome.json', True)
    native_paths = sorted(STATE.rglob('launch-intent.json'))
    if len(native_paths) > 128:
        raise ValueError('original_inventory_bound')
    native_inventory = []
    for p in native_paths:
        v = value(p, retain=p.is_relative_to(natural) or p.is_relative_to(qcontrol))
        if 'native-attempts' in p.relative_to(STATE).parts:
            native_inventory.append(dict(path=str(p.relative_to(ROOT)), sha256=FILES[str(p)]['sha256'],
                                         unit=v.get('unit'), status=v.get('status'), resource_revision=v.get('resource_revision')))
    for service in SERVICES:
        command(['systemctl', 'show', service, '--property=ActiveState,SubState,MainPID,ExecMainStatus,ActiveEnterTimestamp,FragmentPath', '--no-pager'])
    command(['systemctl', 'list-units', 'qf-native-*', 'qf-settlement-*', 'qf-source-qualification*',
             '--state=active,activating,deactivating', '--no-legend', '--plain', '--no-pager'])
    listeners = command(['ss', '-ltn'])
    tls_unit = read(Path('/etc/systemd/system/cloud-hub-api-tls.service'))
    tls_ports = []
    if tls_unit:
        tls_ports = [int(p) for p in re.findall(rb'--port(?:=|\s+)(\d+)', tls_unit)]
    health_rows = [health('http://127.0.0.1:18081/health')]
    for port in tls_ports[:2]:
        health_rows.append(health('https://127.0.0.1:' + str(port) + '/health', ssl._create_unverified_context()))
    # Observe again without triggering any event. A heartbeat is never execution proof.
    ending = {str(p): read(p) for p in (ROOT / '09_configs/research_settlement_receiver.json',
             ROOT / '10_scripts/research_settlement_relay.py', EPOCH / 'deployment.json', refpath(policy_ref),
             *[refpath(r) for r in event['decisions']])}
    result = dict(started=started, finished=datetime.now(timezone.utc).isoformat(), hostname=socket.gethostname(),
        python=sys.version, root=str(ROOT), files=FILES, checks=CHECKS, commands=COMMANDS,
        health=health_rows, tls_ports=tls_ports, observation=observation, native_inventory=native_inventory,
        natural_id=NATURAL, qualification_control=str(qcontrol), read_only=True,
        candidate_code_executed=False, business_entrypoints_invoked=False, model_calls=0,
        signature_or_key_execution=False, secrets_read=False, remote_files_written=0,
        cryptographic_HMAC_reverification=False, no_heartbeat_to_execution_inference=True)
    print(json.dumps(result, sort_keys=True))


try:
    main()
except BaseException as exc:
    print(json.dumps(dict(error=type(exc).__name__ + ':' + str(exc), files=FILES, checks=CHECKS,
                         commands=COMMANDS, remote_files_written=0, partial=True), sort_keys=True))
    raise
