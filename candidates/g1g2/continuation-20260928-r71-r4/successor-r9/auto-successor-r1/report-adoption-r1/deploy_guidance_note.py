"""Exact two-document CAS; never change approval settings or sign acceptance."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT = Path('/opt/quant-fabric')
HERE = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/report-adoption-r1'
PINS = {
    '09_configs/hermes/skills/devops/quant-fabric/SKILL.md': (
        '13b99f17d665839dcabc3c44c23b5bbf9d73b33076134127b0ee30bce9b2dc01',
        'cd44f84d76859b12aae0406d0a75fc2eaeb20d53ef618bc53f04f7b33784f526'),
    '09_configs/hermes/memories/USER.md': (
        '0fffefa49257ea4e4d4b807021d4236237584ac618d6933c26fc863c7c88025c',
        '0846d44a9ae1b255288b33981dfcc7b223b47e030996e25596a2ac343e4b22ab'),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace(path, expected, data):
    if path.is_symlink() or path.read_bytes() != expected:
        raise ValueError('concurrent_document_change:' + str(path))
    identity = path.stat()
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.guidance-cas-', delete=False) as stream:
            name = stream.name
            os.fchmod(stream.fileno(), identity.st_mode & 0o777)
            os.fchown(stream.fileno(), identity.st_uid, identity.st_gid)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_bytes() != expected:
            raise ValueError('document_changed_before_replace')
        os.replace(name, path)
        name = None
        if path.read_bytes() != data:
            raise ValueError('document_readback')
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


def main():
    import yaml
    receipt = HERE / 'guidance-deployment.json'
    if receipt.exists():
        existing = json.loads(receipt.read_text())
        if existing['status'] != 'DEPLOYED_READ_BACK_NOT_HERMES_ACCEPTANCE':
            raise ValueError('previous_failed_deployment_requires_diagnosis')
        for path, (_, after) in PINS.items():
            if sha((ROOT / path).read_bytes()) != after:
                raise ValueError('previous_deployment_changed')
        print(json.dumps({'idempotent': True, 'receipt_sha256': sha(receipt.read_bytes())}))
        return
    config = ROOT / '09_configs/hermes/config.yaml'
    config_before = config.read_bytes()
    approval = yaml.safe_load(config_before)['approvals']
    observed = {k: approval.get(k) for k in ('mode', 'timeout', 'cron_mode', 'single_query_mode',
                                           'mcp_reload_confirm', 'destructive_slash_confirm')}
    if (observed['mode'] != 'smart' or observed['timeout'] != 120 or
            observed['cron_mode'] != 'deny' or observed['single_query_mode'] != 'approve'):
        raise ValueError('effective_snapshot_requires_new_evidence_not_stale_doc_deploy')
    values = []
    for relative, (before, after) in PINS.items():
        path = ROOT / relative
        old, new = path.read_bytes(), (HERE / 'candidate' / relative).read_bytes()
        if sha(old) != before or sha(new) != after or path.is_symlink():
            raise ValueError('guidance_source_pin:' + relative)
        backup = HERE / 'deployment-preimage' / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open('xb') as stream:
            stream.write(old)
        values.append((path, old, new))
    changed = []
    outcome = {'at_utc': datetime.now(timezone.utc).isoformat(), 'implementation_owner': 'Codex',
        'scope': 'two_explanatory_paragraphs_no_approval_configuration_change',
        'config_sha256_before': sha(config_before), 'approvals_observed': observed,
        'pins': PINS, 'acceptance': False, 'restore_database': False, 'service_restarted': False}
    try:
        for path, old, new in values:
            replace(path, old, new)
            changed.append((path, old, new))
        if config.read_bytes() != config_before:
            raise ValueError('config_changed_during_doc_deployment')
        outcome['status'] = 'DEPLOYED_READ_BACK_NOT_HERMES_ACCEPTANCE'
    except Exception as error:
        failures = []
        for path, old, new in reversed(changed):
            try:
                replace(path, new, old)
            except Exception as restore_error:
                failures.append(type(restore_error).__name__ + ':' + str(restore_error))
        outcome.update(status='FAILED_CONDITIONAL_ROLLBACK', error=type(error).__name__ + ':' + str(error),
                       rollback_errors=failures)
    outcome['config_sha256_after'] = sha(config.read_bytes())
    with receipt.open('x') as stream:
        stream.write(json.dumps(outcome, ensure_ascii=False, sort_keys=True, indent=2) + '\n')
    print(json.dumps(outcome, ensure_ascii=False))
    if outcome['status'] != 'DEPLOYED_READ_BACK_NOT_HERMES_ACCEPTANCE':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
