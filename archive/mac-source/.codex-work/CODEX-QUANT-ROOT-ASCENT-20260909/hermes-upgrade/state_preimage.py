"""Cold/quiesced, allowlisted state backup and explicit rollback; fixture-tested only.

Never handles .env, auth.json, config.yaml, credentials, or user prompts in output.
Production calls require the integrating operator to supply the authorization flag.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3

BASE = Path(__file__).resolve().parent
PRODUCTION = Path('/opt/quant-fabric/09_configs/hermes')
FILES = ('state.db', 'kanban.db', 'cron/jobs.json', 'cron/executions.db',
         'cron/deliveries.db', 'cron/notepad.db', 'cron/suggestions.json', 'sessions/sessions.json')

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def checked(root, name):
    p = root / name
    assert p.resolve().is_relative_to(root.resolve()), 'Escaping state path'
    assert not p.is_symlink(), 'Symlink state file refused'
    return p

def snapshot(home, out):
    assert not out.exists(), 'Never overwrite a preimage'
    assert not out.resolve().is_relative_to(home.resolve()), 'Preimage cannot be inside state home'
    out.mkdir(parents=True, mode=0o700)
    manifest = []
    for name in FILES:
        src = checked(home, name)
        entry = {'path': name, 'exists': src.exists()}
        if src.exists():
            dest = out / name
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if src.suffix == '.db':
                with sqlite3.connect(src.as_uri() + '?mode=ro', uri=True) as reader:
                    with sqlite3.connect(dest) as writer:
                        reader.backup(writer, pages=256, sleep=0.02)
                        assert writer.execute('PRAGMA quick_check').fetchone() == ('ok',)
            else:
                shutil.copyfile(src, dest)
            os.chmod(dest, 0o600)
            entry.update(sha256=digest(dest), mode=src.stat().st_mode & 0o777,
                         uid=src.stat().st_uid, gid=src.stat().st_gid)
        manifest.append(entry)
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest

def restore(home, preimage, quarantine):
    manifest = json.loads((preimage / 'manifest.json').read_text())
    assert [e['path'] for e in manifest] == list(FILES), 'Unexpected backup manifest'
    assert not quarantine.exists(), 'Never overwrite quarantine'
    for e in manifest:
        checked(home, e['path'])
        if e['exists']:
            p = checked(preimage, e['path'])
            assert digest(p) == e['sha256'], 'Preimage hash mismatch'
    quarantine.mkdir(parents=True, mode=0o700)
    for e in manifest:
        name = e['path']
        dest = checked(home, name)
        for suffix in ('', '-wal', '-shm') if name.endswith('.db') else ('',):
            current = checked(home, name + suffix)
            if current.exists():
                held = quarantine / (name + suffix)
                held.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.replace(current, held)
        if e['exists']:
            dest.parent.mkdir(parents=True, exist_ok=True)
            temp = dest.with_name(dest.name + '.restore-tmp')
            with temp.open('xb') as target, (preimage / name).open('rb') as source:
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
            os.chmod(temp, e['mode'])
            if os.geteuid() == 0:
                os.chown(temp, e['uid'], e['gid'])
            os.replace(temp, dest)

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('mode', choices=('snapshot', 'restore'))
    p.add_argument('--home', type=Path, required=True)
    p.add_argument('--preimage', type=Path, required=True)
    p.add_argument('--quarantine', type=Path)
    p.add_argument('--confirm-all-writers-quiesced', action='store_true', required=True)
    p.add_argument('--authorize-production-state', action='store_true')
    p.add_argument('--confirm-no-post-switch-business-writes', action='store_true')
    a = p.parse_args()
    if not __debug__:
        raise SystemExit('Optimized Python execution is not permitted')
    assert a.home.is_absolute() and a.preimage.resolve().is_relative_to(BASE)
    assert a.home.resolve().is_relative_to(BASE) or (a.home.resolve() == PRODUCTION and a.authorize_production_state)
    if a.home.resolve() == PRODUCTION:
        import platform
        import urllib.request
        assert platform.node() == 'cloud-hub-01', 'Production hostname mismatch'
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for key, value in (('region-id', 'cn-hongkong'), ('instance-id', 'i-j6c5p1lit9c8w4oq4wlr')):
            with opener.open('http://100.100.100.200/latest/meta-data/' + key, timeout=3) as response:
                assert response.read(256).decode() == value, 'Production identity mismatch'
    os.umask(0o077)
    if a.mode == 'snapshot':
        snapshot(a.home, a.preimage)
    else:
        assert a.confirm_no_post_switch_business_writes and a.quarantine
        assert a.quarantine.resolve().is_relative_to(BASE)
        restore(a.home, a.preimage, a.quarantine)
    print('STATE_' + a.mode.upper() + '_COMPLETE; NO_ACCEPTANCE_CLAIM')
