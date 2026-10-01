"""Prepared native Hermes review runner. Dry-run unless Main supplies --launch.

No implementation edits, key inspection, acceptance invocation or automatic retry.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
JUDGE = Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912')
REVISION = '939e45c91d751fadd94dcd1b873ac3cb44846213'
HELPERS = {
    '/opt/quant-fabric/10_scripts/hub_canonical_accept.py': 'b8c2b871aabb7d056b78613704c1a62817ea30af94f7a64035b62e809118318d',
    '/opt/quant-fabric/10_scripts/canonical_delivery_registry.py': 'e2942c81be766ce56f1547e758338530669e7c74ffbf798df85e58c78cfa5aff',
}


def validate(bindings):
    required = {'manifest', 'identity', 'delivery_identity', 'deployment_receipt', 'modules',
                'worker', 'review_output_dir', 'owner_deadline_utc'}
    if set(bindings) != required:
        raise ValueError('binding_fields')
    if not re.fullmatch('[0-9a-f]{64}', bindings['delivery_identity']):
        raise ValueError('delivery_identity')
    modules = bindings['modules']
    if not isinstance(modules, list) or len(modules) != 6 or len({m['path'] for m in modules}) != 6:
        raise ValueError('exactly_six_affected_modules')
    worker = bindings['worker']
    if set(worker) != {'version', 'source_hash', 'package_hash', 'manifest_identity_hash', 'manifest', 'package'}:
        raise ValueError('worker_fields')
    if worker['version'] != '1.1.23.132':
        raise ValueError('worker132_required')
    for key in ('source_hash', 'package_hash', 'manifest_identity_hash'):
        if not re.fullmatch('[0-9a-f]{64}', worker[key]):
            raise ValueError('worker_pin')
    references = [bindings[k] for k in ('manifest', 'identity', 'deployment_receipt')]
    references += modules + [worker['manifest'], worker['package']]
    for ref in references:
        if set(ref) != {'path', 'sha256'} or not re.fullmatch('[0-9a-f]{64}', ref['sha256']):
            raise ValueError('reference_pin')
        path = Path(ref['path'])
        if not path.is_absolute() or '..' in path.parts or any(
                any(word in part.lower() for word in ('secret', 'credential', 'signing_key', 'private_key'))
                or part.lower() in {'keys', '.ssh'} for part in path.parts):
            raise ValueError('forbidden_reference')
        if not any(path.is_relative_to(Path('/opt/quant-fabric')/name)
                   for name in ('04_reports', '10_scripts', '11_packages')):
            raise ValueError('public_reference_scope')
    if any(Path(m['path']).parent != Path('/opt/quant-fabric/10_scripts')
           or Path(m['path']).suffix != '.py' for m in modules):
        raise ValueError('module_scope')
    out = Path(bindings['review_output_dir'])
    if not out.is_absolute() or '..' in out.parts or not out.is_relative_to(Path('/opt/quant-fabric/04_reports')):
        raise ValueError('review_output_scope')
    deadline = datetime.fromisoformat(bindings['owner_deadline_utc'].replace('Z', '+00:00'))
    if deadline.tzinfo is None:
        raise ValueError('deadline_timezone')
    return references, deadline


def command(prompt):
    return ['/usr/bin/timeout', '--signal=TERM', '--kill-after=30s', '600s', '/usr/bin/nice', '-n', '15',
            str(JUDGE/'venv/bin/hermes'), 'chat', '-Q', '--provider', 'deepseek', '--model', 'deepseek-flash',
            '--reasoning', 'max', '--toolsets', 'terminal,file', '--max-turns', '30', '--run-budget', '570',
            '--query-file', str(prompt)]


def digest_file(path):
    path = Path(path)
    if any(part.is_symlink() for part in (path, *path.parents)) or not path.is_file() or path.stat().st_size > 64*1024*1024:
        raise ValueError('bounded_regular_explicit_file_required')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bindings', type=Path, required=True)
    parser.add_argument('--launch', action='store_true', help='Main-only explicit launch after combined freeze')
    args = parser.parse_args()
    bindings = json.loads(args.bindings.read_bytes())
    references, deadline = validate(bindings)
    out = Path(bindings['review_output_dir'])
    prompt = (HERE/'REVIEW_REQUEST.template.md').read_text().replace('{{BINDINGS_JSON}}', json.dumps(bindings, indent=2))
    cmd = command(out/'request.md')
    if not args.launch:
        print(json.dumps({'prepared_only': True, 'launched': False, 'command': cmd,
                          'request': prompt, 'approval_override': False}, indent=2))
        return
    if (deadline-datetime.now(timezone.utc)).total_seconds() < 630:
        raise ValueError('insufficient_deadline_reserve')
    if out.exists():
        raise ValueError('reconcile_existing_review_no_automatic_retry')
    for ref in references + [dict(path=p, sha256=h) for p, h in HELPERS.items()]:
        if digest_file(ref['path']) != ref['sha256']:
            raise ValueError('frozen_public_input_changed:' + ref['path'])
    identity = json.loads(Path(bindings['identity']['path']).read_bytes())
    if identity.get('delivery_identity') != bindings['delivery_identity']:
        raise ValueError('frozen_identity_mismatch')
    if subprocess.check_output(['git', '-C', str(JUDGE), 'rev-parse', 'HEAD'], text=True).strip() != REVISION:
        raise ValueError('judge_changed')
    os.umask(0o077)
    out.mkdir(mode=0o700)
    (out/'request.md').write_text(prompt)
    def record(name, value):
        with (out/name).open('x') as handle:
            json.dump(value, handle, indent=2)
    env = dict(os.environ)
    for key in ('HERMES_YOLO_MODE', 'HERMES_ACCEPT_HOOKS'):
        env.pop(key, None)
    env['HERMES_HOME'] = '/opt/quant-fabric/09_configs/hermes'
    record('launch.json', dict(at=datetime.now(timezone.utc).isoformat(), command=cmd, target=bindings,
        request_sha256=digest_file(out/'request.md'), judge_revision=REVISION,
        approval_override=False, automatic_retry=False))
    log = out/'native-output.private.log'
    with log.open('xb') as handle:
        process = subprocess.Popen(cmd, cwd=out, env=env, stdin=subprocess.DEVNULL,
                                   stdout=handle, stderr=subprocess.STDOUT)
        record('process.json', {'pid': process.pid})
        rc = process.wait()
    record('exit.json', dict(at=datetime.now(timezone.utc).isoformat(), returncode=rc,
                            output_sha256=digest_file(log), exit_is_not_acceptance=True))


if __name__ == '__main__':
    main()
