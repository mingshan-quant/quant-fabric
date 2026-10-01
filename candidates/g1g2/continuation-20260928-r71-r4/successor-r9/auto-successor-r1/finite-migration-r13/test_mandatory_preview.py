import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

spec=importlib.util.spec_from_file_location('mandatory_switch_preview',Path(__file__).with_name('deploy_accepted.py'))
D=importlib.util.module_from_spec(spec);spec.loader.exec_module(D)


class MandatoryPreview(unittest.TestCase):
    def test_start_http_before_other_owners_and_wait_for_tls_listener(self):
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"status":"ok","service":"cloud-hub-api"}'
        with patch.object(D,'command',return_value='active') as cmd,patch.object(D.urllib.request,'urlopen',return_value=response),patch.object(D,'healthy',return_value={'status':'ok'}) as health,patch.object(D.socket,'create_connection',return_value=MagicMock()) as tcp:
            self.assertEqual(D.start_owners_serialized(90),{'status':'ok'})
        self.assertEqual(cmd.call_args_list[0].args,('systemctl','start',D.SERVICES[1]))
        self.assertEqual(cmd.call_args_list[2].args,('systemctl','start',D.SERVICES[2],D.SERVICES[0]))
        self.assertEqual(cmd.call_args_list[0].kwargs['timeout'],105)
        self.assertEqual(cmd.call_args_list[2].kwargs['timeout'],105)
        tcp.assert_called_once_with(('127.0.0.1',18443),timeout=2)
        health.assert_called_once()

    def test_slow_start_command_uses_policy_budget_not_default_thirty(self):
        def bounded(*args,timeout=30):
            if args[:2]==('systemctl','start'):
                if timeout<80:
                    raise subprocess.TimeoutExpired(args,timeout)
            return 'active'
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"status":"ok","service":"cloud-hub-api"}'
        with patch.object(D,'command',side_effect=bounded),patch.object(D.urllib.request,'urlopen',return_value=response),patch.object(D,'healthy',return_value={'status':'ok'}),patch.object(D.socket,'create_connection',return_value=MagicMock()):
            self.assertEqual(D.start_owners_serialized(90),{'status':'ok'})

    def test_health_poll_is_single_attempt_so_outer_budget_is_authoritative(self):
        with patch.object(D.urllib.request,'urlopen',side_effect=OSError('delayed')),patch.object(D.time,'monotonic',side_effect=[0,1]),patch.object(D.time,'sleep') as sleep:
            with self.assertRaisesRegex(OSError,'delayed'):
                D.healthy()
        sleep.assert_not_called()

    def test_http_failure_does_not_start_tls_or_scheduler(self):
        with patch.object(D,'command',return_value='active') as cmd,patch.object(D.urllib.request,'urlopen',side_effect=OSError('not_ready')),patch.object(D.time,'monotonic',side_effect=[0,91]):
            with self.assertRaisesRegex(OSError,'not_ready'):
                D.start_owners_serialized(90)
        self.assertEqual(len([x for x in cmd.call_args_list if x.args[:2]==('systemctl','start')]),1)

    def test_existing_start_budget_is_bounded_not_drain_change(self):
        with patch.object(D,'command',side_effect=['1min 30s','90s']):
            self.assertEqual(D.owner_readiness_budget(),90)
        for bad in ('infinity','2min','unknown'):
            with patch.object(D,'command',return_value=bad):
                with self.assertRaisesRegex(ValueError,'policy_drift'):
                    D.owner_readiness_budget()

    def preview(self, code, behavior):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();out=root/'review';out.mkdir()
            conn=MagicMock()
            value=json.dumps({'exit_code':code,'stdout':json.dumps(behavior)})
            completed=subprocess.CompletedProcess(['qualified-preview'],code,value,'raw-error' if code else '')
            with patch.object(D,'ROOT',root),patch.object(D,'OUT',out),patch.object(D.sqlite3,'connect',return_value=conn) as connect,patch.object(D.subprocess,'run',return_value=completed) as run:
                try:
                    return D.qualified_preview(root/'signed.json','a'*64)
                finally:
                    self.assertIn('?mode=ro',connect.call_args.args[0])
                    self.assertIn('PRAGMA query_only=ON',[x.args[0] for x in conn.execute.call_args_list])
                    conn.rollback.assert_called_once();conn.close.assert_called_once()
                    self.assertEqual(run.call_args.kwargs['timeout'],70)
                    records=list(out.glob('mandatory-preview-*.json'))
                    self.assertEqual(len(records),1)
                    self.assertFalse(json.loads(records[0].read_text())['active_writes_started'])

    def test_failed_preview_retained_and_blocks_switch(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.preview(1,{})

    def test_wrong_behavior_or_economic_side_effect_rejected(self):
        for behavior in ({'status':'fixture_pass'},
            {'status':'REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED','task_reserved':True,'model_called':False,'economic_execution':False}):
            with self.assertRaises((ValueError,KeyError)):
                self.preview(0,behavior)

    def test_actual_scoped_no_dispatch_preview_allows_next_phase(self):
        result=self.preview(0,{'status':'REAL_SIGNED_POLICY_SELECTED_CONSUMER_PREFLIGHT_PASSED',
            'task_reserved':False,'model_called':False,'economic_execution':False})
        self.assertEqual(len(result['sha256']),64)


if __name__=='__main__':unittest.main()
