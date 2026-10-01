"""Real captured read-only projection; writes only disposable local fixtures."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'preimage'))
import observer_knowledge_projection as projector

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value

old=module('facts_preimage',HERE/'preimage/mission_live_facts.py')
new=module('facts_candidate',HERE/'candidate/mission_live_facts.py')
CAPTURE=json.loads((HERE/'live-projection.json').read_bytes())
LIVE=CAPTURE['projection']
DOCUMENT=(HERE/'fixtures/latest_handoff.md').read_bytes()
MANIFEST=(HERE/'fixtures/publication.json').read_bytes()
META=projector.validate_document(DOCUMENT)

@contextmanager
def facts(version=new):
    with patch.dict(sys.modules,{'mission_live_facts':version}):
        yield

def clock_refresh(value,number):
    result=deepcopy(value)
    stamp=(datetime.fromisoformat(CAPTURE['observed_at'])+timedelta(minutes=number)).isoformat()
    result['source_generated_at']=stamp
    payload=result['payload']
    payload['selector_source_generated_at']=stamp
    runtime=payload['runtime_facts']
    runtime['program_state_source']['sha256']=hashlib.sha256(('synthetic-clock-'+str(number)).encode()).hexdigest()
    for program in runtime['programs']:
        program['source_generated_at']=stamp
    # Synthetic same-read-hour refresh, not another observed Hub cycle.
    result['semantic_sha256']=projector.semantic_sha(payload)
    return result

def changed_claim(value):
    result=deepcopy(value)
    runtime=result['payload']['runtime_facts']
    coord=runtime['current_coordination']
    coord['claims']['state']='LOCAL_TEST_CHANGED_CLAIM_NOT_AUTHORITY'
    coord['sha256']=hashlib.sha256(b'synthetic changed coordination body').hexdigest()
    for record in runtime['knowledge_delivery']['records']:
        if record['role']=='coordination':record['sha256']=coord['sha256']
    runtime['knowledge_delivery']['index_sha256']=hashlib.sha256(b'synthetic changed index').hexdigest()
    result['semantic_sha256']=projector.semantic_sha(result['payload'])
    return result

class DedupTests(unittest.TestCase):
    def setUp(self):
        parent=HERE/'test-runtime'
        parent.mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name)
        shutil.copyfile(HERE/'fixtures/latest_handoff.md',self.directory/'latest_handoff.md')
        shutil.copyfile(HERE/'fixtures/publication.json',self.directory/'publication.json')
        self.projection=deepcopy(LIVE)

    def contents(self):
        return tuple((self.directory/name).read_bytes() for name in ('latest_handoff.md','publication.json'))

    def publish(self,value=None,version=new,**kwargs):
        with facts(version):
            return projector.commit_projection(self.directory,value or self.projection,**kwargs)

    def rewrite_pair(self,raw):
        (self.directory/'latest_handoff.md').write_bytes(raw)
        manifest=json.loads(MANIFEST)
        manifest['documents'][0]['sha256']=projector.digest(raw)
        (self.directory/'publication.json').write_bytes(projector.json_bytes(manifest))

    def test_captured_identities_and_same_semantic(self):
        self.assertEqual(projector.digest(DOCUMENT),'0a7824d27d83e5a20c2976418398cedd44361be173fbfc71b413ff9966920f91')
        self.assertEqual(META['revision'],569)
        self.assertEqual(self.projection['semantic_sha256'],META['projection_semantic_sha256'])
        self.assertNotEqual(CAPTURE['program_state_provenance'],META['program_state_provenance'])
        self.assertEqual(projector.digest((HERE/'preimage/observer_knowledge_projection.py').read_bytes()),
                         '0690ff153472c5b188a5a60a72f16511ab114772da5017288ca68e35933a01b2')
        self.assertEqual(projector.digest((HERE/'preimage/mission_live_facts.py').read_bytes()),
                         '1a9a915968a01c8029e17eaf52fc0de90c3753e0042ecd070f7f7cadc248d032')

    def test_original_fails_real569_without_mutating_pair(self):
        before=self.contents()
        with self.assertRaisesRegex(projector.ContractError,'MANAGED_HANDOFF_CONTENT_CONFLICT'):
            self.publish(version=old)
        self.assertEqual(before,self.contents())

    def test_existing_restore_recovers_full_header_and_body_provenance(self):
        frozen=projector.preserve_published_provenance(self.projection,META)
        self.assertEqual(projector.state_provenance(frozen['payload']),META['program_state_provenance'])
        self.assertEqual(frozen['source_generated_at'],META['source_generated_at'])
        with facts(old):
            raw=projector.render(frozen,569)
            self.assertEqual(projector.validate_document(raw),META)
            self.assertNotEqual(raw,DOCUMENT)
            self.assertEqual(projector.render(json.loads(projector.json_bytes(frozen)),569),DOCUMENT)
        for line in DOCUMENT.decode().splitlines():
            if 'Complete program-state source:' in line:
                self.assertIn(line,raw.decode())

    def test_original_difference_is_only_claim_line_order(self):
        frozen=projector.preserve_published_provenance(self.projection,META)
        with facts(old):raw=projector.render(frozen,569)
        def groups(body):
            claims=[];remaining=[]
            for line in body.decode().splitlines():
                if any(line.startswith('- '+key+': ') for key in old.COORDINATION_FIELDS):claims.append(line)
                else:remaining.append(line)
            return claims,remaining
        a,rest_a=groups(DOCUMENT);b,rest_b=groups(raw)
        self.assertNotEqual(a,b)
        self.assertEqual(sorted(a),sorted(b))
        self.assertEqual(rest_a,rest_b)

    def test_candidate_exact569_dedup_no_atomic_writes(self):
        before=self.contents()
        with patch.object(projector,'atomic_write',side_effect=AssertionError('dedup wrote content')):
            result=self.publish()
        self.assertEqual(result['status'],'DEDUP_NOOP')
        self.assertEqual(result['revision'],569)
        self.assertFalse(result['canonical'])
        self.assertEqual(before,self.contents())

    def test_all_720_claim_mapping_orders_identical_bytes(self):
        frozen=projector.preserve_published_provenance(self.projection,META)
        claims=frozen['payload']['runtime_facts']['current_coordination']['claims']
        for order in itertools.permutations(claims):
            with self.subTest(order=order):
                changed=deepcopy(frozen)
                changed['payload']['runtime_facts']['current_coordination']['claims']={k:claims[k] for k in order}
                with facts():self.assertEqual(projector.render(changed,569),DOCUMENT)

    def test_twelve_clock_refreshes_dedup_without_revision_churn(self):
        before=self.contents()
        with patch.object(projector,'atomic_write',side_effect=AssertionError('refresh wrote content')):
            for i in range(12):
                value=clock_refresh(self.projection,i)
                self.assertEqual(value['semantic_sha256'],META['projection_semantic_sha256'])
                result=self.publish(value)
                self.assertEqual((result['status'],result['revision']),('DEDUP_NOOP',569))
        self.assertEqual(before,self.contents())

    def test_real_semantic_change_updates_once_then_dedups(self):
        value=changed_claim(self.projection)
        self.assertNotEqual(value['semantic_sha256'],self.projection['semantic_sha256'])
        result=self.publish(value)
        self.assertEqual((result['status'],result['revision']),('UPDATED',570))
        before=self.contents()
        self.assertIn(b'LOCAL_TEST_CHANGED_CLAIM_NOT_AUTHORITY',before[0])
        for i in range(4):
            result=self.publish(clock_refresh(value,i))
            self.assertEqual((result['status'],result['revision']),('DEDUP_NOOP',570))
            self.assertEqual(before,self.contents())

    def test_hour_transition_remains_semantic_not_suppressed(self):
        value=deepcopy(self.projection)
        value['payload']['runtime_facts']['read_hour']='2026-09-19T18:00:00+00:00'
        value['source_generated_at']='2026-09-19T18:00:01+00:00'
        value['semantic_sha256']=projector.semantic_sha(value['payload'])
        self.assertEqual(self.publish(value)['status'],'UPDATED')

    def test_meaningful_list_order_remains_semantic(self):
        value=deepcopy(self.projection)
        value['payload']['runtime_facts']['current_coordination']['claims']['withdrawn_inferences'].reverse()
        value['semantic_sha256']=projector.semantic_sha(value['payload'])
        self.assertNotEqual(value['semantic_sha256'],self.projection['semantic_sha256'])
        self.assertEqual(self.publish(value)['status'],'UPDATED')

    def test_forged_old_semantic_rejects_changed_claim(self):
        value=changed_claim(self.projection)
        value['semantic_sha256']=self.projection['semantic_sha256']
        with self.assertRaisesRegex(projector.ContractError,'SEMANTIC_HASH_MISMATCH'):
            self.publish(value)

    def test_body_only_tamper_rejects_pair(self):
        (self.directory/'latest_handoff.md').write_bytes(DOCUMENT+b'edited\n')
        with self.assertRaisesRegex(projector.ContractError,'PUBLICATION_PAIR_MISMATCH'):
            self.publish()

    def test_coherently_rehashed_body_tamper_still_rejects_managed_content(self):
        self.rewrite_pair(DOCUMENT+b'edited\n')
        before=self.contents()
        with self.assertRaisesRegex(projector.ContractError,'MANAGED_HANDOFF_CONTENT_CONFLICT'):
            self.publish()
        self.assertEqual(before,self.contents())

    def test_rehashed_claim_line_reorder_still_rejects(self):
        frozen=projector.preserve_published_provenance(self.projection,META)
        with facts(old):reordered=projector.render(frozen,569)
        self.assertNotEqual(reordered,DOCUMENT)
        self.rewrite_pair(reordered)
        with self.assertRaisesRegex(projector.ContractError,'MANAGED_HANDOFF_CONTENT_CONFLICT'):
            self.publish()

    def test_provenance_restore_remains_necessary(self):
        with patch.object(projector,'preserve_published_provenance',side_effect=lambda value,meta:deepcopy(value)):
            with self.assertRaisesRegex(projector.ContractError,'MANAGED_HANDOFF_CONTENT_CONFLICT'):
                self.publish()

    def test_existing_apply_entrypoint_replays_without_content_writes(self):
        before=self.contents()
        with facts(), patch.object(projector,'project_status',side_effect=[clock_refresh(self.projection,i) for i in range(3)]):
            with patch.object(projector,'atomic_write',side_effect=AssertionError('natural replay wrote content')):
                for _ in range(3):
                    result=projector.run(self.directory,self.directory,apply=True)
                    self.assertEqual((result['status'],result['revision']),('DEDUP_NOOP',569))
        self.assertEqual(before,self.contents())

    def test_rehashed_header_provenance_tamper_still_rejects(self):
        meta=deepcopy(META);meta['program_state_provenance']['sha256']='f'*64
        body=(projector.HEADER+json.dumps(meta,sort_keys=True,separators=(',',':'))+' -->\n').encode()+DOCUMENT.split(b'\n',1)[1]
        self.rewrite_pair(body)
        with self.assertRaisesRegex(projector.ContractError,'MANAGED_HANDOFF_CONTENT_CONFLICT'):
            self.publish()

    def test_missing_provenance_program_scope_still_rejects(self):
        meta=deepcopy(META);meta['program_state_provenance']['program_times']={}
        body=(projector.HEADER+json.dumps(meta,sort_keys=True,separators=(',',':'))+' -->\n').encode()+DOCUMENT.split(b'\n',1)[1]
        self.rewrite_pair(body)
        with self.assertRaisesRegex(projector.ContractError,'PUBLISHED_PROVENANCE_PROGRAM_SCOPE'):
            self.publish()

    def test_wrong_drive_identity_still_rejects(self):
        manifest=json.loads(MANIFEST)
        manifest['documents'][0]['drive_file_id']='another-file-identity'
        (self.directory/'publication.json').write_bytes(projector.json_bytes(manifest))
        with self.assertRaisesRegex(projector.ContractError,'EXACT_HANDOFF_REFERENCE_REQUIRED'):
            self.publish()

    def test_wrong_mission_still_rejects(self):
        manifest=json.loads(MANIFEST);manifest['mission']='OTHER_MISSION'
        (self.directory/'publication.json').write_bytes(projector.json_bytes(manifest))
        with self.assertRaisesRegex(projector.ContractError,'PUBLICATION_METADATA_REJECTED'):
            self.publish()

    def test_revision_pair_mismatch_still_rejects(self):
        manifest=json.loads(MANIFEST);manifest['revision']+=1
        (self.directory/'publication.json').write_bytes(projector.json_bytes(manifest))
        with self.assertRaisesRegex(projector.ContractError,'PUBLICATION_PAIR_MISMATCH'):
            self.publish()

    def test_canonical_or_economic_authority_promotion_still_rejects(self):
        for key,val in [('canonical',True),('economic_acceptance','ACCEPTED')]:
            with self.subTest(key=key):
                value=deepcopy(self.projection);value['payload'][key]=val
                value['semantic_sha256']=projector.semantic_sha(value['payload'])
                with self.assertRaisesRegex(projector.ContractError,'PROJECTION_BOUNDARY'):
                    self.publish(value)

    def test_coordination_authority_and_reference_guard_still_rejects(self):
        for field,value in [('authority','CANONICAL_ACCEPTANCE'),('sha256','f'*64)]:
            with self.subTest(field=field):
                projection=deepcopy(self.projection)
                projection['payload']['runtime_facts']['current_coordination'][field]=value
                projection['semantic_sha256']=projector.semantic_sha(projection['payload'])
                with self.assertRaisesRegex(ValueError,'COORDINATION_(AUTHORITY|REFERENCE_BINDING)'):
                    self.publish(projection)

    def test_claim_control_character_or_unknown_field_still_rejects(self):
        for key,value in [('state','bad\nvalue'),('unknown_field','value')]:
            with self.subTest(key=key):
                projection=deepcopy(self.projection)
                projection['payload']['runtime_facts']['current_coordination']['claims'][key]=value
                projection['semantic_sha256']=projector.semantic_sha(projection['payload'])
                with self.assertRaisesRegex(ValueError,'COORDINATION_(CLAIM_SHAPE|FIELDS)'):
                    self.publish(projection)

    def test_crash_recovery_then_repeated_refresh_keeps_guards(self):
        for phase in ('after_document','after_manifest'):
            with self.subTest(phase=phase):
                (self.directory/'latest_handoff.md').write_bytes(DOCUMENT)
                (self.directory/'publication.json').write_bytes(MANIFEST)
                value=changed_claim(self.projection)
                def crash(current):
                    if current==phase:raise RuntimeError('injected local crash')
                with self.assertRaisesRegex(RuntimeError,'injected local crash'):
                    self.publish(value,fault=crash)
                result=self.publish(clock_refresh(value,1))
                self.assertTrue(result['recovered_transaction'])
                self.assertEqual((result['status'],result['revision']),('DEDUP_NOOP',570))
                self.assertFalse((self.directory/'runtime/observer-publication-pending.json').exists())
                self.assertEqual(self.publish(clock_refresh(value,2))['status'],'DEDUP_NOOP')

    def test_legacy_v2_v3_facts_output_unchanged(self):
        for schema in ('mission-live-facts/v2','mission-live-facts/v3'):
            with self.subTest(schema=schema):
                value=deepcopy(self.projection['payload']['runtime_facts'])
                value['schema']=schema
                del value['current_coordination'],value['program_state_source']
                if schema=='mission-live-facts/v2':del value['knowledge_delivery']
                self.assertEqual(old.render(value),new.render(value))

    def test_input_object_not_mutated(self):
        before=deepcopy(self.projection)
        self.publish()
        self.assertEqual(before,self.projection)

if __name__=='__main__':
    unittest.main(verbosity=2)
