"""Original data branch priority and continuing fallback; synthetic only."""
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str((Path(__file__).resolve().parents[1] / ("core" if (Path(__file__).resolve().parents[1] / "core").is_dir() else "producer/windows_runtime")) / 'producer'))
import loop as L
import supply_core as S
import input_versions as I
class Priority(unittest.TestCase):
 def exercise(self,incoming,answers):
  with tempfile.TemporaryDirectory()as directory:
   root=Path(directory);calls=[];runs=[]
   job={"candidate_hash":"a"*64,"param_id":"SYNTHETIC","stage":"IS","timerange":"20250601-20260228","item":"1"}
   def replenish(*a,**kw):
    calls.append(kw["include_continuing"])
    return [job]if answers[len(calls)-1]else[]
   with patch.object(S,"jobs",return_value=[]),patch.object(S,"control",return_value={"pause_new":False}),patch.object(S,"observe"),patch.object(S,"load",return_value={"action":"IDLE_FROZEN_RANGE_EXHAUSTED"}),patch.object(S,"replenish",side_effect=replenish),patch.object(I,"advance",return_value=incoming)as advance:
    out=L.iteration(root,run=lambda r,j:runs.append(j)or 0,guard=lambda _:{"ok":True,"batch_size":2})
   return out,calls,runs,advance.call_count
 def test_new_closed_input_is_checked_before_historical_fallback(self):
  out,calls,runs,count=self.exercise({"state":"PUBLISHED"},[False,True])
  self.assertEqual((out,calls,count),("PROGRESS",[False,False],1));self.assertEqual(len(runs),1)
 def test_two_day_wait_does_not_stop_qualified_history(self):
  out,calls,runs,count=self.exercise({"ready":False,"reason":"WAIT_TWO_UNUSED_CLOSED_UTC_DAYS"},[False,True])
  self.assertEqual((out,calls,count),("PROGRESS",[False,True],1));self.assertEqual(len(runs),1)
 def test_unknown_active_download_never_starts_other_compute(self):
  for state in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
   with self.subTest(state=state):
    out,calls,runs,count=self.exercise({"state":state},[False])
    self.assertEqual((out,calls,runs,count),("WAIT_FROZEN_RANGE",[False],[],1))

 def test_already_reserved_does_not_bypass_pending_input(self):
  job={"candidate_hash":"b"*64,"param_id":"SYNTHETIC","stage":"IS","timerange":"20250601-20260228","item":"1","status":"RESERVED"}
  for state in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
   with self.subTest(state=state),tempfile.TemporaryDirectory()as directory:
    with patch.object(S,"jobs",return_value=[job]),patch.object(S,"control",return_value={"pause_new":False}),patch.object(S,"observe"),patch.object(S,"load",return_value={"input_update":{"state":state}}),patch.object(S,"replenish")as replenish,patch.object(I,"advance",return_value={"state":state}):
     out=L.iteration(Path(directory),run=lambda *a:self.fail("must not start ready work"),guard=lambda _: {"ok":True})
    self.assertEqual(out,"WAIT_INPUT_RECOVERY");replenish.assert_not_called()

 def test_fresh_ready_admission_rechecks_pending_input(self):
  job={"candidate_hash":"c"*64,"param_id":"SYNTHETIC","stage":"IS","timerange":"20250601-20260228","item":"1","status":"RESERVED"}
  for pending in ("DOWNLOAD_STARTING","DOWNLOAD_RUNNING","DOWNLOAD_RECONCILE_REQUIRED"):
   state={}
   def replenish(*a,**kw):state["input_update"]={"state":pending};return[job]
   with self.subTest(state=pending),tempfile.TemporaryDirectory()as directory:
    with patch.object(S,"jobs",return_value=[]),patch.object(S,"control",return_value={"pause_new":False}),patch.object(S,"observe"),patch.object(S,"load",side_effect=lambda *a,**k:state),patch.object(S,"replenish",side_effect=replenish):
     out=L.iteration(Path(directory),run=lambda *a:self.fail("must recheck ready admission"),guard=lambda _: {"ok":True})
    self.assertEqual(out,"WAIT_INPUT_RECOVERY")
if __name__=="__main__":unittest.main()

