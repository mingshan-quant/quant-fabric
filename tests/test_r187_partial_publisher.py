"""Synthetic R418 preimages; external commands/source-entry execution are mocked.

No machine artifacts/keys, Docker, SSH or Host execution. The original full
Config/HostConfig comparator and four read-only repair functions run normally.
"""
import base64
import copy
import importlib.util
import json
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / 'deploy/owner_r187'


def load(name):
    spec = importlib.util.spec_from_file_location(name, SOURCE / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def need(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode() + b'\n'


def control(paused=False):
    return base64.b64encode(wire({'schema_version': 1, 'pause_new': paused,
                                  'pause_upload': False})).decode()


class PartialPublisher(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.m = load('R187_MINI_SOURCE_REPAIR')
        self.switch = load('R187_MINI_OWNER_SWITCH_DRAFT')
        m = self.m
        m.OUT = self.root
        self.old, self.new = (self.root / name for name in ('failed', 'cold'))
        host = b'def configuration_probe(c):\n return c["config_dependency"], "SYNTHETIC_PUBLIC_CONFIG_PROBE"\n'
        manifest = wire({'fixture': 'same frozen source, not actual loaded proof'})
        policy = wire({'producer_id': 'research-01', 'mode': 'TEST', 'live': False})
        model = wire({'qf_freqai': {'trade_horizon': 60}})
        m.MODEL_CONFIG = m.sha(model)
        mounts = {'/qf/runtime': ['synthetic-source', False],
                  '/qf/runtime/config': ['synthetic-config', False],
                  '/qf/deps': ['synthetic-deps', False],
                  '/qf/engineering': ['synthetic-engineering', False],
                  '/papers': ['synthetic-papers', False], '/opt/qf': ['synthetic-paper-code', False]}
        mounts.update(('/qf/runtime/' + name, ['synthetic-data', True]) for name in
                      ('state', 'records', 'items', 'strategies', 'freeze', 'outbox', 'handoff', 'inbox', 'packages'))
        subpaths = {target: ('runtime' if target == '/qf/runtime' else
                    'runtime/' + target.rsplit('/', 1)[1] if pair[1] else '')
                    for target, pair in mounts.items()}
        common = {'source_commit': 'd' * 40, 'source_manifest_sha256': m.sha(manifest),
                  'host_tool_sha256': m.sha(host), 'mount_contract': mounts, 'mount_subpaths': subpaths,
                  'guest_env': {'QF_NATIVE_ENGINE_IMAGE': 'synthetic-official@sha256:' + 'e' * 64},
                  'config_dependency': {'volume': 'synthetic-config'},
                  'forward_prepare': {'filename': 'forward.json'}}
        self.configs = []
        for release, name in ((self.old, 'synthetic-failed'), (self.new, 'synthetic-cold')):
            release.mkdir()
            commands = wire({'commands': [['docker', 'create', '--name', name]]})
            cfg = dict(copy.deepcopy(common), container_name=name, creation_commands_sha256=m.sha(commands))
            for filename, raw in (('RESIDENT_FIXED.json', wire(cfg)), ('resident_host.py', host),
                                  ('NODE_SOURCE_MANIFEST.json', manifest), ('PREPARE_COMMANDS.json', commands),
                                  ('NATIVE_TEST_ADOPTION.json', policy)):
                (release / filename).write_bytes(raw)
            self.configs.append(cfg)
        self.profile = {'old_release': str(self.old), 'new_release': str(self.new),
                        'old_container_id': 'a' * 64, 'new_container_id': 'b' * 64,
                        'old_config_sha256': m.sha((self.old / 'RESIDENT_FIXED.json').read_bytes()),
                        'new_config_sha256': m.sha((self.new / 'RESIDENT_FIXED.json').read_bytes()),
                        'old_policy_sha256': m.sha(policy)}
        m.PARTIAL_PROFILE = self.profile
        (self.new / 'ADOPTED_CONTAINER.json').write_bytes(wire({
            'container_id': self.profile['new_container_id'],
            'creation_commands_sha256': self.configs[1]['creation_commands_sha256']}))
        model_path = self.root / 'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json'
        model_path.parent.mkdir(); model_path.write_bytes(model)
        self.plist = self.root / 'resident.plist'
        self.plist.write_bytes(plistlib.dumps({'ProgramArguments': ['python', '-I', '-B',
            str(self.old / 'resident_host.py'), 'run', '--config-sha256', self.profile['old_config_sha256']]}))
        hold = wire({'state': 'HOLD_INSPECT_NO_RESTART', 'failures': 4,
                     'container_id': self.profile['old_container_id']})
        (self.old / 'runtime-state').mkdir()
        (self.old / 'runtime-state/HOST_STATE.json').write_bytes(hold)
        self.current = {'job_count': 5001, 'identity_sha256': 'f' * 64, 'input_version': '1' * 64,
                        'source_commit': common['source_commit'], 'control': control(), 'active': False,
                        'input_active': False, 'reservation_intent': None, 'research_children': [],
                        'locks': {'research': 'IDLE'}}
        self.switched = dict(copy.deepcopy(self.current), control=control(True))
        prior = {'new_release': str(self.old), 'new_container_id': self.profile['old_container_id'],
                 'new_config_sha256': self.profile['old_config_sha256'], 'old_container_id': 'c' * 64}
        intent = wire({'healthy_refresh': {'profile': prior}, 'mini': {'current': {'control': control()}}})
        rows = [{'phase': name} for name in ('OLD_HOST_DETACHED', 'OLD_CORE_STOPPED',
                                             'FREEZE_REPLACED', 'NEW_PLIST')]
        rows.append({'phase': 'MINI_SWITCHED', 'loaded': self.switched})
        self.phase_rows = rows
        phases = b''.join(wire(row) for row in rows)
        folder = self.root / 'R187_FAILED_SELECTED_SUCCESSOR'; folder.mkdir()
        self.intent_path = folder / 'OWNER_R187_RESUME_INTENT.json'; self.intent_path.write_bytes(intent)
        self.phase_path = folder / 'OWNER_R187_COORDINATED_PHASES.jsonl'; self.phase_path.write_bytes(phases)
        m.PARTIAL_BINDING = {'intent_sha256': m.sha(intent), 'phase_prefix_bytes': len(phases),
                             'phase_prefix_sha256': m.sha(phases), 'host_state_sha256': m.sha(hold),
                             'plist_sha256': m.sha(self.plist.read_bytes()), 'source_commit': common['source_commit']}
        self.failed, self.target = [self.container(cfg, cid) for cfg, cid in
                                   zip(self.configs, (self.profile['old_container_id'], self.profile['new_container_id']))]
        self.target['State'] = {'Status': 'created', 'ExitCode': 0, 'Running': False, 'Pid': 0}
        self.target['HostConfig']['ExtraHosts'] = ['qf-public-egress:127.0.0.1']
        self.prior = {'State': {'Status': 'exited', 'ExitCode': 0, 'Running': False, 'Pid': 0}}
        self.forward = {'rows': [{'status': 'VERIFIED', 'expired': True, 'digest': '2' * 64}]}
        self.scope = {'account_scope': ['LIVE', 'binance', 'synthetic-owner'], 'reader_source_commit': '3' * 40}
        self.b = {'need': need, 'wire': wire, 'PLIST': self.plist, 'DOCKER': ['docker'],
                  'PYTHON': 'python', 'IMAGE': 'synthetic-image', 'READ_CORE': 'SYNTHETIC_READ_CORE',
                  'PUBLIC_READ': 'SYNTHETIC_MANIFEST_SHA_OLD_POLICY_SHA',
                  'call': Mock(side_effect=self.external),
                  'mounted_probe': Mock(return_value=wire({'model_previous_sha256': m.MODEL_CONFIG})),
                  'inspect': Mock(side_effect=lambda cid: {self.profile['old_container_id']: self.failed,
                      self.profile['new_container_id']: self.target, 'c' * 64: self.prior}[cid]),
                  'compare_container_configs': self.switch.compare_container_configs,
                  'refresh_container_differences': self.switch.refresh_container_differences}
        for name in ('source_volume_precheck', 'resident_entry_precheck'):
            boundary = patch.object(m, name, return_value={'scope': 'MOCKED_EXECUTION_NOT_FIELD_EVIDENCE'})
            boundary.start(); self.addCleanup(boundary.stop)
        # Control-flow fixtures must never open this machine's actual T4 files.
        self.evidence_function = m.partial_evidence_precheck
        evidence = patch.object(m, 'partial_evidence_precheck', return_value={
            'scope': 'MOCKED_POSTKEY_EVIDENCE_NOT_FIELD_EVIDENCE'})
        evidence.start(); self.addCleanup(evidence.stop)

    def container(self, cfg, cid):
        return {'Id': cid, 'Name': '/' + cfg['container_name'], 'Image': 'synthetic-image-id',
                'State': {'Status': 'exited', 'ExitCode': 1, 'Running': False, 'Pid': 0},
                'Mounts': [{'Destination': k, 'Name': v[0], 'RW': v[1]} for k, v in cfg['mount_contract'].items()],
                'Config': {'Hostname': cid[:12], 'Image': 'synthetic-create-image', 'Cmd': ['original-entry'],
                           'User': '1000:1000', 'Env': [k + '=' + v for k, v in cfg['guest_env'].items()],
                           'WorkingDir': '/qf/runtime'},
                'HostConfig': {'ExtraHosts': None, 'OomKillDisable': None, 'Memory': 4 * 1024**3,
                    'ReadonlyRootfs': True, 'NetworkMode': 'bridge', 'Privileged': False,
                    'Mounts': [{'Target': k, 'Source': cfg['mount_contract'][k][0],
                                'VolumeOptions': {'Subpath': v}} for k, v in cfg['mount_subpaths'].items()]}}

    def external(self, argv, data=None, *args, **kwargs):
        # No real command execution: accept only the documented read-only shapes.
        if argv[:3] == ['docker', 'volume', 'inspect']:
            return wire([{'Name': name} for name in argv[3:]])
        if argv[:2] == ['docker', 'run']:
            if argv[-1] == self.b['READ_CORE']:
                return wire(self.current)
            if argv[-1] == 'SYNTHETIC_FORWARD_READ':
                return wire(self.forward)
            if 'fixed_Host_public_probe' in argv[-1]:
                return b'FIXED_PUBLIC_CONFIG_VERIFIED\n' + wire({'scope': self.scope, 'candidate_fee_stage': False,
                                                               'pairs': ['ETH/USDT:USDT', 'SOL/USDT:USDT']})
        if 'verify' in argv and str(self.new / 'resident_host.py') in argv:
            return b''  # Host verify boundary mocked, never executed.
        raise AssertionError('Unexpected external command shape: ' + repr(argv[:4]))

    def check(self):
        return self.m.partial_refresh_precheck(self.b, {'READ': 'SYNTHETIC_FORWARD_READ'}, ['4' * 64])

    def test_original_restored_control_is_not_paused_switched_readback(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = self.check()
        self.assertNotEqual(self.switched['control'], self.current['control'])
        self.assertEqual(result['preflight']['core']['control'], control())
        self.assertEqual(result['container_comparison']['scope'], 'FULL_CONFIG_AND_HOSTCONFIG')
        self.assertEqual(result['validation_proofs'], {'scope': 'MOCKED_POSTKEY_EVIDENCE_NOT_FIELD_EVIDENCE'})
        self.assertFalse(result['financial_write']); self.assertFalse(result['host_started'])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_completed_preimages_and_order_are_checked(self):
        intent, phases = self.intent_path.read_bytes(), self.phase_path.read_bytes()
        self.phase_path.write_bytes(phases + wire({'phase': 'LATER_AUDIT_ONLY'}))
        self.assertEqual(self.m.partial_originals()[1], self.switched)
        self.intent_path.write_bytes(intent + b' ')
        with self.assertRaisesRegex(RuntimeError, 'PARTIAL_ORIGINAL_CHANGED'):
            self.m.partial_originals()
        self.intent_path.write_bytes(intent); self.phase_path.write_bytes(b' ' + phases)
        with self.assertRaisesRegex(RuntimeError, 'PARTIAL_COMPLETED_PHASES_CHANGED'):
            self.m.partial_originals()
        for rows in (self.phase_rows[::-1], self.phase_rows + [self.phase_rows[-1]]):
            raw = b''.join(wire(row) for row in rows)
            self.phase_path.write_bytes(raw)
            self.m.PARTIAL_BINDING.update(phase_prefix_bytes=len(raw), phase_prefix_sha256=self.m.sha(raw))
            with self.assertRaisesRegex(RuntimeError, 'PARTIAL_COMPLETED_PHASES_AMBIGUOUS'):
                self.m.partial_originals()

    def test_nonquiet_failed_old_or_used_cold_target_is_rejected(self):
        cases = ((self.failed, {'Running': True}, 'PARTIAL_FAILED_CONTAINER_CHANGED'),
                 (self.failed, {'ExitCode': 0}, 'PARTIAL_FAILED_CONTAINER_CHANGED'),
                 (self.failed, {'Pid': 99}, 'PARTIAL_FAILED_CONTAINER_CHANGED'),
                 (self.prior, {'Running': True}, 'PARTIAL_OLD_PUBLISHER_NOT_QUIET'),
                 (self.prior, {'ExitCode': 1}, 'PARTIAL_OLD_PUBLISHER_NOT_QUIET'),
                 (self.target, {'Status': 'exited'}, 'PARTIAL_COLD_ALREADY_USED_INSPECT'),
                 (self.target, {'Running': True}, 'PARTIAL_COLD_ALREADY_USED_INSPECT'))
        for container, change, error in cases:
            with self.subTest(change=change, error=error):
                original = dict(container['State']); container['State'].update(change)
                try:
                    with self.assertRaisesRegex(RuntimeError, error): self.check()
                finally:
                    container['State'] = original

    def test_full_comparator_rejects_unlisted_existing_and_future_fields(self):
        for section, field, value in (('Config', 'WorkingDir', '/other'),
                                      ('HostConfig', 'Memory', 1024),
                                      ('HostConfig', 'FutureDockerField', {'surprise': True})):
            with self.subTest(section=section, field=field):
                original = copy.deepcopy(self.target[section]); self.target[section][field] = value
                try:
                    with self.assertRaisesRegex(RuntimeError, 'UNDECLARED_CONTAINER_DIFFERENCES'):
                        self.check()
                finally:
                    self.target[section] = original

    def test_active_work_locks_and_nonoriginal_control_are_rejected(self):
        for field, value, error in (('active', True, 'PARTIAL_INFLIGHT_OR_LOCK_BUSY'),
                ('input_active', True, 'PARTIAL_INFLIGHT_OR_LOCK_BUSY'),
                ('reservation_intent', {'pending': True}, 'PARTIAL_INFLIGHT_OR_LOCK_BUSY'),
                ('research_children', [99], 'PARTIAL_INFLIGHT_OR_LOCK_BUSY'),
                ('locks', {'research': 'BUSY'}, 'PARTIAL_INFLIGHT_OR_LOCK_BUSY'),
                ('control', control(True), 'PARTIAL_RESTORED_CONTROL_CHANGED')):
            with self.subTest(field=field):
                original = copy.deepcopy(self.current); self.current[field] = value
                try:
                    with self.assertRaisesRegex(RuntimeError, error): self.check()
                finally:
                    self.current = original

    def test_current_and_unknown_publication_are_inspect_only(self):
        for rows, error in ((None, 'PARTIAL_FORWARD_READ_UNKNOWN'),
                ([{'status': 'VERIFIED', 'expired': False}], 'PARTIAL_CURRENT_OR_UNKNOWN_PUBLICATION_INSPECT'),
                ([{'status': 'UNKNOWN', 'expired': True}], 'PARTIAL_CURRENT_OR_UNKNOWN_PUBLICATION_INSPECT'),
                ([{'status': 'VERIFIED'}], 'PARTIAL_CURRENT_OR_UNKNOWN_PUBLICATION_INSPECT')):
            with self.subTest(rows=rows):
                self.forward = {'rows': rows}
                with self.assertRaisesRegex(RuntimeError, error): self.check()

    def test_runtime_helper_inspects_existing_volumes_then_mounts_all_fifteen_readonly(self):
        self.m.runtime_readonly(self.b, self.configs[1], self.b['READ_CORE'], b'public-input', isolated=False)
        first, run = self.b['call'].call_args_list
        self.assertEqual(first.args[0], ['docker', 'volume', 'inspect',
                         *sorted({v[0] for v in self.configs[1]['mount_contract'].values()})])
        argv = run.args[0]
        mounts = [argv[i + 1] for i, value in enumerate(argv) if value == '--mount']
        self.assertEqual(len(mounts), 15)
        self.assertEqual({row.split('dst=')[1].split(',')[0] for row in mounts}, set(self.configs[1]['mount_contract']))
        self.assertTrue(all(',readonly' in row and ',volume-nocopy' in row for row in mounts))
        self.assertEqual(argv[argv.index('--network') + 1], 'none')
        self.assertIn('--read-only', argv); self.assertNotIn('-I', argv)
        self.assertEqual(run.args[1:], (b'public-input', 30))
        self.b['call'].reset_mock()
        self.b['call'].side_effect = lambda *a, **k: b'[]'
        with self.assertRaisesRegex(RuntimeError, 'ORIGINAL_VOLUMES_REQUIRED'):
            self.m.runtime_readonly(self.b, self.configs[1], self.b['READ_CORE'])
        self.assertEqual(self.b['call'].call_count, 1)

    def test_cold_public_scope_is_checked_instead_of_trusting_probe_marker(self):
        self.scope['account_scope'][0] = 'TEST'
        with self.assertRaisesRegex(RuntimeError, 'HEALTHY_REFRESH_CURRENT_FEE_SCOPE_REQUIRED'):
            self.check()

    def evidence_fixture(self):
        """Real JSON/hash reads, only temporary synthetic evidence and dynamic pins."""
        cfg = (self.new / 'RESIDENT_FIXED.json').read_bytes()
        commands = (self.new / 'PREPARE_COMMANDS.json').read_bytes()
        snapshot = json.dumps({k: self.target[k] for k in ('Id', 'Config', 'HostConfig')},
                              sort_keys=True, indent=2).encode()
        stage_names = ('cache_http_and_alias', 'dependencies_and_loop_preflight', 'key_identity_CA_returned',
                       'loaded_execution', 'research_body_blocked', 'sidework_entered', 'source_check',
                       'test_stdin_key_installed')
        docs = {'FULL_ACTUAL_COMPARISON_RESULT.json': {'pins': {'cold841': {
                    'inspect_sha256': self.m.sha(snapshot), 'config_sha256': self.m.sha(cfg),
                    'create_descriptor_sha256': self.m.sha(commands)}}},
                'POSTKEY_T4_PLAN.json': {'original_public_pins': {
                    'RESIDENT_FIXED.json': self.m.sha(cfg), 'PREPARE_COMMANDS.json': self.m.sha(commands)}},
                'POSTKEY_ACTUAL_COVERAGE.json': {'state': 'POSTKEY_FIRST_EXTERNAL_HTTP_BLOCKED',
                    'exit': 0, 'sent_http': False, 'stages': dict.fromkeys(stage_names, True)}}
        self.m.PARTIAL_EVIDENCE_DIR = self.root / 'synthetic-evidence'
        self.m.PARTIAL_EVIDENCE_DIR.mkdir()
        self.m.PARTIAL_EVIDENCE_PINS = {}
        for name, doc in docs.items():
            raw = wire(doc); (self.m.PARTIAL_EVIDENCE_DIR / name).write_bytes(raw)
            self.m.PARTIAL_EVIDENCE_PINS[name] = self.m.sha(raw)
        return cfg, commands, docs

    def test_real_evidence_reader_binds_full_inspect_config_and_commands(self):
        cfg, commands, _ = self.evidence_fixture()
        self.assertEqual(self.evidence_function(cfg, commands, self.target), self.m.PARTIAL_EVIDENCE_PINS)
        modified = copy.deepcopy(self.target); modified['HostConfig']['FutureDockerField'] = True
        for c, cmd, actual in ((cfg + b' ', commands, self.target),
                               (cfg, commands + b' ', self.target), (cfg, commands, modified)):
            with self.subTest(config_changed=c != cfg, commands_changed=cmd != commands):
                with self.assertRaisesRegex(RuntimeError, 'PARTIAL_ACTUAL_CREATION_CHANGED_AFTER_TEST'):
                    self.evidence_function(c, cmd, actual)

    def test_real_evidence_reader_rejects_byte_drift_and_unproved_scope(self):
        cfg, commands, docs = self.evidence_fixture()
        coverage = self.m.PARTIAL_EVIDENCE_DIR / 'POSTKEY_ACTUAL_COVERAGE.json'
        original = coverage.read_bytes(); coverage.write_bytes(original + b' ')
        with self.assertRaisesRegex(RuntimeError, 'PARTIAL_EVIDENCE_CHANGED'):
            self.evidence_function(cfg, commands, self.target)
        coverage.write_bytes(original)
        for filename, field, value, code in (
                ('POSTKEY_ACTUAL_COVERAGE.json', 'sent_http', True, 'PARTIAL_POSTKEY_REQUIRED_BOUNDARY_NOT_PROVED'),
                ('POSTKEY_ACTUAL_COVERAGE.json', 'stages', {}, 'PARTIAL_POSTKEY_REQUIRED_BOUNDARY_NOT_PROVED'),
                ('POSTKEY_T4_PLAN.json', 'original_public_pins', {}, 'PARTIAL_POSTKEY_CREATION_SCOPE_CHANGED')):
            with self.subTest(field=field):
                # Pin a DIFFERENT synthetic document to exercise semantic guards after SHA checks.
                doc = copy.deepcopy(docs[filename]); doc[field] = value; raw = wire(doc)
                path = self.m.PARTIAL_EVIDENCE_DIR / filename; path.write_bytes(raw)
                self.m.PARTIAL_EVIDENCE_PINS[filename] = self.m.sha(raw)
                with self.assertRaisesRegex(RuntimeError, code):
                    self.evidence_function(cfg, commands, self.target)
                raw = wire(docs[filename]); path.write_bytes(raw)
                self.m.PARTIAL_EVIDENCE_PINS[filename] = self.m.sha(raw)

    def root_frame(self):
        return wire({'state': 'HUB_HELD_READY_FOR_EXISTING_MINI', 'parent_stopped': True,
                     'child_quiet': True, 'entries_closed': True, 'start_fence_armed': True,
                     'intake_ready': True, 'child_managing': False})

    def switch_once(self, check, frame, pin=None):
        return self.m.partial_refresh_switch(check, b=self.b, pub={'READ': 'SYNTHETIC_FORWARD_READ'},
            consumed_digests=['4' * 64], hub_paused_original=frame,
            confirmed_hub_pause_sha256=pin if pin is not None else self.m.sha(frame), emit=self.emitted.append)

    def test_owner_switch_detaches_then_publishes_once_without_control_or_freeze(self):
        check = self.check(); before_hold = (self.old / 'runtime-state/HOST_STATE.json').read_bytes()
        before_plist = self.plist.read_bytes()
        self.b['call'].reset_mock(); self.b['mounted_probe'].reset_mock()
        self.emitted = []; sequence = []
        self.b['control'] = Mock(side_effect=AssertionError('control must not be called'))
        self.b['probe'] = Mock(return_value=copy.deepcopy(self.current))
        def call(argv, *args, **kwargs):
            if argv[:2] == ['/bin/launchctl', 'bootout']:
                self.assertEqual(self.plist.read_bytes(), before_plist)
                sequence.append('bootout'); return b''
            if argv[:2] == ['/bin/launchctl', 'bootstrap']:
                installed = plistlib.loads(self.plist.read_bytes())
                self.assertEqual(installed['ProgramArguments'][3], str(self.new / 'resident_host.py'))
                self.assertEqual(installed['ProgramArguments'][-1], self.profile['new_config_sha256'])
                sequence.append('bootstrap'); self.target['State'].update(Status='running', Running=True)
                return b''
            return self.external(argv, *args, **kwargs)
        self.b['call'].side_effect = call
        loaded = Mock(returncode=0, stdout=(str(self.old / 'resident_host.py') + ' '
                      + self.profile['old_config_sha256']).encode(), stderr=b'')
        missing = Mock(returncode=113, stdout=b'', stderr=b'Could not find service')
        prints = []
        def inspect_host(*args, **kwargs):
            prints.append(args)
            self.assertEqual(self.plist.read_bytes(), before_plist)
            if len(prints) == 2: self.assertEqual(sequence, ['bootout'])
            return loaded if len(prints) == 1 else missing
        with patch.object(self.m.subprocess, 'run', side_effect=inspect_host), \
                patch.object(self.m.time, 'sleep', side_effect=AssertionError('no blind retry')):
            result = self.switch_once(check, self.root_frame())
        self.assertEqual(sequence, ['bootout', 'bootstrap'])
        self.assertEqual(result['new_container_id'], self.profile['new_container_id'])
        self.assertEqual([json.loads(x)['phase'] for x in self.emitted], ['PARTIAL_OLD_FAILED_HOST_DETACHED',
            'PARTIAL_NEW_PLIST', 'PARTIAL_NEW_HOST_BOOTSTRAP_REQUESTED', 'PARTIAL_MINI_SWITCHED'])
        self.b['control'].assert_not_called()
        self.assertTrue(all(not call.kwargs.get('write') for call in self.b['mounted_probe'].call_args_list))
        self.assertEqual((self.old / 'runtime-state/HOST_STATE.json').read_bytes(), before_hold)
        self.assertFalse(self.prior['State']['Running']); self.assertFalse(self.failed['State']['Running'])

    def test_untrusted_root_or_changed_preimage_never_replaces_plist(self):
        check = self.check(); original = self.plist.read_bytes(); self.emitted = []
        bad_frame = json.loads(self.root_frame()); bad_frame['entries_closed'] = False
        changed = copy.deepcopy(check); changed['preflight']['core']['control'] = control(True)
        for given, frame, pin, error in ((check, self.root_frame(), '0' * 64, 'PARTIAL_ORIGINAL_COORDINATOR_HELD_FRAME_REQUIRED'),
                (check, wire(bad_frame), None, 'PARTIAL_ROOT_HOLD_NOT_CONFIRMED'),
                (changed, self.root_frame(), None, 'PARTIAL_CHANGED_AFTER_PREFLIGHT')):
            with self.subTest(error=error), patch.object(self.m.subprocess, 'run') as launchctl:
                with self.assertRaisesRegex(RuntimeError, error): self.switch_once(given, frame, pin)
                launchctl.assert_not_called(); self.assertEqual(self.plist.read_bytes(), original)
        missing = Mock(returncode=113, stdout=b'', stderr=b'Could not find service')
        changed_bytes = plistlib.dumps(dict(plistlib.loads(original), StandardOutPath='changed-by-other-writer'))
        inspections = []
        def detach_race(*args, **kwargs):
            inspections.append(args)
            if len(inspections) == 2: self.plist.write_bytes(changed_bytes)
            return missing
        self.b['call'].reset_mock()
        with patch.object(self.m.subprocess, 'run', side_effect=detach_race):
            with self.assertRaisesRegex(RuntimeError, 'PARTIAL_PLIST_CAS'):
                self.switch_once(check, self.root_frame())
        self.assertEqual(self.plist.read_bytes(), changed_bytes)
        self.assertFalse(any(c.args[0][:2] == ['/bin/launchctl', 'bootstrap'] for c in self.b['call'].call_args_list))


if __name__ == '__main__':
    unittest.main()
