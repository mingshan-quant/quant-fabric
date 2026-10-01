"""One report-only renderer-custody migration. No send API and no persistent code edits."""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import sys
import urllib.request
import uuid

ROOT = Path('/opt/quant-fabric')
RID = 'qf-daily-20260920-bj0600'
END = '2026-09-19T22:00:00+00:00'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def checked(root, ref):
    relative = Path(ref['path'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('UNSAFE_PATH')
    path = root/relative
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('SYMLINK_SUBJECT')
    if not path.is_file() or sha(path.read_bytes()) != ref['sha256']:
        raise ValueError('SUBJECT_HASH_MISMATCH:' + ref['path'])
    return path


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def no_send_intent(folder):
    # Absence of local intent is not retrospective proof about an external provider.
    for name in ('delivery.json', 'delivery_message.md'):
        p = folder/name
        if p.exists() or p.is_symlink():
            raise ValueError('EXISTING_INITIAL_SEND_MARKER:' + name)
    queue = folder/'revision_delivery'
    if queue.is_symlink():
        raise ValueError('CORRECTION_QUEUE_SYMLINK')
    if queue.exists():
        children = list(queue.iterdir())
        if len(children) > 64:
            raise ValueError('CORRECTION_QUEUE_BOUND')
        for child in children:
            if child.is_symlink() or not child.is_dir():
                raise ValueError('CORRECTION_QUEUE_ENTRY')
            for name in ('intent.json', 'terminal.json', 'provider-response.json'):
                p = child/name
                if p.exists() or p.is_symlink():
                    raise ValueError('EXISTING_CORRECTION_SEND_MARKER')
    return {'status': 'NO_LOCAL_SEND_INTENT_OBSERVED', 'external_provider_absence_proven': False}


def old_pair(root, package, plan, old, *, check_pointer=True):
    for ref in plan['immutable_history']:
        checked(root, ref)
    if check_pointer:
        checked(root, plan['old_pointer'])
    folder = old.directory(root, old.stamp(END))
    raw = (folder/'revisions/0001.json').read_bytes()
    body = (folder/'revisions/0001.md').read_bytes()
    report = json.loads(raw)
    if (report.get('revision') != 1 or report.get('report_id') != RID
            or old.render_markdown(report).encode() != body):
        raise ValueError('OLD_RENDERER_EXACT_PAIR_REQUIRED')
    if check_pointer:
        ready = old.read_ready(folder, old.stamp(END))
        if ready is None or ready[0] != report or ready[1] != body:
            raise ValueError('OLD_RENDERER_READ_READY_FAILED')
        return ready
    return report, body, None


def validate_new(mod, report, body):
    if (report.get('report_id') != RID or report.get('revision') != 2
            or report.get('supersedes_revision') != 1 or report.get('window') != mod.window_for(mod.stamp(END))
            or report.get('revision_kind') != 'LATE_CORRECTION'
            or report.get('separations', {}).get('status') != 'READ'
            or report.get('source_watermarks', {}).get('canonical', {}).get('status') != 'READ'
            or mod.render_markdown(report).encode() != body):
        raise ValueError('NEW_REVISION_SCOPE_OR_READINESS')


def migrate(root, package, plan, mod, old, sender, *, apply=False):
    """Single-process overrides are restored even on failure; files/modules stay unchanged."""
    end = mod.stamp(END)
    folder = mod.directory(root, end)
    if folder.resolve() != (root/'04_reports/operating_daily'/RID).resolve():
        raise ValueError('MIGRATION_SCOPE')
    original_ready, original_locked, original_render = mod.read_ready, mod.locked, mod.render_markdown
    proof = {'schema': 'scoped_report_renderer_custody_migration_v1', 'report_id': RID,
             'window_end': END, 'migration_only_fallback': True, 'persistent_reader_change': False,
             'sent': False, 'independent_acceptance': False, 'canonical_mutation': False}
    held = False
    fallback_count = 0

    @contextlib.contextmanager
    def scoped_lock(path):
        nonlocal held
        if Path(path) == folder/'generation.lock':
            with original_locked(path), original_locked(folder/'delivery.lock'):
                held = True
                try:
                    proof['send_state'] = no_send_intent(folder)
                    yield
                finally:
                    held = False
        elif Path(path) == folder/'delivery.lock' and held:
            yield
        else:
            with original_locked(path):
                yield

    def scoped_ready(target, target_end):
        nonlocal fallback_count
        current = original_ready(target, target_end)
        if current is not None:
            return current
        if Path(target) != folder or target_end != end or not held:
            return None
        ready = old_pair(root, package, plan, old)
        fallback_count += 1
        return ready

    def checked_render(report):
        text = original_render(report)
        if report.get('revision') == 2:
            # Run the real sender's body guard BEFORE generate writes revision bytes.
            if report.get('supersedes_revision') != 1 or report.get('separations', {}).get('status') != 'READ':
                raise ValueError('NEW_REVISION_REQUIRES_CORRECTED_SEPARATIONS')
            if report.get('source_watermarks', {}).get('canonical', {}).get('status') != 'READ':
                raise ValueError('NEW_REVISION_REQUIRES_CANONICAL_READ')
            proof['new_body_preflight'] = sender.preflight(text.encode())
        return text

    try:
        # Preview never opens producer locks or creates report files.
        if not apply:
            proof['send_state'] = no_send_intent(folder)
            baseline = old_pair(root, package, plan, old)
            now = datetime.now(timezone.utc)
            snapshot = mod.collect_snapshot(root, window_end=end, observed_at=now)
            report = mod.project_report(snapshot, as_of=now, generated_at=now, revision=2)
            report.update(seal=baseline[0]['seal'], supersedes_revision=1)
            report['delivery_migration'] = {'first_active_window_end': mod.iso(mod.FIRST_ACTIVE_END),
                'mode': 'ACTIVE_WINDOW', 'legacy_receipt_imported': False}
            body = original_render(report).encode()
            validate_new(mod, report, body)
            proof['new_body_preflight'] = sender.preflight(body)
            proof.update(status='PREVIEW_ONLY_NO_REPORT_WRITE', body_sha256=sha(body), characters=len(body.decode()))
            return proof
        mod.read_ready, mod.locked, mod.render_markdown = scoped_ready, scoped_lock, checked_render
        # This check is repeated while generate holds both existing producer locks.
        with scoped_lock(folder/'generation.lock'):
            old_pair(root, package, plan, old, check_pointer=False)
            ready = original_ready(folder, end)
            if ready and ready[0].get('revision') == 2:
                validate_new(mod, ready[0], ready[1])
                proof.update(status='REVISION_TWO_ALREADY_VALID_NO_REGEN',
                             pointer_sha256=sha((folder/'current.json').read_bytes()))
                return proof
            old_pair(root, package, plan, old)
            if set(p.name for p in (folder/'revisions').iterdir()) != {'0001.json', '0001.md'}:
                raise ValueError('PARTIAL_OR_FOREIGN_REVISION_REQUIRES_RECONCILIATION')
        # Let the existing generator own publication. Revalidate under its locks,
        # including after the small gap between the preflight and actual entry.
        @contextlib.contextmanager
        def publication_lock(path):
            with scoped_lock(path):
                if Path(path) == folder/'generation.lock':
                    old_pair(root, package, plan, old)
                    if set(p.name for p in (folder/'revisions').iterdir()) != {'0001.json', '0001.md'}:
                        raise ValueError('CONCURRENT_REVISION_PUBLICATION')
                yield
        mod.locked = publication_lock
        report = mod.generate(root, end=end, revise=True, existing_only=True,
                              if_changed=False, publish_compat=False)
        old_pair(root, package, plan, old, check_pointer=False)
        ready = original_ready(folder, end)
        if ready is None or ready[0] != report:
            raise ValueError('NEW_REVISION_CURRENT_READ_READY_FAILED')
        validate_new(mod, report, ready[1])
        proof.update(status='APPENDED_REVISION_TWO_NOT_SENT', supersedes_revision=1, revision=2,
                     fallback_uses=fallback_count, json_sha256=ready[2]['json']['sha256'],
                     body_sha256=ready[2]['md']['sha256'], characters=len(ready[1].decode()),
                     seal_sha256=sha((folder/'seal.json').read_bytes()),
                     pointer_sha256=sha((folder/'current.json').read_bytes()),
                     original_history_preserved=True,
                     next_consumer='Main separately invokes original delivery owner after fresh send-intent reconciliation')
        return proof
    finally:
        mod.read_ready, mod.locked, mod.render_markdown = original_ready, original_locked, original_render


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--mode', choices=['preview', 'append'], required=True)
    args = parser.parse_args()
    package = args.package.resolve()
    package.relative_to(ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/terminal-release-integrity/report-migration')
    if socket.gethostname() != 'cloud-hub-01':
        raise ValueError('HOST_IDENTITY')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for key, expected in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
        with opener.open('http://100.100.100.200/latest/meta-data/'+key, timeout=3) as response:
            if response.read(512).decode().strip() != expected: raise ValueError('TARGET_IDENTITY')
    plan = json.loads((package/'plan.json').read_bytes())
    checked(ROOT, plan['root_pointer'])
    for ref in plan['runtime_sources']:
        checked(ROOT, ref)
    old_path = checked(package, plan['old_renderer'])
    sys.path.insert(0, str(ROOT/'10_scripts'))
    mod = load(ROOT/'10_scripts/operating_report.py', '_scoped_live_report')
    old = load(old_path, '_frozen_historical_renderer')
    sender = mod.native_sender(ROOT)
    # Constructing sender and calling preflight do not call its send closure.
    try:
        receipt = migrate(ROOT, package, plan, mod, old, sender, apply=args.mode == 'append')
    except Exception as exc:
        receipt = {'status': 'MIGRATION_FAILED_RECONCILE_BEFORE_RETRY', 'mode': args.mode,
                   'error_type': type(exc).__name__, 'sent': False,
                   'partial_publication_possible': args.mode == 'append',
                   'history_preserved': all(
                       (ROOT/ref['path']).is_file()
                       and sha((ROOT/ref['path']).read_bytes()) == ref['sha256']
                       for ref in plan['immutable_history'])}
        code = str(exc)
        if code and all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_' for c in code):
            receipt['error_code'] = code
    output = package.parent/'receipts'
    output.mkdir(exist_ok=True)
    path = output/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
    with path.open('xb') as stream: stream.write((json.dumps(receipt, indent=2)+'\n').encode())
    print(json.dumps({'receipt_path':str(path), **receipt}))


if __name__ == '__main__':
    main()
