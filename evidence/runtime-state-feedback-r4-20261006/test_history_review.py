"""Only new review cases. Local Git + synthetic state; no live/network access."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE=Path('/workspace/runtime-state-consumer-r3-20261006')
spec=importlib.util.spec_from_file_location('fixed_r3_fixtures',BASE/'test_state_pipeline.py')
fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)
spec=importlib.util.spec_from_file_location('reviewed_r4_feedback',Path(__file__).parent/'candidate/state_feedback.py')
fixed=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixed)
spec=importlib.util.spec_from_file_location('reviewed_r4_readers',Path(__file__).parent/'candidate/readonly_sources.py')
fixed_readers=importlib.util.module_from_spec(spec);sys.modules[spec.name]=fixed_readers;spec.loader.exec_module(fixed_readers)
M=fixtures.M
ENV={'GIT_AUTHOR_NAME':'synthetic','GIT_AUTHOR_EMAIL':'synthetic@invalid',
     'GIT_COMMITTER_NAME':'synthetic','GIT_COMMITTER_EMAIL':'synthetic@invalid'}

class ReviewCases(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.Fixture();self.addCleanup(self.f.close)
        self.git=fixtures.LocalGit(self.f.root,{'schema':'quant-fabric/github-delivery-queue/1','requests':[]})
        self.identity='b'*64;self.name=fixed.name_for(self.identity)
        self.raw=b'{"synthetic_original_state":true}\n'
        self.seed=M.feedback_tip(self.git)
        self.creation=self.commit(self.seed,{self.name:self.raw})
    def commit(self,parent,changes,other_parent=None):
        self.git.run('read-tree',parent)
        for name,raw in changes.items():
            blob=self.git.run('hash-object','-w','--stdin',data=raw,limit=100)[1].decode().strip()
            self.git.run('update-index','--add','--cacheinfo','100644,'+blob+','+name)
        tree=self.git.run('write-tree',limit=100)[1].decode().strip()
        args=['commit-tree',tree,'-p',parent]+(['-p',other_parent] if other_parent else [])
        return self.git.run(*args,data=b'SYNTHETIC_REVIEW\n',extra_env=ENV,limit=100)[1].decode().strip()
    def test_sidebranch_changes_then_restores_bytes_merge_must_reject(self):
        changed=self.commit(self.creation,{self.name:b'{"synthetic_modified":true}\n'})
        restored=self.commit(changed,{self.name:self.raw})
        main=self.commit(self.creation,{'unrelated-main.txt':b'SYNTHETIC\n'})
        merged=self.commit(main,{},other_parent=restored)
        default=self.git.run('log','--format=%H',merged,'--',self.name,limit=512)[1].decode().split()
        full=self.git.run('log','--full-history','--format=%H',merged,'--',self.name,limit=512)[1].decode().split()
        self.assertEqual(default,[self.creation]);self.assertEqual(len(full),3)
        self.assertEqual(fixtures.state_feedback.immutable_witness(M,self.git,merged,self.identity),(self.creation,self.raw))
        with self.assertRaisesRegex(ValueError,'STATE_FEEDBACK_NOT_IMMUTABLE'):
            fixed.immutable_witness(M,self.git,merged,self.identity)
    def test_sidebranch_without_state_path_preserves_unique_creation(self):
        side=self.commit(self.creation,{'unrelated-side.txt':b'SYNTHETIC\n'})
        main=self.commit(self.creation,{'unrelated-main.txt':b'SYNTHETIC\n'})
        merged=self.commit(main,{'unrelated-side.txt':b'SYNTHETIC\n'},other_parent=side)
        self.assertEqual(fixed.immutable_witness(M,self.git,merged,self.identity),(self.creation,self.raw))
        self.assertIsNone(fixed.feedback_blob(M,self.git,self.seed,self.name))
    def test_no_sidecars_returns_real_partial_not_whole_observation_frozen(self):
        # Synthetic missing SHM; the trusted fixed JSON and four services remain.
        self.f.ledgers.chmod(0o755);Path(str(self.f.db)+'-shm').unlink();self.f.ledgers.chmod(0o555)
        with patch.object(fixtures.consumer,'readers',fixed_readers), patch.object(fixed_readers.sqlite3,'connect',side_effect=AssertionError('NO_SQL')):
            result=fixtures.consumer.consume(fixtures.query(),root=self.f.root,service_probe=lambda unit:'active')
        self.assertEqual(result['status'],'OBSERVED_WITH_GAPS')
        self.assertIsNone(result['snapshot']['canonical']['active_header_count'])
        self.assertEqual(result['snapshot']['worker']['node_id'],'local-01')
        self.assertEqual(result['snapshot']['worker']['status'],'READ')
        self.assertEqual(result['snapshot']['research']['programs']['declared_status'],'WAITING')
        self.assertEqual(result['snapshot']['research']['supply']['declared_status'],'HELD')
        self.assertEqual([s['health'] for s in result['snapshot']['services']],['active']*4)
        self.assertFalse(Path(str(self.f.db)+'-shm').exists())
    def write_programs(self,programs):
        p=self.f.ledgers/'research_program_state.json';p.chmod(0o644)
        p.write_text(json.dumps({'generated_at':'2026-10-01T00:00:00Z','status':'WAITING','programs':programs}))
        p.chmod(0o444)
    def project_programs(self):
        with patch.object(fixtures.consumer,'readers',fixed_readers):
            return fixtures.consumer.consume(fixtures.query(),root=self.f.root)['snapshot']['research']['programs']
    def test_program_dictionary_key_preserved_without_silent_rename(self):
        source={'program-keyed-1':{'status':'WAITING','private_auth':'SYNTHETIC_NOT_A_CREDENTIAL'}}
        old=fixtures.readers.public_json('programs',{'programs':source})
        self.assertNotIn('program_id',old['programs'][0])
        self.write_programs(source);projected=self.project_programs()
        self.assertEqual(projected['program_headers'][0]['program_id'],'program-keyed-1')
        self.assertEqual(projected['program_headers'][0]['status'],'WAITING')
        self.assertNotIn('private_auth',json.dumps(fixed_readers.public_json('programs',{'programs':source})))
        source['program-keyed-1']['program_id']='program-keyed-1';self.write_programs(source)
        self.assertEqual(self.project_programs()['program_headers'][0]['program_id'],'program-keyed-1')
        original_list=[{'program_id':'list-original-1','status':'WAITING'}]
        self.assertEqual(fixed_readers.public_json('programs',{'programs':original_list})['programs'],original_list)
    def test_program_key_id_conflicts_fail_source_closed_not_renamed(self):
        for inner in ('different-program',None,17):
            source={'program-keyed-1':{'program_id':inner,'status':'WAITING'}}
            with self.assertRaisesRegex(ValueError,'PROGRAM_KEY_ID_CONFLICT'):
                fixed_readers.public_json('programs',{'programs':source})
            self.write_programs(source);projected=self.project_programs()
            self.assertEqual(projected['source_status'],'UNKNOWN')
            self.assertEqual(projected['program_headers'],[])
        for key in ('', 'bad key', 17):
            with self.assertRaisesRegex(ValueError,'PROGRAM_KEY_OR_ENTRY_INVALID'):
                fixed_readers.public_json('programs',{'programs':{key:{'status':'WAITING'}}})

if __name__=='__main__':unittest.main(verbosity=2)
