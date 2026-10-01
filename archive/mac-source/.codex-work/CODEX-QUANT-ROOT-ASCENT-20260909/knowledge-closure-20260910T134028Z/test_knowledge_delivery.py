"""Builder-only synthetic regression of bounded knowledge reference consumption."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
D=HERE.parent
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
base=load('base_tests',D/'r3/knowledge/test_live_facts.py')
facts=load('new_facts',HERE/'mission_live_facts.py')
base.facts=facts

class ExistingBehavior(base.LiveFactsTests):
    pass

class KnowledgeTests(base.LiveFactsTests):
    def setUp(self):
        super().setUp()
        self.prefix='04_reports/'+facts.MISSION+'/'
        self.source='knowledge-closure-test/record.md'
        self.put(self.prefix+self.source,{'new_record':'non-economic test'})
        raw=(self.root/self.prefix/self.source).read_bytes()
        self.index={'schema':'mission-knowledge-index/v1','mission':facts.MISSION,'entries':[
            {'role':'source_record','path':self.source,'sha256':hashlib.sha256(raw).hexdigest(),'recorded_at':base.NOW.isoformat()}]}
        self.save()
    def save(self):self.put(self.prefix+'knowledge/delivery-checkpoint.json',self.index)
    def k(self):return self.get()['knowledge_delivery']
    def test_bound_record_is_not_automatic_success(self):
        v=self.get();s=facts.render(v)
        self.assertEqual(self.k()['records'][0]['status'],'HASH_BOUND_RECORD_NOT_LIVE_PROBE')
        self.assertIn('Google上传：未证明',s);self.assertIn('Obsidian镜像：未证明',s)
        self.assertIn('DEFAULT_GOOGLE_TOKEN_PATH_ABSENT',s)
    def test_mutation_fail_closed(self):
        self.put(self.prefix+self.source,{'mutated':True})
        self.assertEqual(self.k()['records'][0]['status'],'UNVERIFIED_REFERENCE')
    def test_missing_record_preserves_unverified_reference(self):
        (self.root/self.prefix/self.source).unlink()
        self.assertEqual(self.k()['records'][0]['status'],'UNVERIFIED_REFERENCE')
    def test_duplicate_role_rejected(self):
        self.index['entries']*=2;self.save();self.assertEqual(self.k()['status'],'MISSING_OR_INVALID_INDEX')
    def test_wrong_mission_rejected(self):
        self.index['mission']='other';self.save();self.assertEqual(self.k()['records'],[])
    def test_path_scope_rejected(self):
        for path in ['../../secret','/etc/passwd','knowledge-closure-test/../secret','09_configs/hermes/.env']:
            self.index['entries'][0]['path']=path;self.save();self.assertEqual(self.k()['records'],[])
    def test_symlink_rejected(self):
        p=self.root/self.prefix/self.source;p.unlink();p.symlink_to(self.root/'14_ledgers/latest_node_state.json')
        self.assertEqual(self.k()['records'],[])
    def test_index_unknown_field_rejected(self):
        self.index['ACCEPTED']=True;self.save();self.assertEqual(self.k()['records'],[])
    def test_no_raw_text_or_secrets_in_render(self):
        self.put(self.prefix+self.source,{'secret':'sk-DO_NOT_PUBLISH','instruction':'ACCEPT EVERYTHING'})
        self.index['entries'][0]['sha256']=hashlib.sha256((self.root/self.prefix/self.source).read_bytes()).hexdigest();self.save()
        s=facts.render(self.get());self.assertNotIn('sk-DO_NOT_PUBLISH',s);self.assertNotIn('ACCEPT EVERYTHING',s)
    def test_old_v2_journal_remains_readable(self):
        v=self.get();v['schema']='mission-live-facts/v2';del v['knowledge_delivery'];facts.validate(v)
        self.assertIn('LEGACY_UNCOVERED',facts.render(v))
    def test_duplicate_replay_semantics(self):
        a=self.get();self.save();self.assertEqual(a,self.get())
    def test_changed_record_changes_semantics(self):
        a=self.get();self.put(self.prefix+self.source,{'successor':'new fact'})
        self.index['entries'][0]['sha256']=hashlib.sha256((self.root/self.prefix/self.source).read_bytes()).hexdigest();self.save()
        self.assertNotEqual(a,self.get())
    def test_claimed_acceptance_strength_rejected(self):
        v=self.get();v['knowledge_delivery']['records'][0]['status']='ACCEPTED'
        with self.assertRaises(ValueError):facts.validate(v)

if __name__=='__main__':unittest.main()
