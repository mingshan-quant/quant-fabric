"""Bounded retained-input capacity and recovery; inert original transport only."""
import copy,json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT/'core/producer'),str(ROOT/'producer'),str(ROOT)]
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import consume_feedback as F
import feedback_state as FS
import supply_core as S
from test_r55_frozen_feedback_decision import events,cycle
from test_r55_feedback_native_mini import Hub
from test_feedback_entry_input_mixed_version import original,attach
import refresh_hub_status as IO


class Capacity(unittest.TestCase):
    def test_cross_original_four_MiB_bound_resume_same_prefix_and_restore(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)/'source';root.mkdir();key=Ed25519PrivateKey.generate();rows=events(168)
            for row in rows:
                request=original(row['payload'],signal_at='2026-10-31T00:00:00Z',
                    position_plan={'signal_context_json':json.dumps({'synthetic_padding':'x'*9500})})
                attach(row['payload'],[request])
                size=len(S.canonical(row['payload']['round_execution']))
                self.assertLessEqual(size,12000);self.assertGreater(size,11000)
            hub=Hub(key,[]);failed=False;failed_at=None
            with patch.object(FS,'MAX_TOTAL',4*1024*1024):
                for end in range(3,len(rows)+1,3):
                    hub.events=rows[:end]
                    try:cycle(root,key,hub)
                    except ValueError as error:
                        self.assertIn('feedback_record_total',str(error));failed=True;failed_at=end;break
            self.assertTrue(failed,'original four MiB policy must really reject this accepted history')
            ack_before=hub.ack;prior=copy.deepcopy(S.load(root/'state/feedback_consumed.json')['successor_followups'])
            failure=S.load(root/'state/native_transport_io.json')
            self.assertEqual(cycle(root,key,hub)['state'],'NATIVE_TRANSPORT_BACKOFF')
            # Let the existing retry deadline elapse; do not erase its failure/backoff.
            with patch.object(IO.time,'time',return_value=failure['next_attempt_epoch']+1):
                self.assertEqual(cycle(root,key,hub)['state'],'SIGNED_CURSOR_SYNCHRONIZED')
            self.assertGreater(hub.ack,ack_before)
            for end in range(failed_at+3,len(rows)+1,3):
                hub.events=rows[:end];self.assertEqual(cycle(root,key,hub)['state'],'SIGNED_CURSOR_SYNCHRONIZED')
            usage=FS.Store(root).usage();state=S.load(root/'state/feedback_consumed.json')
            self.assertGreater(usage['reserved_bytes'],4*1024*1024)
            self.assertLessEqual(usage['reserved_bytes'],usage['total_limit'])
            self.assertEqual(len(state['receptions']),len(rows));self.assertEqual(hub.ack,rows[-1]['sequence'])
            for k,v in prior.items():self.assertEqual(state['successor_followups'][k],v)
            restored=Path(folder)/'restored';shutil.copytree(root,restored)
            self.assertEqual(FS.Store(restored).usage(),usage)
            self.assertEqual(S.load(restored/'state/feedback_consumed.json'),state)
            self.assertEqual(F.transport_cursor(restored)['remote_ack_cursor'],hub.ack)
            print(json.dumps({'old_policy_rejected_at_visible':failed_at,'resumed_original_prefix':True,
                'accepted_rounds':len(rows),'usage':usage,'restore_equal':True}),flush=True)

    def test_transport_cross_old_total_retry_same_reference_restore_and_new_bound(self):
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder)/'source';root.mkdir();refs=[]
            for i in range(116):
                raw=S.canonical({'synthetic_journal_budget':i,'padding':'x'*37900})
                self.assertLess(len(raw),40000)
                refs.append(F._transport_file(root,'page',raw))
            total=sum(r['bytes']for r in refs);self.assertGreater(total,4*1024*1024)
            self.assertLess(total,F.MAX_SOURCE_BYTES)
            last=refs[-1];raw=F._transport_read(root,last)
            self.assertEqual(F._transport_file(root,'page',raw),last)
            self.assertEqual(len(list((root/'state/feedback_transport_v1').iterdir())),len(refs))
            with patch.object(F,'MAX_SOURCE_BYTES',total):
                with self.assertRaisesRegex(ValueError,'feedback_transport_storage_bound'):
                    F._transport_file(root,'page',raw+b' ')
            restored=Path(folder)/'restored';shutil.copytree(root,restored)
            self.assertEqual([F._transport_read(restored,r)for r in refs],[F._transport_read(root,r)for r in refs])
            print(json.dumps({'wire_files':len(refs),'wire_bytes':total,'same_retry_no_growth':True,
                'new_bound_still_refuses':True,'restore_equal':True}),flush=True)

if __name__=='__main__':unittest.main()
