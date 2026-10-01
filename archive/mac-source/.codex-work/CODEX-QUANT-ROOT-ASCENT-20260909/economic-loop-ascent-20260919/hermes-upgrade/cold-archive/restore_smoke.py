"""Future namespace-only native smoke; never execute against live state."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

EXPECTED = {
    'hermes-agent-v0.21.0-20260902T003000+0800': ('29112bef099274229cadff79cdff7bf7b99c4b77', '0.21.0'),
    'hermes-agent-v0.21.1-2237be355906-20260909': ('2237be355906fbe6065ce1815711eee52b2d646e', '0.21.1'),
}


def main():
    source = Path(sys.argv[1])
    home = Path(os.environ['HERMES_HOME']).resolve()
    assert source.parent == Path('/opt/quant-fabric/06_services/hermes')
    sha, version = EXPECTED[source.name]
    assert os.environ.get('QF_ARCHIVE_PRIVATE_NAMESPACE') == '1'
    assert os.readlink('/proc/self/ns/mnt') != os.environ['QF_HOST_MOUNT_NS']
    assert os.readlink('/proc/self/ns/net') != os.environ['QF_HOST_NET_NS']
    assert home.is_relative_to('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/hermes-upgrade/cold-archive')
    assert home.name == 'fixture-home' and not (home / 'state.db').exists()
    assert Path(sys.executable).is_relative_to(source / 'venv')
    assert importlib.metadata.version('hermes-agent') == version
    assert subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip() == sha
    sys.path.insert(0, str(source))

    def audit(event, args):
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(args[0])).resolve()
            if path.is_relative_to('/opt/quant-fabric/09_configs') or path.is_relative_to('/root'):
                raise PermissionError('No production/config/credential reads in archive smoke')

    sys.addaudithook(audit)
    import hermes_state
    assert Path(hermes_state.__file__).is_relative_to(source)
    db = hermes_state.SessionDB(db_path=home / 'state.db')
    db.create_session(session_id='archive-fixture', source='cli')
    db.append_message('archive-fixture', role='user', content='Synthetic archive drill only')
    assert db.get_messages('archive-fixture')[0]['content'] == 'Synthetic archive drill only'
    db.close()
    db = hermes_state.SessionDB(db_path=home / 'state.db')
    assert db.get_session('archive-fixture')['id'] == 'archive-fixture'
    db.close()
    with sqlite3.connect((home / 'state.db').as_uri() + '?mode=ro', uri=True) as conn:
        assert conn.execute('PRAGMA quick_check').fetchone() == ('ok',)
        schema = conn.execute('SELECT version FROM schema_version').fetchone()[0]
    print(json.dumps({'status': 'SYNTHETIC_RESTORED_RUNTIME_PASS', 'version': version, 'sha': sha,
                      'sqlite': sqlite3.sqlite_version, 'schema': schema, 'loaded_source': hermes_state.__file__,
                      'model_calls': False, 'historical_private_database_replayed': False}))


if __name__ == '__main__':
    main()
