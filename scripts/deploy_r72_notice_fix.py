#!/usr/bin/env python3
"""Apply only the two reviewed R72 files under the existing publication lock."""
import argparse
import datetime
import hashlib
import json
import os
import stat
from pathlib import Path
import sys

ROOT = Path('/opt/quant-fabric')
STATE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/native-publication'
FILES = {
    'runtime/hub/qf_knowledge_publication/consumer.py':
        ('10_scripts/qf_knowledge_publication/consumer.py', 'b5cd49cb441c7c6c01d8c388c80a3991c00498069eed56da07fd18b9deafbcc6',
         'c1d503c470fed478478ada41c47bef7e6a3a01fd0ffa878650d3ae6a3f79dab0'),
    'runtime/hub/verify_drive_knowledge_scope.py':
        ('10_scripts/verify_drive_knowledge_scope.py', '2921e1eaab84322413c0272509fa25050b2d9e01938d93dae999042a9f69b8fe',
         'cf518e0104b40b540ef10c32327095a9b84fac5d92e915e18422b522242092a3'),
}

def digest(body):
    return hashlib.sha256(body).hexdigest()

def run(candidate, report, rollback=False):
    sys.path.insert(0, str(ROOT / '10_scripts'))
    from qf_knowledge_publication.publisher import writer
    from qf_knowledge_publication.contract import write_json, atomic_write
    candidate = candidate.resolve(strict=True)
    report = report.resolve()
    if not candidate.is_relative_to(ROOT / '07_installers') or not report.is_relative_to(ROOT / '04_reports'):
        raise ValueError('DEPLOY_SCOPE_REJECTED')
    report.mkdir(parents=True, exist_ok=True)
    with writer(STATE):
        prepared = []
        for source, (destination, before, reviewed) in FILES.items():
            target = ROOT / destination
            if target.resolve(strict=True) != target:
                raise ValueError('PHYSICAL_TARGET_REQUIRED')
            original = target.read_bytes()
            body = (candidate / source).read_bytes()
            if digest(body) != reviewed:
                raise ValueError('REVIEWED_CANDIDATE_MISMATCH')
            compile(body, destination, 'exec')
            preimage = report / (target.name + '.preimage')
            if rollback:
                if digest(original) != digest(body) or digest(preimage.read_bytes()) != before:
                    raise ValueError('ROLLBACK_CAS_REJECTED')
                body = preimage.read_bytes()
            elif digest(original) == digest(body):
                continue
            elif digest(original) != before:
                raise ValueError('DEPLOY_PREIMAGE_CHANGED')
            elif preimage.exists() and preimage.read_bytes() != original:
                raise ValueError('PREIMAGE_CONFLICT')
            prepared.append((target, original, body, preimage, stat.S_IMODE(target.stat().st_mode)))
        changes = []
        receipt_path = report / ('rollback.json' if rollback else 'deployment.json')
        if prepared and receipt_path.exists():
            raise ValueError('RECEIPT_ALREADY_EXISTS')
        try:
            for target, original, body, preimage, mode in prepared:
                if not rollback and not preimage.exists():
                    atomic_write(preimage, original)
                atomic_write(target, body)
                os.chmod(target, mode)
                if digest(target.read_bytes()) != digest(body):
                    raise ValueError('DEPLOY_READBACK_MISMATCH')
                changes.append({'path': str(target.relative_to(ROOT)), 'before': digest(original), 'after': digest(body)})
        except BaseException:
            for target, original, _, _, mode in prepared:
                atomic_write(target, original)
                os.chmod(target, mode)
            raise
        receipt = {'schema': 'r72-scoped-deployment/v1', 'at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   'status': 'ROLLED_BACK' if rollback else 'DEPLOYED', 'changes': changes,
                   'lock': str(STATE / 'publication-writer.lock'), 'live_state_modified': False,
                   'oauth_modified': False, 'canonical_acceptance': False}
        if receipt_path.exists():
            return dict(receipt, status='DEDUP_NOOP', original_receipt=str(receipt_path))
        write_json(receipt_path, receipt)
        return receipt

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--rollback', action='store_true')
    args = parser.parse_args()
    print(json.dumps(run(args.candidate, args.report, args.rollback), sort_keys=True))
