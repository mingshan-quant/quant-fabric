"""Real r40-97 mapping regression; host ownership is separately retained."""
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from executor import freqtrade_bootstrap as boot
from executor import account_native_ordinary as ordinary
from executor import daily_native_bridge as daily

MAP = b'     65532          0          1\n'
MOUNT = b'1 0 0:1 / /input ro,nosuid - tmpfs tmpfs ro\n2 0 0:1 / /control ro - tmpfs tmpfs ro\n'
FILES = {'/proc/self/uid_map':MAP, '/proc/self/gid_map':MAP,
         '/proc/sys/kernel/overflowuid':b'65534\n', '/proc/sys/kernel/overflowgid':b'65534\n',
         '/proc/self/mountinfo':MOUNT}


class Mapping(unittest.TestCase):
    def call(self, changes=None, uid=65532, gid=65532):
        values = dict(FILES, **(changes or {}))
        with patch.object(boot.os,'getuid',return_value=uid), patch.object(boot.os,'getgid',return_value=gid), \
             patch.object(Path,'read_bytes',lambda p:values[str(p)]):
            return boot.native_control_owner()

    def test_actual_namespace_returns_overflow_not_host_root(self):
        self.assertEqual(self.call(),65534)
    def test_host_without_mapping_refused(self):
        with self.assertRaisesRegex(RuntimeError,'mapping_unexpected'):
            self.call({'/proc/self/uid_map':b'0 0 4294967295\n'})
    def test_extra_mapping_refused(self):
        with self.assertRaisesRegex(RuntimeError,'mapping_unexpected'):
            self.call({'/proc/self/gid_map':MAP+b'0 65534 1\n'})
    def test_worker_uid_refused(self):
        with self.assertRaisesRegex(RuntimeError,'worker_uid'):self.call(uid=0)
    def test_readwrite_control_refused(self):
        with self.assertRaisesRegex(RuntimeError,'readonly_mounts'):
            self.call({'/proc/self/mountinfo':MOUNT.replace(b'/control ro',b'/control rw')})
    def test_missing_input_refused(self):
        with self.assertRaisesRegex(RuntimeError,'readonly_mounts'):
            self.call({'/proc/self/mountinfo':MOUNT.splitlines(True)[1]})
    def test_overflow_not_arbitrary_owner(self):
        with self.assertRaisesRegex(RuntimeError,'overflow_changed'):
            self.call({'/proc/sys/kernel/overflowuid':b'65532'})
    def test_mapping_bound(self):
        with self.assertRaisesRegex(RuntimeError,'mapping_bound'):
            self.call({'/proc/self/uid_map':b' '*4097})


class Support(unittest.TestCase):
    def support(self, *, with_policy=False, **change):
        names = {'executor/__init__.py','executor/daily_probe_ctl.py','executor/daily_native_intents.py',
            'executor/daily_native_bridge.py','qf_daily_readonly_support.py',
            'executor/account_native_client.py','executor/account_native_ordinary.py'}
        if with_policy:
            names.add('executor/position_policy.py')
        binding = {'mode':'DRYRUN','daily_support_sha256':{n:hashlib.sha256(b'fixed').hexdigest() for n in names},
                   'account_gate_scope':{'adapter_status':'TEST_NATIVE_SHARED_BRIDGE_V2'}}
        attrs = dict(st_uid=65534,st_mode=stat.S_IFREG|0o444,st_nlink=1,st_size=5)
        attrs.update(change)
        with patch.object(boot,'native_control_owner',return_value=65534), \
             patch.object(Path,'lstat',return_value=SimpleNamespace(**attrs)), \
             patch.object(Path,'resolve',lambda p:p), patch.object(Path,'read_bytes',return_value=b'fixed'):
            return boot.native_support(binding)
    def test_actual_mapped_owner(self):self.assertEqual(self.support()[1],65534)
    def test_current_policy_support_keeps_original_source_checks(self):
        self.assertEqual(self.support(with_policy=True)[1], 65534)
        with self.assertRaisesRegex(RuntimeError, 'support_source'):
            self.support(with_policy=True, st_mode=stat.S_IFREG|0o666)
    def test_direct_script_import_needs_no_repository_on_pythonpath(self):
        result = subprocess.run([sys.executable, '-IB', '-c',
            'import runpy,sys;runpy.run_path(sys.argv[1],run_name="isolated_bootstrap_import")',
            str(Path(boot.__file__).resolve())], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
    def test_old_root_assertion_would_reject_real_sample(self):
        self.assertNotEqual(65534,0)
        with self.assertRaisesRegex(RuntimeError,'support_source'):self.support(st_uid=0)
    def test_mutable_support_refused(self):
        with self.assertRaisesRegex(RuntimeError,'support_source'):self.support(st_mode=stat.S_IFREG|0o666)
    def test_hardlink_refused(self):
        with self.assertRaisesRegex(RuntimeError,'support_source'):self.support(st_nlink=2)


class OwnerForwarding(unittest.TestCase):
    def test_ordinary_read_and_permit_owner_forwarded(self):
        cfg={'test':'original'};binding={'account_gate_config_sha256':ordinary.h(cfg),'account_gate_scope':cfg}
        with patch.object(ordinary,'read_protected',return_value=cfg) as reader, \
             patch.object(ordinary,'OrdinaryAccount',return_value='bridge') as maker:
            self.assertEqual(ordinary.prepare_ordinary_bridge(binding,'guard','lock',control_owner=65534),'bridge')
            reader.assert_called_once_with(Path('/input/account_gate_config.json'),owner=65534)
            maker.assert_called_once_with(binding,'guard','lock',control_owner=65534)
    def test_daily_both_inputs_and_runtime_owner_forwarded(self):
        cfg={'test':'daily'};scope={'scope':'test'}
        binding={'daily_config_sha256':hashlib.sha256(daily.encoded(cfg).encode()).hexdigest(),
                 'account_gate_scope':scope,'account_gate_config_sha256':hashlib.sha256(daily.encoded(scope).encode()).hexdigest()}
        with patch.object(daily,'read_protected',side_effect=[cfg,scope]) as reader, \
             patch.object(daily,'DailyNativeRuntime',return_value='daily') as maker:
            self.assertEqual(daily.prepare_test_bridge(binding,'guard','lock',control_owner=65534),'daily')
            self.assertEqual([x.kwargs for x in reader.call_args_list],[{'owner':65534},{'owner':65534}])
            self.assertEqual(maker.call_args.kwargs['control_owner'],65534)
    def test_missing_daily_opt_in_unchanged(self):
        with patch.object(daily,'read_protected') as reader:
            self.assertIsNone(daily.prepare_test_bridge({},None,None));reader.assert_not_called()


if __name__=='__main__':unittest.main()
