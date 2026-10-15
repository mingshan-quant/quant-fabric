"""Local independent writer, started before the guarded window; no Gateway/Hub."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import unittest

HERE = Path(__file__).absolute().parent
sp = importlib.util.spec_from_file_location('home_fixtures', HERE / 'test_home_noop.py')
fixtures = importlib.util.module_from_spec(sp); sp.loader.exec_module(fixtures)

WRITER = r'''
import json,os,sys
from pathlib import Path
home,sdk=map(Path,sys.argv[1:]);counter=0
for line in sys.stdin:
    req=json.loads(line);op=req['op'];counter+=1
    if op=='churn':
        (home/'runtime').mkdir(mode=0o700,exist_ok=True)
        (home/'runtime'/('session-'+str(counter))).write_bytes(b'legitimate runtime fixture')
        (home/'sessions'/('active-'+str(counter)+'.json')).write_bytes(b'{}')
        (home/'logs'/('gateway-'+str(counter)+'.log')).write_bytes(b'fixture event\n')
        (home/'logs'/('rotation-'+str(counter))).mkdir(mode=0o700)
        (home/'logs/curator'/('run-'+str(counter))).mkdir(mode=0o700)
        for role in ('','sessions','logs','logs/curator'):
            p=home/role;st=p.stat();os.utime(p,ns=(st.st_atime_ns,st.st_mtime_ns+1000000))
    elif op=='append':
        p=(sdk if req.get('sdk') else home)/req['role']
        with p.open('ab') as f:f.write(b'changed by independent writer\n')
    elif op=='mode':(home/req['role']).chmod(0o755)
    elif op in ('replace','link'):
        p=home/req['role'];p.rename(p.with_name(p.name+'.retained'))
        if op=='replace':p.mkdir(mode=0o700)
        else:p.symlink_to(home/'logs',target_is_directory=True)
    elif op=='good':
        (home/'backups/config/config.yaml.good.99999999-external').write_bytes((home/'config.yaml').read_bytes())
    elif op=='legacy':(home/'config.yaml.bak.20260101').write_bytes(b'legacy sweep would write')
    else:raise ValueError('fixture operation')
    print(json.dumps({'ok':True}),flush=True)
'''


class CoexistenceTests(unittest.TestCase):
    setUp = fixtures.HomeTests.setUp
    tearDown = fixtures.HomeTests.tearDown
    guard = fixtures.HomeTests.guard
    refused = fixtures.HomeTests.refused
    discover = fixtures.HomeTests.discover

    @contextlib.contextmanager
    def writer(self):
        child = subprocess.Popen([sys.executable, '-I', '-B', '-c', WRITER, str(self.home), str(self.sdk)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def command(op, **kwargs):
            child.stdin.write(json.dumps(dict(op=op, **kwargs))+'\n');child.stdin.flush()
            self.assertEqual(child.stdout.readline().strip(), '{"ok": true}')
        try:yield command
        finally:
            child.stdin.close();child.wait(timeout=5)
            error=child.stderr.read();child.stdout.close();child.stderr.close()
            self.assertEqual(child.returncode,0,error)

    def directory_shapes(self):
        return {r:tuple(getattr((self.home/r).stat(),'st_'+k) for k in
                        ('dev','ino','mode','uid','gid','mtime_ns','size','nlink','ctime_ns'))
                for r in ('','sessions','logs','logs/curator')}

    def observe_churn(self,before,after):
        fields=('dev','ino','mode','uid','gid','mtime_ns','size','nlink','ctime_ns')
        self.observed_directory_fields={role:{
            'stable':[key for i,key in enumerate(fields) if before[role][i]==after[role][i]],
            'changed':[key for i,key in enumerate(fields) if before[role][i]!=after[role][i]]}
            for role in before}

    def test_initial_R4_false_refusal_reproduced_with_real_external_writer(self):
        with tarfile.open(HERE/'initial-r4-snapshot.tar') as archive:
            raw=archive.extractfile('./home_noop.fragment.py').read()
        ns=dict(self.ns)
        fixtures.selected(raw,['_report_home_noop_scope'],ns,self.sdk/'initial-home-helper.py')
        before=self.directory_shapes()
        with self.writer() as write:
            scope=ns['_report_home_noop_scope']()
            write('churn')
            self.refused(scope['recheck'],'HOME_NOOP_IDENTITY_DRIFT')
        after=self.directory_shapes()
        self.observe_churn(before,after)
        self.assertTrue(all(before[r][:5]==after[r][:5] for r in before))
        self.assertTrue(all(before[r][5:]!=after[r][5:] for r in before))

    def test_external_runtime_session_log_churn_coexists_with_native_noops(self):
        before=self.directory_shapes()
        files={p:p.read_bytes() for p in (self.config_path,self.soul,self.good)}
        with self.writer() as write:
            with self.guard() as state:
                write('churn')
                self.discover()
                write('churn')
        after=self.directory_shapes()
        self.observe_churn(before,after)
        self.assertTrue(all(before[r][:5]==after[r][:5] for r in before))
        self.assertTrue(all(before[r][5:]!=after[r][5:] for r in before))
        self.assertEqual(files,{p:p.read_bytes() for p in files})
        self.assertTrue(state['home_noop']['content_permissions_preserved'])
        self.assertTrue(state['home_noop']['ctime_changed_roles'])
        self.assertEqual(state['home_noop']['same_mode_chmod'],11)

    def test_same_process_unknown_write_still_denied_during_external_churn(self):
        target=self.home/'sessions/forbidden-local.json'
        with self.writer() as write:
            def attempt():
                with self.guard():
                    write('churn')
                    target.write_bytes(b'not authorized')
            self.refused(attempt,'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        self.assertFalse(target.exists())

    def test_external_critical_file_content_changes_still_refused(self):
        for role in ('config.yaml','SOUL.md','backups/config/'+self.good.name):
            with self.subTest(role=role):
                path=self.home/role;original=path.read_bytes()
                with self.writer() as write:
                    def attempt():
                        with self.guard():write('append',role=role)
                    self.refused(attempt,'HOME_NOOP_IDENTITY_DRIFT')
                path.write_bytes(original)
        with self.writer() as write:
            def source_drift():
                with self.guard():write('append',role='hermes_cli/config_backups.py',sdk=True)
            self.refused(source_drift,'HOME_NOOP_SOURCE_DRIFT')

    def test_external_directory_identity_mode_or_alias_change_still_refused(self):
        path=self.home/'sessions'
        for op in ('mode','replace','link'):
            with self.subTest(op=op):
                with self.writer() as write:
                    def attempt():
                        with self.guard():write(op,role='sessions')
                    self.refused(attempt,'HOME_NOOP_IDENTITY_DRIFT')
                if op=='mode':path.chmod(0o700)
                else:
                    if path.is_symlink():path.unlink()
                    else:path.rmdir()
                    path.with_name('sessions.retained').rename(path)

    def test_external_new_selected_good_and_legacy_sweep_still_refused(self):
        with self.writer() as write:
            def good_change():
                with self.guard():write('good')
            self.refused(good_change,'HOME_NOOP_IDENTITY_DRIFT')
        (self.home/'backups/config/config.yaml.good.99999999-external').unlink()
        with self.writer() as write:
            def legacy_change():
                with self.guard():write('legacy')
            self.refused(legacy_change,'HOME_NOOP_REPAIR_REQUIRED')


if __name__=='__main__':unittest.main(verbosity=2)
