"""R187 fixed policy binding must fail before any hold, publication or adoption."""
import contextlib
import copy
import io
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from executor.position_policy import dynamic_policy, policy_for, validate_policy
from executor.account_gate_v1 import digest
from real_stdin import real_stdin

ROOT = Path(__file__).resolve().parents[1] / 'deploy/owner_r187'


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TargetPolicyPrecheck(unittest.TestCase):
    def context(self, module, policy=None, *, ttl=60):
        fixed = module.FIXED
        profile = dict(source_commit=fixed['source_commit'], signal_ttl_seconds=ttl,
                       account_policy=copy.deepcopy(policy or fixed['policy']))
        p0 = dict(m=dict(copy.deepcopy(fixed), old_policy_hash=digest(dynamic_policy())),
                  profile=profile, public={}, manifest={'tag':fixed['tag']},
                  before_post_meta_sha256='a'*64,
                  oldscope={'account_policy':dynamic_policy(), 'signal_ttl_seconds':60},
                  D=dict(validate_policy=validate_policy, policy_for=policy_for, digest=digest))
        g = dict(prepare_before_post=Mock(return_value=p0),
                 verify_release=Mock(return_value=({'tag':fixed['tag']}, copy.deepcopy(profile))),
                 hold_before_post=Mock(side_effect=AssertionError('unexpected mutation')))
        return p0, g

    def test_real_target_and_readonly_precheck_report_the_forecast_policy(self):
        hub = load('R187_OWNER_HUB_COORDINATE')
        self.assertEqual(hub.FIXED['policy'], dynamic_policy(
            algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60))
        p0, g = self.context(hub)
        with patch.object(hub, 'helper_source') as helpers:
            result = hub.precheck(g)
        self.assertEqual(helpers.call_count, len(hub.HELPER_PINS))
        self.assertEqual(result['target_policy'], hub.FIXED['policy'])
        self.assertEqual(result['meta_sha256'], p0['before_post_meta_sha256'])
        self.assertFalse(result['financial_write'])
        self.assertFalse(result['parent_stopped'])
        g['hold_before_post'].assert_not_called()

    def test_wrong_candidate_or_effective_ttl_fails_both_paths_before_hold(self):
        hub = load('R187_OWNER_HUB_COORDINATE')
        for policy, ttl in ((dynamic_policy(), 60), (hub.FIXED['policy'], 30)):
            for entry in (hub.precheck, hub.adopt):
                with self.subTest(policy=policy['algorithm'], ttl=ttl, entry=entry.__name__):
                    _, g = self.context(hub, policy, ttl=ttl)
                    with patch.object(hub, 'helper_source'), self.assertRaisesRegex(
                            RuntimeError, 'FIXED_FINANCIAL_POLICY_OR_SOURCE_CHANGED'):
                        entry(g)
                    g['hold_before_post'].assert_not_called()

    def test_standby_and_helper_mismatch_are_pre_mutation(self):
        hub = load('R187_OWNER_HUB_COORDINATE')
        p0, g = self.context(hub)
        standby = copy.deepcopy(p0['profile'])
        standby['account_policy'] = dynamic_policy()
        g['verify_release'].return_value = ({}, standby)
        with patch.object(hub, 'helper_source'), self.assertRaisesRegex(
                RuntimeError, 'PARKED_FINANCIAL_POLICY_CHANGED'):
            hub.adopt(g)
        g['hold_before_post'].assert_not_called()
        with patch.object(hub, 'helper_source', side_effect=RuntimeError('FIXED_HELPER_CHANGED')):
            with self.assertRaisesRegex(RuntimeError, 'FIXED_HELPER_CHANGED'):
                hub.precheck(g)

    def test_mini_horizon_mismatch_stops_before_publication(self):
        mini = load('OWNER_R187_COORDINATED_ADOPT')
        with tempfile.TemporaryDirectory() as tmp:
            mini.OUT = Path(tmp)
            folder = mini.OUT / 'R187_MINI_FIXED_CANDIDATE'
            folder.mkdir()
            raw = json.dumps({'qf_freqai': {'trade_horizon': 15}}).encode()
            (folder / 'forward-model-public-config.json').write_bytes(raw)
            mini.MODEL_CONFIG_SHA256 = mini.sha(raw)
            local = {'mini_preflight': lambda: dict(
                state='READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED', old_container_id='old')}
            publication = {'read_original_forward_rows': Mock()}
            reply = dict(state='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION',
                         target_policy=dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60))
            with patch.object(mini, 'original', side_effect=[local, publication]), \
                 patch.object(mini.subprocess, 'run', return_value=SimpleNamespace(
                     returncode=0, stdout=json.dumps(reply).encode())):
                with self.assertRaisesRegex(RuntimeError, 'MODEL_AND_TARGET_POLICY_MISMATCH'):
                    mini.precheck()
            publication['read_original_forward_rows'].assert_not_called()

    def test_existing_standby_and_migration_checks_fail_before_hold(self):
        hub = load('R187_OWNER_HUB_COORDINATE')
        for defect, code in (('tag','STAGED_TAG_CHANGED'),
                             ('profile','STANDBY_COMPATIBILITY_CHANGED'),
                             ('drawdown','POLICY_MIGRATION_BINDING'),
                             ('old_hash','POLICY_MIGRATION_BINDING')):
            p0, g = self.context(hub)
            manifest, standby = g['verify_release'].return_value
            if defect == 'tag': manifest['tag'] = 'different'
            elif defect == 'profile': standby['credentials_identity'] = 'different'
            elif defect == 'drawdown': p0['oldscope']['account_policy']['drawdown_fraction'] = '0.10'
            else: p0['m']['old_policy_hash'] = '0'*64
            with self.subTest(defect=defect), patch.object(hub, 'helper_source'):
                with self.assertRaisesRegex(RuntimeError, code): hub.adopt(g)
            g['hold_before_post'].assert_not_called()

    def test_mini_candidate_policy_pin_is_checked_without_side_effect(self):
        mini = load('R187_MINI_OWNER_SWITCH_DRAFT')
        with tempfile.TemporaryDirectory() as tmp:
            mini.OUT = Path(tmp)
            (mini.OUT/'R187_MINI_FIXED_CANDIDATE').mkdir()
            (mini.OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').write_bytes(b'model')
            (mini.OUT/'R187_NEXT_NATIVE_TEST_ADOPTION.json').write_bytes(b'policy')
            cfg={'guest_env':{'QF_NATIVE_TEST_POLICY_SHA256':mini.sha(b'policy')}}
            real_sha=mini.sha
            with patch.object(mini,'sha',side_effect=lambda raw:
                    '0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71'
                    if raw==b'model' else real_sha(raw)):
                self.assertEqual(mini.target_freeze(cfg),(b'model',b'policy'))
                cfg['guest_env']['QF_NATIVE_TEST_POLICY_SHA256']='0'*64
                with self.assertRaisesRegex(RuntimeError,'next_policy_pin'): mini.target_freeze(cfg)

    @real_stdin
    def test_resume_reuses_hold_and_api_only_finishes_pending_stages(self):
        hub=load('R187_OWNER_HUB_COORDINATE');calls=[];p0={'public':{},'api':{}}
        @contextlib.contextmanager
        def lock(path):
            calls.append('lock');yield 17;calls.append('unlock')
        g={'CFGDIR':Path('/inert'),'before_post_meta':lambda:({},'legacy-pin'),'existing_lock':lock,'window':lambda:calls.append('window'),
           'event':lambda *args:calls.append(args[1]),
           'prepare':lambda **kw:calls.append('prepare')or{'held':kw['held']},
           'finish_after_post':lambda p,fd:calls.append(('finish',fd,p['held']['transition_fd']))or{'loaded':True},
           'hold_before_post':Mock(side_effect=AssertionError('hold repeated'))}
        with patch.object(hub,'recover_held',return_value=p0),patch.object(hub,'ready_frame',return_value={}),\
             patch.object(hub,'read_publication',return_value={'receipt':'exact'}),\
             patch.object(hub,'exact_receipt',side_effect=lambda *a:calls.append('receipt')),\
             patch.object(hub,'prepare_exact',side_effect=lambda *a,**kw:calls.append('prepare_exact')or{})as prepare,\
             patch.object(hub,'bind_dynamic_meta',side_effect=lambda *a:calls.append('bind')),\
             patch.object(hub,'api_adopt')as api,contextlib.redirect_stdout(io.StringIO()):
            result=hub.resume(g)
        api.assert_not_called();g['hold_before_post'].assert_not_called()
        prepare.assert_called_once_with(g,{'receipt':'exact'},p0=p0)
        self.assertIs(prepare.call_args.kwargs['p0'],p0)
        self.assertEqual(calls,['lock','window','R187_RESUME_INTENT','receipt','prepare_exact','bind','prepare',('finish',17,17),'unlock'])
        self.assertTrue(result['loaded']['loaded'])

    def test_resume_precheck_cannot_mutate_and_refuses_changed_hold(self):
        hub=load('R187_OWNER_HUB_COORDINATE');p0={'public':{'state':'held'},'target_policy':{},'api':{}}
        g={'before_post_meta':lambda:({},'legacy-pin'),'event':Mock(),'finish_after_post':Mock(),'hold_before_post':Mock()}
        with patch.object(hub,'recover_held',return_value=p0),patch.object(hub,'ready_frame',return_value={}):
            self.assertFalse(hub.resume_precheck(g)['financial_write'])
        for key in ('event','finish_after_post','hold_before_post'):g[key].assert_not_called()
        with patch.object(hub,'recover_held',side_effect=RuntimeError('ORIGINAL_START_FENCE_CHANGED')):
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL_START_FENCE_CHANGED'):hub.resume_precheck(g)

    def test_original_owner_intent_is_never_cleared_or_replayed(self):
        mini=load('OWNER_R187_COORDINATED_ADOPT')
        with tempfile.TemporaryDirectory()as tmp:
            mini.OUT=Path(tmp);p=mini.OUT/'OWNER_R187_COORDINATED_INTENT.json';p.write_bytes(b'original-owner-intent')
            with patch.object(mini,'precheck')as pre,patch.object(mini,'record')as record:
                with self.assertRaisesRegex(RuntimeError,'PRIOR_OWNER_INTENT_INSPECT_NO_REPLAY'):mini.adopt()
                pre.assert_not_called();record.assert_not_called()
            self.assertEqual(p.read_bytes(),b'original-owner-intent')
            with patch.object(mini,'resume_precheck',side_effect=RuntimeError('FRESH_UNSIGNED_PREPARE_NOT_READY')),\
                 patch.object(mini,'record')as record,patch.object(mini.subprocess,'Popen')as child:
                with self.assertRaisesRegex(RuntimeError,'FRESH_UNSIGNED_PREPARE_NOT_READY'):mini.adopt(continuation=True)
                record.assert_not_called();child.assert_not_called()
            self.assertEqual(p.read_bytes(),b'original-owner-intent')


if __name__ == '__main__':
    unittest.main()
