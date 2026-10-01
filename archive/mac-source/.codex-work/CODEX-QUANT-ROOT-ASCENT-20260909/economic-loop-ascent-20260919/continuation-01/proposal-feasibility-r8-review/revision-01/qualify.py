"""Native-ready, offline challenger for Main's R8 recovery correction."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REVIEW = HERE.parent
C = REVIEW.parent
ARCHIVE = REVIEW / 'high-intent-recovery/inputs'
SOURCE = Path(os.environ.get('QF_R8_FINAL_CANDIDATE', C/'proposal-feasibility-r8-final/candidate'))
PINS = {
    'research_development_supply.py': 'c9eda99909762de5c8b52eb34c0c248fd3e3510f66b04af028e9e5acce9ce069',
    'research_development_supply_contract.py': '080f5a6f89ddd6d55b34fb4b64f374c7021ab6a367540062d6e5d906a463cbd0',
    'research_proposal_feasibility.py': '56610023918b357d1560159cafdc07f24ec5975d11e9e704412e47582fd08143',
}
DEPENDENCIES = {
    'research_development_publication.py': 'e13526dd08ad389c1b28bd3b1d64de16c69f1d65b10d4473caab56974d6cd0be',
    'test_publication.py': 'ec0f47fb81c2dc96bfffbddd771382e59bed2cd52df1f844295a9ba9d93b7ee2',
    'deterministic_hypothesis_dsl.py': '197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495',
    'actual-model-response.json': '171d9c960675309627c5e03f184673bbca5df2fdfacb959485feb5c6ad0e7c97',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def immutable(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == raw, 'immutable_conflict:' + str(path))
    else:
        with path.open('xb') as stream:
            stream.write(raw)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    exec(compile(path.read_bytes(), str(path), 'exec'), mod.__dict__)
    return mod


def setup_modules(capture):
    for name, expected in {**PINS, **DEPENDENCIES}.items():
        target = HERE/'inputs'/name
        if capture and not target.exists():
            source = (SOURCE if name in PINS else ARCHIVE)/name
            raw = source.read_bytes()
            require(sha(raw) == expected, 'source_identity:' + str(source))
            immutable(target, raw)
        require(sha(target.read_bytes()) == expected, 'snapshot_identity:' + name)
    global guard, contract, supply, publication, fixture, dsl, model
    guard = load('research_proposal_feasibility', HERE/'inputs/research_proposal_feasibility.py')
    contract = load('research_development_supply_contract', HERE/'inputs/research_development_supply_contract.py')
    supply = load('research_development_supply', HERE/'inputs/research_development_supply.py')
    publication = load('research_development_publication', HERE/'inputs/research_development_publication.py')
    fixture = load('r8_final_publication_fixture', HERE/'inputs/test_publication.py')
    dsl = load('deterministic_hypothesis_dsl', HERE/'inputs/deterministic_hypothesis_dsl.py')
    model = json.loads((HERE/'inputs/actual-model-response.json').read_bytes())


class RecoveryChallenge(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='r8-final-challenge-')
        self.addCleanup(temp.cleanup)
        fixture.HERE = Path(temp.name)
        self.case = fixture.PublicationFixture()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def visible(self):
        c = self.case
        return supply.visible_publication_for_recovery(c.root, c.directory, c.request)

    def intent_only(self):
        def stop(*args):
            raise ValueError('injected_prevalidation_stop')
        with self.assertRaisesRegex(ValueError, 'injected_prevalidation_stop'):
            self.case.publish(stop)
        self.assertEqual(self.case.reg.read_bytes(), self.case.before)
        self.assertFalse((self.case.directory/'publication.json').exists())

    def change_json(self, name, change):
        path = self.case.directory/name
        value = json.loads(path.read_bytes())
        change(value)
        path.write_bytes(contract.encoded(value))

    def test_intent_only_no_bypass_and_actual_response_rejected(self):
        self.intent_only()
        self.assertFalse(self.visible())
        with self.assertRaises(guard.ImpossibleEntries):
            contract.normalize_proposal(model, prior_keys=set(), validate_dsl=dsl.validate_execution_contract,
                                        entry_feasibility=not self.visible())

    def test_intent_pre_cas_with_old_validation_still_no_bypass(self):
        self.case.publish()
        (self.case.directory/'publication.json').unlink()
        self.case.reg.write_bytes(self.case.before)
        self.assertFalse(self.visible())

    def test_post_cas_receipt_loss_verified_and_no_readmission(self):
        self.case.crash_after_pointer()
        self.assertTrue(self.visible())
        def forbidden(*args):
            raise AssertionError('No readmission for an already visible program')
        self.case.controller.program_runtime = lambda *args: ({'status':'IN_FLIGHT'}, {})
        receipt = self.case.publish(forbidden)
        self.assertEqual(receipt['status'], 'PUBLISHED')
        self.assertEqual(self.case.proof_calls, ['new'])

    def test_receipt_visible_replay_identical(self):
        receipt = self.case.publish()
        self.assertTrue(self.visible())
        self.assertEqual(self.case.publish(), receipt)

    def test_receipt_cannot_claim_pre_cas_registry(self):
        self.case.publish()
        self.case.reg.write_bytes(self.case.before)
        with self.assertRaisesRegex(ValueError, 'current_registry_binding'):
            self.visible()

    def test_later_legitimate_disabled_program_preserved(self):
        receipt = self.case.publish()
        newer = self.case.put(self.case.root, '11_packages/later.json', {'program_id':'later'})
        value = json.loads(self.case.reg.read_bytes())
        for row in value['programs']:
            row['enabled'] = False
        value['programs'].append(dict(newer, enabled=True))
        self.case.reg.write_bytes(contract.encoded(value))
        before = self.case.reg.read_bytes()
        self.assertTrue(self.visible())
        self.assertEqual(self.case.publish(), receipt)
        self.assertEqual(self.case.reg.read_bytes(), before)

    def test_foreign_registry_without_receipt_fails(self):
        self.intent_only()
        self.case.reg.write_bytes(contract.encoded({'foreign':True}))
        with self.assertRaisesRegex(ValueError, 'foreign_registry'):
            self.visible()

    def test_foreign_request_fails(self):
        self.case.publish()
        self.case.request['task']['task_id'] = 'foreign'
        with self.assertRaisesRegex(ValueError, 'recovery_hash_or_request'):
            self.visible()

    def test_corrupt_plan_fails(self):
        self.intent_only()
        self.change_json('publication-intent.json', lambda v:v.update(registry_after_sha256='0'*64))
        with self.assertRaises(ValueError):
            self.visible()

    def test_corrupt_receipt_fails(self):
        self.case.publish()
        self.change_json('publication.json', lambda v:v.update(status='NOT_PUBLISHED'))
        with self.assertRaisesRegex(ValueError, 'receipt_binding'):
            self.visible()

    def test_post_cas_missing_proof_fails(self):
        self.case.crash_after_pointer()
        (self.case.directory/'prepublication-validation.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.visible()

    def test_wrong_package_proof_fails(self):
        self.case.publish()
        self.change_json('prepublication-validation.json', lambda v:v.update(package_manifest_sha256='0'*64))
        with self.assertRaisesRegex(ValueError, 'prevalidation_binding'):
            self.visible()

    def test_mutated_current_program_fails(self):
        receipt = self.case.publish()
        (self.case.root/receipt['program']['path']).write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'reference_identity'):
            self.visible()

    def test_wrong_after_hash_proof_fails(self):
        self.case.publish()
        self.change_json('prepublication-validation.json', lambda v:v.update(registry_after_sha256='0'*64))
        with self.assertRaisesRegex(ValueError, 'prevalidation_binding'):
            self.visible()

    def test_failed_admission_proof_fails(self):
        self.case.publish()
        self.change_json('prepublication-validation.json', lambda v:v.update(admission_preview={'semantic_admission':'FAIL'}))
        with self.assertRaisesRegex(ValueError, 'prevalidation_binding'):
            self.visible()

    def test_observer_settles_pre_cas_rejection_once_preserving_intent(self):
        c = self.case
        self.intent_only()
        intent = (c.directory/'publication-intent.json').read_bytes()
        registry = c.reg.read_bytes()
        c.request['context'] = {}
        c.request['context_sha256'] = contract.digest({})
        policy = {'policy_id':'offline-test', 'budget':{'max_proposals':1},
                  'canonical_floor':0, 'review_consumer':'fixture-review'}
        reference = {'path':'fixture-only-raw', 'sha256':'a'*64, 'economic_evidence':False}
        def rounds(*args):
            row = {'sequence':1, 'directory':c.directory, 'request':c.request}
            if (c.directory/'decision.json').exists():
                row['decision'] = supply.load(c.directory/'decision.json')
            return [row]
        controller = types.ModuleType('research_program_controller')
        controller.program_runtime = lambda *args: ({'status':'PROGRAM_COMPLETE'}, {})
        with patch.dict(sys.modules, {'research_program_controller':controller}), \
             patch.object(supply,'policy_from_registry',return_value=(policy, {})), \
             patch.object(supply,'rounds_at',side_effect=rounds), \
             patch.object(supply,'validate_request') as identity_boundary, \
             patch.object(supply,'canonical_request',return_value={}), \
             patch.object(supply,'received_proposal',return_value={'status':'RECEIVED','model':copy.deepcopy(model),'reference':reference}) as receive, \
             patch.object(supply,'decision',side_effect=lambda *args: {'status':'WAIT_BOUNDED_ALLOCATION_REVIEW'}), \
             patch.object(publication,'publish_program',side_effect=AssertionError('No publication')) as publish, \
             patch.object(supply,'model_request',side_effect=AssertionError('No new model request')):
            self.assertIsNone(supply.observer_candidate(c.root))
            first = (c.directory/'decision.json').read_bytes()
            self.assertIsNone(supply.observer_candidate(c.root))
        result = json.loads(first)
        self.assertEqual(result['status'],'PROPOSAL_REJECTED')
        self.assertEqual(result['recovery'],'UNPUBLISHED_INTENT_REJECTED_HISTORY_PRESERVED')
        self.assertEqual(result['source_reference'],reference)
        self.assertTrue(result['proposal_feasibility']['reject'])
        self.assertGreater(len(json.dumps(result['proposal_feasibility'])),500)
        self.assertEqual(receive.call_count,1)
        identity_boundary.assert_called_once_with(c.request['task'],c.root,for_admission=False)
        publish.assert_not_called()
        self.assertEqual((c.directory/'decision.json').read_bytes(),first)
        self.assertEqual((c.directory/'publication-intent.json').read_bytes(),intent)
        self.assertEqual(c.reg.read_bytes(),registry)
        self.assertFalse((c.directory/'publication.json').exists())


def run(capture, predicates):
    setup_modules(capture)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(RecoveryChallenge))
    predicate_summary = {'status':'NOT_RUN', 'reason':'Optional --predicates requires existing pandas runtime.'}
    if predicates:
        challenge = load('r8_preserved_challenge', REVIEW/'challenge.py')
        check = challenge.run(HERE/'inputs')
        predicate_summary = {'status':check['status'],'count':len(check['tests']),
                             'stable':check['stable'],'failures':[x for x in check['tests'] if not x['pass']]}
    good = result.wasSuccessful() and (not predicates or predicate_summary['status']=='PASS')
    for name, expected in {**PINS, **DEPENDENCIES}.items():
        require(sha((HERE/'inputs'/name).read_bytes())==expected,'input_changed_during_tests')
    return {'schema_version':'r8_challenger_corrected_recovery_v1',
        'at':datetime.now(timezone.utc).isoformat(), 'optimized':sys.flags.optimize>0,
        'status':'PASS' if good else 'FAIL', 'recovery_test_count':result.testsRun,
        'recovery_output':stream.getvalue(), 'predicate_challenge':predicate_summary,
        'candidate_source_absolute':str(SOURCE.resolve()),'candidate_pins':PINS,
        'dependencies':DEPENDENCIES,'script_sha256':sha(Path(__file__).read_bytes()),
        'prior_high_result_sha256':sha((REVIEW/'high-intent-recovery/RESULT.json').read_bytes()),
        'critical_findings':0 if good else None, 'high_findings':0 if good else None,
        'scope':'Bounded Builder code challenge. Publication fixture is synthetic; observer authentication/result boundaries are explicitly stubbed. No live acceptance claim.',
        'production_writes':0,'model_calls':0,'economic_dispatches':0,'formal_acceptance':False}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--capture',action='store_true')
    parser.add_argument('--predicates',action='store_true')
    parser.add_argument('--output',choices=['RESULT.json','RESULT-final.json','RESULT-optimized.json','RESULT-native.json'])
    args=parser.parse_args()
    value=run(args.capture,args.predicates)
    raw=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
    if args.output:immutable(HERE/args.output,raw)
    print(raw.decode(),end='')
    sys.exit(0 if value['status']=='PASS' else 1)
