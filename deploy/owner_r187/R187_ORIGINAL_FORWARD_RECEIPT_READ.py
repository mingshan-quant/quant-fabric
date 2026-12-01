"""One-time Owner adoption reads original forward outbox; no signer or POST."""
import json
import subprocess
import time

D = ['/Users/macmini/.local/bin/docker', '--context', 'colima-quant-fabric']

READ = r'''
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import re
import sys
import zipfile


def paper_selection(root, config_sha256):
    from continuing_plan import _safe

    config = _safe(root, 'config/forward_prepare.json').read_bytes()
    if sha256(config).hexdigest() != config_sha256:
        raise ValueError('SELECTED_PAPER_FORWARD_CONFIG_CHANGED')
    forward = json.loads(config)
    generated = forward.get('generated_return_selection')
    if 'generated_return_selection' in forward:
        if (not isinstance(generated,dict) or generated.get('family') != 'GENERATED_PAST_RETURN_1H'
                or forward.get('paper_engine') != '2026.11'
                or 'paper_shadow' in forward or 'paper_shadow_rollover' in forward):
            raise ValueError('SELECTED_REGISTERED_PAPER_CONFIG_REQUIRED')
        configured = {'selection_id':generated.get('prereg_sha256')}
    else:
        configured = forward.get('paper_shadow')
    if (not isinstance(configured, dict) or set(configured) != {'selection_id'}
            or not isinstance(configured['selection_id'], str)
            or not re.fullmatch('[0-9a-f]{64}', configured['selection_id'])):
        raise ValueError('SELECTED_PAPER_CONFIG_REQUIRED')
    path = _safe(root, 'state/native_paper_selections/'+configured['selection_id']+'.json')
    try:
        selected = json.loads(path.read_bytes())
    except FileNotFoundError:
        return None
    if (selected['selection_id'] != configured['selection_id']
            or not all(isinstance(selected[key], str) and re.fullmatch('[0-9a-f]{64}', selected[key])
                for key in ('checkpoint_id', 'origin_trial_record_id', 'prepared_sha256'))
            or selected['package_id'] != 'research-01-forward-'+selected['checkpoint_id'][:32]):
        raise ValueError('SELECTED_PAPER_IDENTITY_CHANGED')
    if generated is not None:
        pin = forward['eligibility_inputs']['registered_probe_plan_ref']['sha256']
        if not isinstance(pin,str) or not re.fullmatch('[0-9a-f]{64}',pin):
            raise ValueError('SELECTED_REGISTERED_PAPER_PLAN_REQUIRED')
        return dict(selected,registered_plan_sha256=pin)
    return selected


def read_rows(root, before, paper_config_sha256=None, expected_fee_sha256=None):
    sys.path[:0] = [str(root), str(root/'producer')]
    from supply_core import digest as canonical_digest

    now = datetime.now(timezone.utc)
    before = set(before)
    if expected_fee_sha256 is not None and (not paper_config_sha256
            or not re.fullmatch('[0-9a-f]{64}', expected_fee_sha256)):
        raise ValueError('REGISTERED_RECEIPT_FEE_PIN_REQUIRED')
    selected = None
    if paper_config_sha256 is None:
        paths = sorted((root/'outbox').glob('research-01-forward-*.queued'))
    else:
        selected = paper_selection(root, paper_config_sha256)
        if expected_fee_sha256 is not None and (not selected or 'registered_plan_sha256' not in selected):
            raise ValueError('REGISTERED_RECEIPT_FEE_SELECTION_REQUIRED')
        if selected is None:
            return {'at': now.isoformat(), 'rows': []}
        path = root/'outbox'/(selected['package_id']+'.queued')
        paths = [path] if path.exists() else []

    rows = []
    for path in paths:
        row = json.loads(path.read_bytes())
        digest = row['manifest_sha256']
        if selected is not None and (row['package_id'], row['checkpoint_id']) != (
                selected['package_id'], selected['checkpoint_id']):
            raise ValueError('SELECTED_PAPER_OUTBOX_IDENTITY_CHANGED')
        if digest in before:
            continue
        state = row.get('status')
        brief = dict(digest=digest, status=state, outbox=str(path), package_id=row['package_id'])
        if state == 'VERIFIED':
            archive = Path(row['zip'])
            assert archive.is_file() and not archive.is_symlink() and archive.is_relative_to(root/'packages')
            raw = archive.read_bytes()
            assert sha256(raw).hexdigest() == row['archive_sha256']
            with zipfile.ZipFile(archive) as package:
                manifest_raw = package.read('manifest.json')
                manifest = json.loads(manifest_raw)
                fragment = json.loads(package.read('config_fragment.json'))
                for name, meta in manifest['files'].items():
                    data = package.read(name)
                    assert len(data) == meta['bytes'] and sha256(data).hexdigest() == meta['sha256']
            receipt_raw = (root/row['receipt_ref']).read_bytes()
            assert sha256(receipt_raw).hexdigest() == row['receipt_sha256']
            receipt = json.loads(receipt_raw)
            assert receipt == row['receipt'] and receipt['manifest_sha256'] == digest
            assert receipt['receipt_id'] == 'package-'+digest and receipt['status'] == 'VERIFIED'
            assert canonical_digest({k:v for k,v in manifest.items() if k != 'signature'}) == digest
            assert manifest['producer_id'] == 'research-01'
            assert row['package_id'] == 'research-01-forward-'+row['checkpoint_id'][:32]
            expiry = datetime.fromisoformat(manifest['expires_at'].replace('Z', '+00:00'))
            assert expiry <= datetime.fromisoformat(row['not_after'].replace('Z', '+00:00'))
            brief.update(checkpoint_id=row['checkpoint_id'], not_after=row['not_after'], receipt_id=receipt['receipt_id'],
                receipt_ref=row['receipt_ref'], receipt_sha256=row['receipt_sha256'], archive_sha256=row['archive_sha256'],
                expires_at=manifest['expires_at'], expired=now >= expiry, pairs=fragment['pairs'],
                producer_id=manifest['producer_id'], received_at=row['received_at'])
            if selected is not None:
                from consume_feedback import NR_TWO_PAIR, _bar_replay_rule
                from continuing_plan import _safe
                rule = _bar_replay_rule(root, digest)
                prepared_ref = {'sha256': selected['prepared_sha256'],
                    'path': 'freeze/forward/'+selected['origin_trial_record_id']+'-'+selected['checkpoint_id']+'/PREPARED.json'}
                if 'registered_plan_sha256' in selected:
                    # The official image's isolated Python omits both its Freqtrade
                    # checkout and user-site dependencies. Use the resident's fixed
                    # image paths for the same independent strategy reconstruction.
                    sys.path.extend(['/freqtrade', '/home/ftuser/.local/lib/python3.14/site-packages'])
                    import generated_return_replay as replay
                    prepared_ref['path']='freeze/forward/return-'+selected['checkpoint_id']+'/PREPARED.json'
                    if (not rule or rule.get('rule')!=replay.KIND or rule.get('engine')!='2026.11'
                            or rule.get('package_sha256')!=digest or rule.get('prepared_ref')!=prepared_ref
                            or rule.get('manifest_file_sha256')!=sha256(manifest_raw).hexdigest()):
                        raise ValueError('SELECTED_REGISTERED_REPLAY_ORIGINAL_REQUIRED')
                    replay.verify_rule(root,rule)
                    metadata=json.loads(_safe(root,prepared_ref['path']).read_bytes())['publish_kwargs']['outbox_metadata']
                    deployment=json.loads(_safe(root,metadata['deployment_ref']['path']).read_bytes())
                    if expected_fee_sha256 is not None and deployment['execution_fee_quote']['sha256'] != expected_fee_sha256:
                        raise ValueError('REGISTERED_RECEIPT_FEE_ORIGINAL_CHANGED')
                    if (metadata['prereg_ref']['sha256']!=selected['selection_id']
                            or deployment['registered_probe_plan_ref']['sha256']!=selected['registered_plan_sha256']
                            or deployment['origin_trial_record_id']!=selected['origin_trial_record_id']):
                        raise ValueError('SELECTED_REGISTERED_REPLAY_BINDING_CHANGED')
                elif (not rule or rule.get('comparison_scope') != NR_TWO_PAIR
                        or rule['registration_scope'] != 'NEW_PACKAGE_PRIOR_UPLOAD'
                        or rule['prepared_ref'] != prepared_ref
                        or rule['manifest_file_sha256'] != sha256(manifest_raw).hexdigest()
                        or rule['shadow_arm']['run_id'] != 'paper-'+digest[:32]):
                    raise ValueError('SELECTED_PAPER_REPLAY_ORIGINAL_REQUIRED')
                signing = _safe(root, 'freeze/forward_signing/'+selected['package_id']+'.json')
                expected = {'unsigned_manifest': {k:v for k,v in manifest.items() if k != 'signature'},
                    'shadow_arm': rule['shadow_arm']}
                if json.loads(signing.read_bytes()) != expected:
                    raise ValueError('SELECTED_PAPER_SIGNING_ORIGINAL_CHANGED')
                brief['paper_selection_id'] = selected['selection_id']
        rows.append(brief)
    return {'at': now.isoformat(), 'rows': rows}


if __name__ == '__main__':
    if len(sys.argv) not in (1, 2, 3):
        raise ValueError('FORWARD_RECEIPT_READ_ARGUMENTS')
    print(json.dumps(read_rows(Path('/qf/runtime'), json.load(sys.stdin), *sys.argv[1:])))
'''


def read_original_forward_rows(container_id, before, *, paper_config_sha256=None, expected_fee_sha256=None):
    argv = D+['exec', '-i', container_id, '/usr/local/bin/python3.14', '-I', '-B', '-c', READ]
    if paper_config_sha256 is not None:
        argv.append(paper_config_sha256)
    if expected_fee_sha256 is not None:
        if paper_config_sha256 is None:
            raise ValueError('REGISTERED_RECEIPT_FEE_PIN_REQUIRED')
        argv.append(expected_fee_sha256)
    result = subprocess.run(argv, input=json.dumps(list(before)).encode(), capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', 'replace'))
    return json.loads(result.stdout)


def wait_original_unique_receipt(container_id, before, deadline_seconds=180, *, paper_config_sha256=None):
    end = time.monotonic()+deadline_seconds
    while True:
        original = read_original_forward_rows(container_id, before, paper_config_sha256=paper_config_sha256)
        valid = [row for row in original['rows'] if row['status'] == 'VERIFIED' and not row['expired']]
        if valid:
            # Ordinary adoption still uses the latest valid original. A pinned
            # paper config yields only the selected prospective receipt.
            return max(valid, key=lambda row: (row['expires_at'], row['received_at'], row['digest']))
        if time.monotonic() >= end:
            raise RuntimeError('ORIGINAL_FORWARD_RECEIPT_NOT_READY_INSPECT:'+json.dumps(original))
        time.sleep(2)
