"""SUPERSEDED WIP fixture harness. Not used by current_probe's default entry.

Use latest_driver_checks.py instead; this file is not a qualification record.
"""
import ast
import copy
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

HERE = Path(__file__).resolve().parent
G = HERE.parent
DRIVER_PATH = G / 'qualification/scoped_review_r4.py'
spec = importlib.util.spec_from_file_location('independent_driver_v2', DRIVER_PATH)
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)
V1_PATH = G / 'qualification/resource-readback.json'
V1_RAW = V1_PATH.read_bytes()
V1 = json.loads(V1_RAW)
ACTOR_DIR = G.parents[1] / 'predecessor-source-r35'
ACTORS = [ACTOR_DIR / p for p in ('accepted/actor-receipt.json', 'runtime-accepted/actor-receipt.json')]
SOURCE_PATH = ACTOR_DIR / 'review/manifest.json'
SOURCE_RAW = SOURCE_PATH.read_bytes()
SOURCE = json.loads(SOURCE_RAW)
OBS = {}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()

class FrozenClock:
    @classmethod
    def now(cls, tz):
        return datetime.datetime.fromisoformat(V1['created_at']) + datetime.timedelta(minutes=10)

class Fixture:
    """No signature/Registry installation is performed or simulated as authority."""
    def __init__(self, phase):
        self.phase = phase
        self.guard, self.relay, self.runner, self.original = (Mock() for _ in range(4))
        self.guard.MISSION = V1['mission']
        self.guard.OWNER_REF = V1['owner_source']
        self.prior = copy.deepcopy(V1)
        self.value = copy.deepcopy(V1)
        self.value.update(schema_version='same_mission_delta_review_resource_v2',
            prior_prepared_resource={'path':str(D.PRIOR_RESOURCE.relative_to(D.ROOT)), 'sha256':D.PRIOR_RESOURCE_PIN},
            revised_at=FrozenClock.now(datetime.timezone.utc).isoformat(),
            runtime={'path':str(Path(D.__file__).relative_to(D.ROOT)), 'sha256':sha(DRIVER_PATH.read_bytes())})
        self.pins = copy.deepcopy(SOURCE['consumer_migration_scope']['replacement_source_pins'])
        self.newpins = copy.deepcopy(self.pins)
        for folder in (G/'candidate/10_scripts',G/'transition/candidate/10_scripts'):
            for path in folder.glob('*.py'):
                self.newpins[path.name] = sha(path.read_bytes())
        self.request = b'unit-only review request, no paid invocation'
        self.request_ref = {'path':str((D.HERE/(phase+'-request.txt')).relative_to(D.ROOT)), 'sha256':sha(self.request)}
        self.event = {'event_id':'UNIT_QUALIFIED_SOURCE_EVENT_NOT_REAL_ACCEPTANCE'}
        self.event_ref = {'path':'04_reports/unit-only-event.json','sha256':sha(encoded(self.event))}
        self.signature = {'path':'15_hub_acceptance/unit-only-signature.json','sha256':'a'*64}
        self.receipt = {'schema_version':'research_supply_migration_acceptance_v1',
            'signature':copy.deepcopy(self.signature), 'registry_readback':copy.deepcopy(self.event_ref)}
        self.receipt_ref = {'path':'04_reports/unit-only-receipt.json','sha256':sha(encoded(self.receipt))}
        self.source_ref = ({'path':str(D.SOURCE35.relative_to(D.ROOT)), 'sha256':D.SOURCE35_PIN}
            if phase=='qualification' else {'path':str(D.PHASES['qualification'][1].relative_to(D.ROOT)), 'sha256':'b'*64})
        self.proof = {'source_manifest':copy.deepcopy(self.source_ref),
            'source_pins':copy.deepcopy(self.pins if phase=='qualification' else self.newpins),
            'signature':copy.deepcopy(self.signature), 'registry_event_id':self.event['event_id'],
            'registry_event_sha256':self.event_ref['sha256']}
        self.manifest = {'registry_role':'CURRENT_FROZEN_DELIVERY',
            'scoped_review_resource':self.value,
            'scoped_review_resource_reference':self.resource_ref(),
            'files':[dict(self.request_ref,bytes=len(self.request)),dict(self.value['runtime'],bytes=len(DRIVER_PATH.read_bytes()))],
            'prior_manifest':copy.deepcopy(self.source_ref), 'qualification_manifest':copy.deepcopy(self.source_ref),
            'qualification':self.receipt_ref,
            'consumer_migration_scope':{'original_source_pins':self.pins,'replacement_source_pins':self.newpins}}
        self.inventory = {ref['path']:{} for ref in self.prior['historical_intents']}
        self.original.inventory.side_effect = lambda root:self.inventory
        self.guard.raw.side_effect = lambda path:encoded(self.value)
        self.guard.decode.side_effect = json.loads
        self.guard.reference.side_effect = self.reference
        self.guard.checked.side_effect = self.checked
        self.auth = Mock(side_effect=lambda path,pin:copy.deepcopy(self.proof))

    def resource_ref(self):
        return {'path':str(D.RESOURCE.relative_to(D.ROOT)), 'sha256':sha(encoded(self.value))}

    def synchronize_resource_binding(self):
        self.manifest['scoped_review_resource_reference'] = self.resource_ref()

    def reference(self, root, path):
        if path==D.RESOURCE:return self.resource_ref()
        if path==Path(D.__file__):return self.value['runtime'] if self.value['runtime']['sha256']==sha(DRIVER_PATH.read_bytes()) else {'path':str(path.relative_to(root)), 'sha256':sha(DRIVER_PATH.read_bytes())}
        if path==D.PHASES[self.phase][1]:return {'path':str(path.relative_to(root)), 'sha256':sha(encoded(self.manifest))}
        if self.phase=='runtime' and path==D.PHASES['qualification'][1]:return copy.deepcopy(self.source_ref)
        if path.name==self.phase+'-request.txt':return copy.deepcopy(self.request_ref)
        raise AssertionError('unexpected reference read: '+str(path))

    def checked(self, root, ref):
        # Historical/upper/owner byte custody is unavailable locally; these three
        # exact preimages are the ONLY reader stubs. Other changed refs use hashes.
        if ref==self.value['prior_prepared_resource']:
            if ref['sha256']!=D.PRIOR_RESOURCE_PIN:raise ValueError('unit wrong prior pin')
            return encoded(self.prior)
        if ref==self.value['upper_config']:
            return encoded({'expires_at':self.prior['expires_at'], 'authorization':{'source':self.guard.OWNER_REF,'mission':self.guard.MISSION}})
        if ref==self.guard.OWNER_REF:return b'unit unavailable owner custody'
        if ref in self.prior['historical_intents']:return b'unit unavailable historical-intent custody'
        rows = {self.request_ref['path']:self.request, self.value['runtime']['path']:DRIVER_PATH.read_bytes(),
            self.receipt_ref['path']:encoded(self.receipt), self.event_ref['path']:encoded(self.event),
            str(D.PHASES[self.phase][1].relative_to(root)):encoded(self.manifest)}
        raw = rows[ref['path']]
        if sha(raw)!=ref['sha256']:raise ValueError('unit reference_hash')
        return raw

    def validate(self, observe=False):
        def intent(phase):
            return types.SimpleNamespace(exists=lambda:True,
                relative_to=lambda root:Path('09_configs/research_settlement_receiver_state/scoped-reviews-grammar-propagation-r4')/D.PHASES[phase][0]/'native-attempts/acceptor/launch-intent.json')
        with patch.object(D,'helpers',return_value=(self.guard,self.relay,self.runner,self.original)),patch.object(D,'authenticate_current_source',self.auth),patch.object(D,'intent',side_effect=intent),patch.object(D,'datetime',FrozenClock):
            return D.validate(self.phase,observe)

class DriverV2Tests(unittest.TestCase):
    def setUp(self):
        self.saved = {key:getattr(D,key) for key in ('HERE','INTAKE','SOURCE35','UPPER','PHASES','__file__')}
        D.HERE=D.EXPECTED_HERE
        D.INTAKE=D.HERE.parents[1]
        D.SOURCE35=D.INTAKE.parent/'predecessor-source-r35/review/manifest.json'
        D.UPPER=D.INTAKE/'receiver-freeze-r2/active-config.preimage.json'
        D.__file__=str(D.HERE/'scoped_review_r4.py')
        D.PHASES={p:(run,D.HERE.parent/'deployment'/('review' if p=='qualification' else 'runtime-review')/'manifest.json') for p,(run,_) in self.saved['PHASES'].items()}
        D._SOURCE_PROOF=None

    def tearDown(self):
        for key,value in self.saved.items():setattr(D,key,value)
        D._SOURCE_PROOF=None

    def test_schema_from_actual_receipts_and_original_consumer(self):
        for path in ACTORS:
            actor=json.loads(path.read_bytes())
            self.assertEqual(set(actor),{'schema_version','signature','registry_readback'})
            self.assertEqual(actor['schema_version'],'research_supply_migration_acceptance_v1')
        raw=(ACTOR_DIR/'consume_source.py').read_text()
        self.assertIn("schema_version='research_supply_migration_acceptance_v1'",raw)
        helper=(G.parents[1]/'layout-resume-r24/deploy_accepted.py').read_text()
        self.assertIn('actual_signature_and_registry',helper)
        OBS['receipt_schema']={'schema':'research_supply_migration_acceptance_v1',
            'sources':{str(p):sha(p.read_bytes()) for p in ACTORS+[ACTOR_DIR/'consume_source.py',G.parents[1]/'layout-resume-r24/deploy_accepted.py']},
            'note':'P.accepted itself binds signature/target/event, not schema; producer and original trusted_acceptance require this schema.'}

    def test_current_positive_qualification_and_runtime_fixtures(self):
        for phase in D.PHASES:
            f=Fixture(phase)
            self.assertEqual(len(f.proof['source_pins']),24)
            f.validate()
            f.auth.assert_called_once_with(D.ROOT/f.source_ref['path'],f.source_ref['sha256'])
        OBS['positive_scope']='Unit fixtures for two phases only; no actual accepted qualification, owner, Root or live source installation.'

    def test_v1_exact_hash_and_unextended_time_history_purposes(self):
        self.assertEqual(sha(V1_RAW),D.PRIOR_RESOURCE_PIN)
        self.assertEqual(len(V1['historical_intents']),56)
        self.assertEqual(len({r['path'] for r in V1['historical_intents']}),56)
        for field in ('created_at','expires_at','historical_intents','purposes'):
            f=Fixture('qualification')
            if field.endswith('_at'):f.value[field]='2026-10-02T00:00:00+00:00'
            elif field=='historical_intents':f.value[field]=f.value[field][:-1]
            else:f.value[field]={**f.value[field],'third':{}}
            f.synchronize_resource_binding()
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'no_new_time_or_debit_capacity'):f.validate()

    def test_wrong_prior_resource_path_hash_and_stale_runtime(self):
        for field,value in (('path','09_configs/foreign/resource.json'),('sha256','f'*64)):
            f=Fixture('qualification');f.value['prior_prepared_resource'][field]=value
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'immutable_prepared_revision'):f.validate()
        f=Fixture('qualification');f.value['runtime']['sha256']=V1['runtime']['sha256']
        with self.assertRaisesRegex(ValueError,'exact_frozen_resource'):f.validate()

    def test_foreign_namespace_rejects_before_loading_helpers(self):
        D.HERE=D.ROOT/'02_foreign/qualification'
        with patch.object(D,'module') as mod,self.assertRaisesRegex(ValueError,'actual_report_namespace'):
            D.helpers()
        mod.assert_not_called()
        with self.assertRaisesRegex(ValueError,'physical_module'):
            D.module(D.ROOT/'10_scripts/foreign.py','f'*64)

    def test_foreign_target_rejects_before_reference_or_auth(self):
        f=Fixture('qualification')
        D.PHASES['qualification']=(D.PHASES['qualification'][0],D.ROOT/'04_reports/foreign/manifest.json')
        f.value['purposes']['qualification']['target_path']=str(D.PHASES['qualification'][1].relative_to(D.ROOT))
        f.prior['purposes']['qualification']['target_path']=f.value['purposes']['qualification']['target_path']
        with self.assertRaisesRegex(ValueError,'exact_target_namespace'):f.validate()
        f.auth.assert_not_called()

    def test_missing_driver_and_changed_own_script_entries_reject(self):
        f=Fixture('qualification');f.manifest['files']=f.manifest['files'][:1]
        with self.assertRaisesRegex(ValueError,'driver_bound_to_target'):f.validate()
        f=Fixture('qualification');f.manifest['files'][1]['sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'reference_hash'):f.validate()

    def test_foreign_source35_and_runtime_old_source_reject(self):
        f=Fixture('qualification');f.manifest['prior_manifest']['sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'exact_prequalification_source35'):f.validate()
        f=Fixture('runtime');f.manifest['qualification_manifest']={'path':str(D.SOURCE35.relative_to(D.ROOT)),'sha256':D.SOURCE35_PIN}
        with self.assertRaisesRegex(ValueError,'exact_new_qualification_manifest'):f.validate()

    def test_full_source_pin_and_manifest_proof_drift_reject(self):
        for edit in ('pin','missing_pin','manifest'):
            f=Fixture('qualification')
            if edit=='pin':f.proof['source_pins']['research_development_supply.py']='f'*64
            elif edit=='missing_pin':f.proof['source_pins'].pop('research_development_supply.py')
            else:f.proof['source_manifest']['sha256']='f'*64
            with self.subTest(edit=edit),self.assertRaisesRegex(ValueError,'exact_authenticated_source_closure'):f.validate()

    def test_receipt_schema_signature_event_bytes_and_event_id_reject(self):
        for edit in ('schema','signature','event_hash','event_id'):
            f=Fixture('runtime')
            if edit=='schema':f.receipt['schema_version']='research_consumer_acceptance_v1'
            elif edit=='signature':f.receipt['signature']['sha256']='f'*64
            elif edit=='event_hash':f.proof['registry_event_sha256']='f'*64
            else:f.proof['registry_event_id']='foreign-event'
            f.receipt_ref['sha256']=sha(encoded(f.receipt))
            reason='real_qualification_receipt_required' if edit in ('schema','signature') else 'exact_qualification_registry_event'
            with self.subTest(edit=edit),self.assertRaisesRegex(ValueError,reason):f.validate()

    def test_56_58_uniqueness_foreign_debit_and_exact_two_purposes(self):
        f=Fixture('qualification')
        for phase in D.PHASES:
            f.inventory[str(D.intent(phase).relative_to(D.ROOT))]={}
        self.assertEqual(len(f.inventory),58);f.validate()
        f.inventory['09_configs/foreign-paid-intent']={}
        with self.assertRaisesRegex(ValueError,'bounded_global_inventory'):f.validate()
        f=Fixture('qualification');f.inventory.pop(next(iter(f.inventory)))
        with self.assertRaisesRegex(ValueError,'bounded_global_inventory'):f.validate()
        f=Fixture('qualification');f.value['limits']['global_total']=59
        with self.assertRaisesRegex(ValueError,'exact_frozen_resource'):f.validate()

    def test_expired_resource_observation_only(self):
        f=Fixture('qualification')
        class LateClock:
            @classmethod
            def now(cls,tz):return datetime.datetime.fromisoformat(V1['expires_at'])+datetime.timedelta(seconds=1)
        with patch.object(FrozenClock,'now',LateClock.now):
            with self.assertRaisesRegex(ValueError,'finite_time_window'):f.validate()
            f.validate(observe=True)

    def test_factory_fresh_cached_mismatch_no_cache_and_drift(self):
        factory=Mock();path=D.SOURCE35
        proof={'source_manifest':{'path':str(path.relative_to(D.ROOT)),'sha256':D.SOURCE35_PIN}}
        factory.installed.side_effect=ValueError('not accepted')
        with patch.object(D,'module',return_value=factory):
            with self.assertRaisesRegex(ValueError,'not accepted'):D.authenticate_current_source(path,D.SOURCE35_PIN)
            self.assertIsNone(D._SOURCE_PROOF)
            factory.installed.side_effect=None;factory.installed.return_value=(Mock(),proof)
            factory.recheck.return_value=proof
            D.authenticate_current_source(path,D.SOURCE35_PIN)
            D.authenticate_current_source(path,D.SOURCE35_PIN)
            self.assertEqual(factory.installed.call_count,2)  # one failed, one successful
            factory.recheck.assert_called_once_with(D.ROOT,proof)
            with self.assertRaisesRegex(ValueError,'same_process_source_binding'):D.authenticate_current_source(path,'f'*64)
            with self.assertRaisesRegex(ValueError,'same_process_source_binding'):D.authenticate_current_source(path.with_name('foreign.json'),D.SOURCE35_PIN)
            factory.recheck.side_effect=ValueError('source drift')
            with self.assertRaisesRegex(ValueError,'source drift'):D.authenticate_current_source(path,D.SOURCE35_PIN)

    def fenced_block(self,change=None,existing=False):
        tree=ast.parse(DRIVER_PATH.read_bytes())
        run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
        block=next(n for n in ast.walk(run) if isinstance(n,ast.With))
        end=next(i for i,n in enumerate(block.body) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='submitted' for t in n.targets))
        value={'unit':'resource'};target={'path':'04_reports/unit','sha256':'a'*64};request_ref={'path':'04_reports/unit-request','sha256':'b'*64}
        first=(Mock(),Mock(),Mock(),copy.deepcopy(value),copy.deepcopy(target),copy.deepcopy(request_ref))
        second=copy.deepcopy(first)
        if change:
            stage,key=change
            row=first if stage=='locked' else second
            if key=='resource':row[3]['unit']='foreign'
            else:row[4 if key=='target' else 5]['sha256']='f'*64
        guard=Mock();guard.checked.return_value=b'unit request'
        ns=dict(validate=Mock(side_effect=[first,second]),phase='qualification',require=D.require,
            value=value,target_ref=target,request_ref=request_ref,template_ref={'unit':'template'},
            intent=lambda phase:types.SimpleNamespace(exists=lambda:existing,parent=Path('/tmp/unit-never-written')),
            guard=guard,folder=MagicMock(),invocation={'unit':'invocation'},request='unit request',
            authorization='manifest-sha256:'+target['sha256'],unit='unit-no-launch',
            relay=Mock(now=lambda:'unit-time'),ROOT=D.ROOT,RESOURCE=D.RESOURCE)
        try:
            exec(compile(ast.Module(body=block.body[:end],type_ignores=[]),'<exact-v2-pre-submit>','exec'),ns)
        except ValueError:
            guard.freeze.assert_not_called()
            raise
        return guard

    def test_locked_and_post_quiescence_resource_target_request_drift_reject_before_debit(self):
        for stage in ('locked','quiescent'):
            for key in ('resource','target','request'):
                reason='fenced_invocation_snapshot_changed' if stage=='locked' else 'quiescent_invocation_snapshot_changed'
                with self.subTest(stage=stage,key=key),self.assertRaisesRegex(ValueError,reason):self.fenced_block((stage,key))

    def test_unchanged_fence_and_no_second_paid_attempt(self):
        guard=self.fenced_block()
        self.assertEqual(guard.freeze.call_count,4)
        with self.assertRaisesRegex(ValueError,'never_repeat_paid_delta_review'):self.fenced_block(existing=True)
        OBS['fence']='Exact candidate AST through freeze, with all side effects mocked; six drift variants and existing intent reject before freeze. No subprocess/run entry called.'
