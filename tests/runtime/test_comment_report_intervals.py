"""Publication times are censored observations, not offline durations."""
import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest


class CommentReportIntervals(unittest.TestCase):
    def setUp(self):
        raw=(Path(__file__).resolve().parents[1]/'tools/report_sources/r55_current_snapshot.Source.py').read_text()
        node=next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)and n.name=='_comment_report_intervals')
        self.packet={'schema':'qf.comment-report-times.v1','captured_at':'2026-11-09T12:00:00Z',
                     'complete_listing':True,'comments':[]}
        self.ns={'_ri_time':lambda s:datetime.fromisoformat(s.replace('Z','+00:00')),
                 '_current_document':lambda *a:(self.packet,{'path':'fixture'})}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<comment-times>','exec'),self.ns)

    def row(self,ident,time,role='Main'):
        return {'id':ident,'created_at':'2026-11-09T'+time+'Z','role':role}

    def view(self,now='2026-11-09T13:00:00Z'):
        return self.ns['_comment_report_intervals']('fixture','2026-11-09T01:00:00Z','2026-11-09T13:00:00Z',now)

    def test_predecessor_is_retained_and_duplicate_ids_do_not_inflate_denominator(self):
        rows=[self.row(1,'00:00:00'),self.row(2,'02:00:00'),self.row(3,'03:00:00')]
        self.packet['comments']=rows+[rows[1]]
        v=self.view();m=v['roles']['Main']
        self.assertEqual((m['reports_in_window'],m['completed_intervals'],m['max_completed_gap_seconds']),(2,2,7200))
        self.assertEqual(m['max_gap_comment_ids'],[1,2])
        self.assertEqual(v['offline_duration'],'UNKNOWN')
        self.assertIsNone(v['roles']['dot']['max_completed_gap_seconds'])

    def test_future_rows_and_unfinished_tail_are_not_completed_intervals(self):
        self.packet['captured_at']='2026-11-09T04:00:00Z'
        self.packet['comments']=[self.row(1,'01:00:00'),self.row(2,'02:00:00'),self.row(3,'05:00:00')]
        v=self.view();self.assertFalse(v['window_complete'])
        self.assertEqual(v['roles']['Main']['max_completed_gap_seconds'],3600)
        self.assertEqual(v['roles']['Main']['since_last_report_seconds'],7200)

    def test_bad_row_does_not_hide_good_reports(self):
        self.packet['comments']=[self.row(1,'01:00:00'),{},self.row(2,'03:00:00')]
        v=self.view();self.assertEqual(v['invalid_rows'],1)
        self.assertEqual(v['roles']['Main']['max_completed_gap_seconds'],7200)

    def test_window_end_is_exclusive(self):
        self.packet['captured_at']='2026-11-09T14:00:00Z'
        self.packet['comments']=[self.row(1,'11:00:00'),self.row(2,'13:00:00')]
        v=self.view('2026-11-09T14:00:00Z')
        self.assertEqual(v['roles']['Main']['reports_in_window'],1)
        self.assertIsNone(v['roles']['Main']['max_completed_gap_seconds'])

    def test_future_source_or_missing_file_is_unknown(self):
        self.assertEqual(self.view('2026-11-09T11:00:00Z')['status'],'UNKNOWN')
        self.packet=[]
        self.assertEqual(self.view()['status'],'UNKNOWN')
        self.ns['_current_document']=lambda *a:(_ for _ in ()).throw(FileNotFoundError())
        self.assertEqual(self.view()['status'],'UNKNOWN')
