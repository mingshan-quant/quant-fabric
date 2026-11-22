"""Synthetic TEST protocol: actual frozen model and SDK prediction IO, no venue or whole-year PnL."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_nr_joint_feedback_acceptance as joint
from tests import test_native_history_host_contract as historical
from producer import freqai_research as research, freqai_historical_run as history


def sdk_counts(directory, threshold):
    """Evaluate the original threshold callback on a small synthetic market panel."""
    import pandas as pd
    from freqtrade.freqai.data_kitchen import FreqaiDataKitchen
    from producer.freqai_historical_strategy import QFMinuteHistorical
    dk=FreqaiDataKitchen.__new__(FreqaiDataKitchen)
    dk.full_path=Path(directory).parent
    dk.backtest_predictions_folder='backtesting_predictions'
    pair='ETH/USDT:USDT'
    strategy=QFMinuteHistorical.__new__(QFMinuteHistorical)
    from freqtrade.enums import RunMode
    strategy.config=dict(dry_run=True,runmode=RunMode.BACKTEST,qf_freqai_historical=dict(horizon=60,cost_floor_rate='0.0014',
        threshold_multiple=threshold,holding_mode='fixed'))
    rows=[]
    for n in range(365):
        dk.set_new_model_names(pair,1735689600+n*86400)
        if not dk.check_if_backtest_prediction_is_valid(1):raise ValueError('engineering_cache_missing')
        rows.append(dk.get_backtesting_prediction())
    result=strategy.populate_entry_trend(pd.concat(rows,ignore_index=True),{'pair':pair})
    return dict(scope='SYNTHETIC_365_SPARSE_CALLBACKS_ONLY',funded_market_backtest=False,
                threshold=threshold,observed_rows=len(result),signals=int((result['enter_long']+result['enter_short']).sum()))


class MatchRegistration(unittest.TestCase):
    def setUp(self):
        self.host=historical.FreshFreqAIHost('test_eth_uses_eth_frozen_cache_and_parent_result')
        self.host.setUp();self.addCleanup(self.host.doCleanups)
        c=self.c=self.host.case
        c.spec.update(as_of='2026-11-01T00:00:00Z',ready_at='2026-11-01T00:00:00Z')
        # Replace the old fixture's ASCII sentinels with actual SDK-written
        # Feather inputs, before the synthetic parent RESULT or child spec exists.
        import pandas as pd
        from freqtrade.freqai.data_kitchen import FreqaiDataKitchen
        raw_write=Path.write_bytes
        def original(path,body):
            if type(body) is bytes and body.startswith(b'TEST PIN ONLY '):
                ts=int(body.split()[-1]);pair='ETH/USDT:USDT'
                dk=FreqaiDataKitchen.__new__(FreqaiDataKitchen)
                dk.full_path=path.parent.parent;dk.backtest_predictions_folder='backtesting_predictions'
                dk.set_new_model_names(pair,ts)
                self.assertFalse(dk.check_if_backtest_prediction_is_valid(1))
                frame=pd.DataFrame(dict(date=[pd.Timestamp(ts,unit='s',tz='UTC')],do_predict=[1],
                    qf_model_version=[dk.model_filename],qf_trained_timestamp=[ts],
                    **{'&-return_60m':[.0021]}))
                dk.save_backtesting_prediction(frame)
                return path.stat().st_size
            return raw_write(path,body)
        # Both scope and outputs disclose that the TEST parent measures cached
        # signals; the Host fixture's empty data do not establish an economic backtest.
        def measurements(artifacts,invocation):
            if not artifacts:
                source=c.root/'records/TEST_CACHE_PARENT/native_history/user_data/models/qf_1m_0123456789abcdef/backtesting_predictions'
                return sdk_counts(source,1),dict(synthetic=True,backtest_zip=False)
            return json.loads((self.result_file).read_bytes()),dict(synthetic=True,backtest_zip=False)
        c.metrics.side_effect=measurements
        with patch.object(Path,'write_bytes',original):
            self.directory=self.host.cached_case('ETH')
        self.parent='TEST_CACHE_PARENT'
        self.template=c.root/'records/input/nr-child-spec.json'
        c.write(self.template,c.spec)
        pin=dict(c.pin(self.template),path='records/input/nr-child-spec.json')
        self.j=joint.JointRound('test_complete_refusal_and_independent_shadow_fills')
        register=joint.F.freeze_forward_package_replay
        def predeclare(*args,shadow_arm=None):
            return register(*args,shadow_arm=dict(shadow_arm,research_neighbors={'ETH/USDT:USDT':pin}))
        with patch.object(joint.F,'freeze_forward_package_replay',predeclare):self.j.setUp()
        self.addCleanup(self.j.doCleanups)
        # Preserve all bytes and registered identities; parent paths stay at the
        # original root and all ledger entries share the same root for this TEST.
        for name in ('config','freeze','outbox','packages','handoff','artifacts'):
            path=self.j.root/name
            if path.is_dir():shutil.copytree(path,c.root/name,dirs_exist_ok=True)
        for key in ('package_directory','prepared_ref'):
            element=self.j.rule[key]; rel=element['path'] if isinstance(element,dict) else element
            original_path=self.j.root/rel; target=c.root/rel
            target.parent.mkdir(parents=True,exist_ok=True)
            if original_path.is_dir():shutil.copytree(original_path,target,dirs_exist_ok=True)
            else:shutil.copy2(original_path,target)
        self.j.root=self.j.f.root=c.root
        self.j.close_and_receive()
        inp=self.j.shadow_originals()
        self.assertEqual(joint.F.advance_bar_replay(c.root,python='unused',clock=self.j.after,
                                    nr_joint_reader=lambda *_:inp),'PROGRESS')
        decision=joint.S.load(self.j.work/'decision.json')
        self.assertEqual(decision['status'],'MATCH',decision)
        self.assertEqual(self.j.rule['shadow_arm']['research_neighbors'][self.j.pair],pin)
        self.bef=self.original_ack()
        self.bodies=self.j.rule_path.read_bytes()
        self.calls=[]

    def original_ack(self):
        intent=joint.S.load(self.j.work/'intent.json')
        return (joint.F.FeedbackStore(self.j.root).record(intent['feedback_key']),
            {k:joint.F._transport_read(self.j.root,ref) for k,ref in intent['nr_diagnostic_ack'].items()})

    def test_missing_parent_cache_registers_nothing(self):
        path=next(self.directory.glob('*.feather'))
        path.unlink()
        evidence=[]
        self.assertIsNone(research.register_nr_feedback_diagnostic(self.c.root,observations=evidence))
        self.assertEqual(evidence[0]['state'],'INSPECT_NR_PARENT',evidence)
        self.assertEqual(self.initial_names(),{self.parent})
        self.assertEqual(self.original_ack(),self.bef)
        self.assertEqual(self.j.rule_path.read_bytes(),self.bodies)

    def test_previously_tried_recipe_or_changed_template_cannot_register(self):
        c=self.c
        research.append_trial(c.root,'other_name',dict(kind=research.OFFLINE_BATCH_KIND,state='READY',spec=c.spec))
        self.assertIsNone(research.register_nr_feedback_diagnostic(c.root))
        self.template.write_bytes(self.template.read_bytes()+b' ')
        seen=[]
        self.assertIsNone(research.register_nr_feedback_diagnostic(c.root,observations=seen))
        self.assertEqual(seen[0]['state'],'INSPECT_NR_PARENT')
        self.assertEqual(self.initial_names(),{self.parent,'other_name'})

    def test_changed_template_after_registration_leaves_child_ready_unclaimed(self):
        rec=research.register_nr_feedback_diagnostic(self.c.root)
        self.assertIsNotNone(rec)
        name=rec['experiment_id']
        self.template.write_bytes(self.template.read_bytes()+b' ')
        notes=[]
        self.assertIsNone(research.next_registered_evaluation(self.c.root,observations=notes))
        self.assertTrue(any(r['state']=='INSPECT_NR_PARENT' for r in notes))
        self.assertEqual(research.run_registered_batch(self.c.root,[name])['experiments'][0]['state'],'INSPECT_NR_PARENT')
        self.assertEqual(research._offline_records(self.c.root,[name])[0][name]['latest']['result']['state'],'READY')

    def initial_names(self):
        return {r['experiment_id'] for r in joint.S.journal_rows(self.c.root/'records/qfthin_research.jsonl')}

    def test_one_real_match_registers_reserved_child_reads_sdk_cache_and_persists_once(self):
        c=self.c;parent=research._offline_records(c.root,[self.parent])[0][self.parent]
        self.assertEqual(parent['result']['result']['output']['metrics']['signals'],365)
        observations=[]
        rec=research.register_nr_feedback_diagnostic(c.root,observations=observations)
        self.assertIsNotNone(rec,observations)
        spec=rec['result']['spec'];name=rec['experiment_id']
        self.assertEqual(spec['parent_feedback']['event_id'],self.j.event['event_id'])
        self.assertEqual(spec['parent_feedback']['decision_sha256'],joint.S.file_hash(self.j.work/'decision.json'))
        notes=[]
        selected=research.next_registered_evaluation(c.root,observations=notes)
        self.assertIsNotNone(selected,notes)
        self.assertEqual(selected['experiment_id'],name)
        # Only the child command and its metric adapter are a test double for
        # economic backtesting. Real process executes official SDK IO + original
        # threshold strategy on the 365 prior immutable files. No PnL is created.
        def tick(_):
            ptr=history.read_host_request(c.root);self.calls.append(ptr['running_record_id'])
            stage=Path(ptr['request']['path']).parent
            self.result_file=stage/'user_data/backtest_results/TEST_CALLBACKS.json'
            code=('import sys,json;sys.path.insert(0,'+repr(str(historical.REPO))+');'
                  'sys.path.extend(["/freqtrade","/home/ftuser/.local/lib/python3.14/site-packages","/deps"]);'
                  'from tests.test_nr_joint_research_neighbor import sdk_counts;from pathlib import Path;'
                  'Path('+repr(str(self.result_file))+').write_text(json.dumps(sdk_counts('+
                  repr(str(self.directory))+',2)))')
            with patch.dict(os.environ,{'QF_NATIVE_TEST_OFFLINE_ONCE':'1'}),patch.object(
                    historical.Core,'observation_command',return_value=['-B','-c',code]):
                rc=history.run_request(c.root,ptr['request']['path'],ptr['request']['sha256'])
            self.assertEqual(rc,0)
            history.host_complete(c.root,ptr['request']['sha256'],c.host_exit(ptr))
        with patch.object(history,'time',SimpleNamespace(monotonic=time.monotonic,sleep=tick)):
            outcome=research.run_registered_batch(c.root,[name])
        self.assertEqual(outcome['experiments'][0]['state'],'DECIDED',outcome)
        actual=research._offline_records(c.root,[name])[0][name]
        m=actual['result']['result']['output']['metrics']
        self.assertEqual((m['observed_rows'],m['signals'],m['threshold']),(365,0,2))
        self.assertEqual(actual['result']['result']['output']['reused_prediction_files'],365)
        journal=c.root/'records/qfthin_research.jsonl'
        before=journal.read_bytes()
        self.j.hub.ack=0;self.j.hub.cache.clear()
        joint.nr.cycle(c.root,self.j.f.key,self.j.hub)
        self.assertIsNone(research.register_nr_feedback_diagnostic(c.root))
        self.assertEqual(research.run_registered_batch(c.root,[name])['experiments'][0]['state'],'DECIDED')
        self.assertEqual(self.initial_names(),{name,self.parent})
        self.assertEqual(journal.read_bytes(),before)
        self.assertEqual(self.original_ack(),self.bef)
        self.assertEqual(self.j.rule_path.read_bytes(),self.bodies)
        self.assertEqual(len(self.calls),1)
