"""Temporary Hermes-only systemd start condition and existing watchdog skip contract."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import sys
import time

UNIT = 'hermes-gateway-cloud-hub.service'
DROPIN = Path('/run/systemd/system')/(UNIT+'.d')/'99-codex-upgrade-interlock.conf'
WATCHDOG_LOCK = Path('/tmp/quant_fabric_qq_soul_healthcheck.lock')
WATCHDOG_SOURCE = Path('/opt/quant-fabric/10_scripts/qq_soul_healthcheck.py')
WATCHDOG_SHA = '0c7d9e8e0e06f111e5e976f69b75db9f7b4235d151d4b22ec504a1dca8879c7a'


class Interlock:
    def __init__(self, run, command):
        self.run = run
        self.command = command
        self.marker = run/'start.blocked'
        self.owned = {}
        self.parent_existed = DROPIN.parent.exists()
        self.reloaded = False
        self.armed = False
        self.last_refresh = 0
        self.before = None

    def conditions(self):
        obj = shlex.split(self.command('busctl','call','org.freedesktop.systemd1',
                          '/org/freedesktop/systemd1','org.freedesktop.systemd1.Manager',
                          'GetUnit','s',UNIT))[1]
        return self.command('busctl','get-property','org.freedesktop.systemd1',obj,
                            'org.freedesktop.systemd1.Unit','Conditions')

    def metadata(self):
        return dict(conditions=self.conditions(),
                    dropins=self.command('systemctl','show',UNIT,'-p','DropInPaths','--value'),
                    fragment=self.command('systemctl','show',UNIT,'-p','FragmentPath','--value'),
                    unit_file_state=self.command('systemctl','show',UNIT,'-p','UnitFileState','--value'),
                    load_state=self.command('systemctl','show',UNIT,'-p','LoadState','--value'))

    def create(self, path, data):
        fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        self.owned[path] = hashlib.sha256(data).hexdigest()

    def remove(self, path):
        if path not in self.owned:
            return
        assert not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest()==self.owned[path], 'INTERLOCK_OWNERSHIP_CHANGED'
        path.unlink()
        del self.owned[path]

    def prove_watchdog_contract(self):
        assert hashlib.sha256(WATCHDOG_SOURCE.read_bytes()).hexdigest()==WATCHDOG_SHA
        spec=importlib.util.spec_from_file_location('owned_watchdog_contract',WATCHDOG_SOURCE)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        fixture=self.run/'watchdog-skip.fixture'
        fixture.write_bytes(b'owned-fixture')
        module.LOCK_PATH=fixture
        def forbidden(*args,**kwargs):
            raise AssertionError('WATCHDOG_SKIP_DID_NOT_PREVENT_ACTIONS')
        module.run=forbidden;module.read_state=forbidden
        saved=sys.argv
        try:
            sys.argv=['watchdog'];out=io.StringIO()
            with contextlib.redirect_stdout(out):
                assert module.main()==0
            assert out.getvalue().strip()=='skip: lock active'
        finally:
            sys.argv=saved

    def install(self):
        assert not DROPIN.exists() and not DROPIN.is_symlink()
        assert not DROPIN.parent.is_symlink()
        assert not WATCHDOG_LOCK.exists() and not WATCHDOG_LOCK.is_symlink(), 'WATCHDOG_LOCK_BUSY'
        self.before=self.metadata()
        assert self.before['load_state']=='loaded'
        assert self.before['fragment']=='/etc/systemd/system/'+UNIT
        (self.run/'interlock-preimage.json').write_text(json.dumps(dict(
            metadata=self.before,runtime_dropin_preexisted=False,
            runtime_directory_preexisted=self.parent_existed,watchdog_lock_preexisted=False),indent=2)+'\n')
        self.prove_watchdog_contract()
        self.create(WATCHDOG_LOCK,str(os.getpid()).encode())
        self.create(self.marker,b'CODEX-QUANT-ROOT-ASCENT-20260909\n')
        DROPIN.parent.mkdir(parents=True,exist_ok=True)
        self.create(DROPIN,('[Unit]\nConditionPathExists=!'+str(self.marker)+'\n').encode())
        self.reloaded=True
        self.command('systemctl','daemon-reload')
        self.armed=True
        after=self.metadata()
        assert str(DROPIN) in after['dropins'].split()
        fields=shlex.split(after['conditions'])
        assert fields[0]=='a(sbbsi)'
        rows=[fields[i:i+5] for i in range(2,len(fields),5)]
        assert any(r[:4]==['ConditionPathExists','false','true',str(self.marker)] for r in rows), 'RUNTIME_CONDITION_NOT_LOADED'
        return dict(before=self.before,installed=after,native_watchdog_skip_contract_pass=True,
                    watchdog_source_sha256=WATCHDOG_SHA)

    def refresh(self):
        if WATCHDOG_LOCK not in self.owned or time.monotonic()-self.last_refresh<5:
            return
        assert not WATCHDOG_LOCK.is_symlink()
        assert hashlib.sha256(WATCHDOG_LOCK.read_bytes()).hexdigest()==self.owned[WATCHDOG_LOCK], 'WATCHDOG_MAINTENANCE_LOCK_CHANGED'
        os.utime(WATCHDOG_LOCK,None)
        if self.armed:
            assert self.marker.exists() and DROPIN.exists(), 'START_INTERLOCK_LOST'
        self.last_refresh=time.monotonic()

    def prove_blocked_start(self):
        assert self.armed
        self.command('systemctl','start',UNIT,timeout=20)
        assert self.command('systemctl','show',UNIT,'-p','MainPID','--value')=='0', 'BLOCKED_UNIT_STARTED'
        assert self.command('systemctl','show',UNIT,'-p','ConditionResult','--value')=='no', 'CONDITION_NOT_ENFORCED'
        return dict(main_pid=0,condition_result=False,actual_production_unit_start_skipped=True)

    def allow_start(self):
        self.remove(self.marker)
        self.armed=False

    def block_start(self):
        assert DROPIN in self.owned
        if self.marker not in self.owned:
            self.create(self.marker,b'CODEX-QUANT-ROOT-ASCENT-20260909\n')
        self.armed=True

    def restore_runtime_gate(self):
        self.remove(DROPIN)
        self.remove(self.marker)
        self.armed=False
        if self.reloaded:
            self.command('systemctl','daemon-reload')
            after=self.metadata()
            assert after==self.before, 'RUNTIME_UNIT_PREIMAGE_NOT_RESTORED'
            self.reloaded=False
        if not self.parent_existed and DROPIN.parent.exists():
            DROPIN.parent.rmdir()

    def release_watchdog(self):
        self.remove(WATCHDOG_LOCK)
