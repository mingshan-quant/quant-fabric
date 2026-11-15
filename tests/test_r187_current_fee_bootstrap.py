"""Original Owner precheck/cache boundary; no Host, key, venue or LIVE action."""
import ast
from contextlib import nullcontext
from datetime import datetime, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import test_current_commission_provider as fee_fixture
from executor.live_venue_v1 import ReadError

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'deploy/owner_r187'


def load(name):
    spec=importlib.util.spec_from_file_location('fee_'+name,SOURCE/(name+'.py'))
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


class OriginalFeeBootstrap(unittest.TestCase):
    def setUp(self):
        # Reuse the existing real BinanceReads/fake HTTPS fixture, not its tests.
        self.f=fee_fixture.CurrentCommission('test_invalid_scope_or_missing_explicit_age_never_loads_credentials')
        self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.o=load('OWNER_R187_R166_SPLIT_DRAFT')
        self.o.datetime=NS(now=lambda tz:self.f.now,fromisoformat=datetime.fromisoformat)
        self.p={'m':{'source_commit':'a'*40,'commission_source':self.f.policy},
            'D':{'commission_source':self.f.policy,'CommissionProvider':lambda directory,policy:self.f.provider},
            'consumer':NS(directory=self.f.root),'oldrec':self.f.record,'public':{}}

    def test_unconfigured_historical_metadata_does_not_import_or_read_provider(self):
        p={'m':{},'D':{},'public':{}}
        self.assertIsNone(self.o.current_execution_commission(p))
        self.assertEqual(p['public'],{});self.assertEqual(self.f.calls,[])

    def test_original_readonly_precheck_captures_without_child_or_any_cache_write(self):
        observed=self.o.current_execution_commission(self.p)
        self.assertEqual(observed['state'],'READONLY_CURRENT_EXECUTION_FEE_CAPTURED')
        self.assertFalse(observed['cache_published']);self.assertFalse(observed['financial_write'])
        self.assertEqual(self.f.calls,['ETHUSDT','SOLUSDT'])
        self.assertFalse((self.f.root/'live_sources').exists())
        self.assertFalse(list(self.f.root.rglob('*.sqlite*')))

    def test_existing_owner_publish_reuses_same_raw_time_without_requery(self):
        before=self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=30)
        after=self.o.current_execution_commission(self.p,publish=True)
        self.assertEqual((after['sha256'],after['observed_at'],after['valid_until']),
                         (before['sha256'],before['observed_at'],before['valid_until']))
        self.assertEqual(self.f.calls,['ETHUSDT','SOLUSDT'])
        raw=(self.f.root/'live_sources/COMMISSION_CURRENT.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),after['sha256'])
        self.assertEqual(after['state'],'CURRENT_EXECUTION_FEE_PUBLISHED')
        self.assertFalse(list(self.f.root.rglob('*.sqlite*')))

    def test_expired_preview_requires_new_get_instead_of_extending_old_original(self):
        before=self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=self.f.policy['max_age_seconds']+1)
        after=self.o.current_execution_commission(self.p,publish=True)
        self.assertEqual(len(self.f.calls),4);self.assertNotEqual(after['sha256'],before['sha256'])
        self.assertNotEqual(after['observed_at'],before['observed_at'])

    def test_read_failure_does_not_become_published_readiness(self):
        self.f.fail={'ETHUSDT','SOLUSDT'}
        with self.assertRaisesRegex(ReadError,'no_current_rates'):
            self.o.current_execution_commission(self.p)
        self.assertEqual(self.p['public'],{});self.assertFalse((self.f.root/'live_sources').exists())

    def test_changed_cache_after_preview_is_inspect_only_not_second_publication(self):
        self.o.current_execution_commission(self.p)
        self.f.now+=timedelta(seconds=30)
        peer=self.f.provider.capture(self.f.record);self.f.provider.publish(peer)
        with self.assertRaisesRegex(RuntimeError,'CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT'):
            self.o.current_execution_commission(self.p,publish=True)
        self.assertEqual((self.f.root/'live_sources/COMMISSION_CURRENT.json').read_bytes(),peer['raw'])

    def test_source_validation_remains_before_quote_import_and_read(self):
        tree=ast.parse((SOURCE/'OWNER_R187_R166_SPLIT_DRAFT.py').read_bytes())
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='prepare_before_post')
        calls={name:[]for name in ('verify_release','modules','current_execution_commission')}
        for node in ast.walk(function):
            if isinstance(node,ast.Call)and isinstance(node.func,ast.Name)and node.func.id in calls:
                calls[node.func.id].append(node.lineno)
        self.assertLess(max(calls['verify_release']),min(calls['modules']))
        self.assertLess(max(calls['modules']),min(calls['current_execution_commission']))

    def test_same_optional_observation_config_reaches_original_parent_reader(self):
        from executor import freqtrade_native_supervisor as N
        path=self.f.root/'runtime.json'
        value={'selected_package_sha256':'d'*64,'limits':{},'preflight':{},
               'commission_source':self.f.policy}
        path.write_text(json.dumps(value));path.chmod(0o600)
        with patch.object(N,'CONFIG',path),patch.object(N,'_read',side_effect=lambda p:p.read_bytes()),\
             patch.object(N.os,'geteuid',return_value=0),patch.object(N,'EXECUTION_ENVIRONMENT','LIVE'):
            self.assertEqual(N._configuration()['commission_source'],self.f.policy)

    def coordinator_path(self, resume):
        # Only orchestration is mocked: never enter hold, prepare or LIVE hooks.
        c=load('R187_OWNER_HUB_COORDINATE')
        p0=dict(self.p,transition_fd=17,api={'state':'API_RECEIVER_ADOPTED'})
        packet={'digest':'d'*64};result={'record':{}}
        order=[]
        def publish(p, *, publish):
            self.assertIs(p,p0);self.assertTrue(publish);order.append('fee')
        def exact(g, received, *, p0):
            self.assertIs(p0,self.p0);self.assertIs(received,packet)
            order.append('prepare');return result
        self.p0=p0
        g={'before_post_meta':lambda:(p0['m'],b''),
           'existing_lock':lambda _:nullcontext(17),'CFGDIR':self.f.root,
           'hold_before_post':lambda _:nullcontext(p0),'window':lambda:None,
           'event':Mock(),'current_execution_commission':publish,
           'prepare':lambda **_:p0,'finish_after_post':lambda *_:{'loaded':False}}
        with patch.object(c,'prepare_checked',return_value=p0),\
             patch.object(c,'recover_held',return_value=p0),\
             patch.object(c,'api_adopt',return_value=p0['api']),\
             patch.object(c,'ready_frame',return_value={}),\
             patch.object(c,'read_publication',return_value=packet),\
             patch.object(c,'exact_receipt'),patch.object(c,'bind_dynamic_meta'),\
             patch.object(c,'prepare_exact',side_effect=exact),\
             patch.object(c.os.path,'lexists',side_effect=lambda p:Path(p).name!='APPLIED.json'):
            (c.resume if resume else c.adopt)(g)
        self.assertEqual(order,['fee','prepare'])

    def test_original_owner_adopt_carries_the_published_reader_to_exact_prepare(self):
        self.coordinator_path(False)

    def test_held_owner_resume_carries_the_published_reader_to_exact_prepare(self):
        self.coordinator_path(True)


if __name__=='__main__':unittest.main()
