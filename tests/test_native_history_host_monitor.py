"""Original Host custody: unknown create/start never creates a second child."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from producer import native_history_host as H


IMAGE = 'sha256:'+'1'*64
CID = 'c'*64


def fixture():
    request = dict(schema=H.SCHEMA, experiment_id='registered_rule',
        registration_record_id='a'*64, running_record_id='b'*64,
        recipe_key='d'*64, source_manifest_sha256='e'*64,
        request=dict(path=H.ROOT+'/records/registered_rule/native_history/REQUEST.json',
                     bytes=1024, sha256='f'*64), phase='REQUESTED', host_exit=None)
    mounts = []
    for target in ('', '/config', '/freeze', '/state', '/records'):
        mounts.append(dict(Type='volume', Source='qf-public-source' if not target else 'qf-data',
            Target=H.ROOT+target, ReadOnly=not target,
            VolumeOptions=dict(Subpath='runtime'+target)))
    parent = dict(Id='2'*64, Config=dict(Env=['PATH=/usr/local/bin',
        'QF_NODE_SOURCE_MANIFEST_SHA256='+'e'*64, 'QF_NATIVE_SOURCE_COMMIT='+'3'*40,
        'QF_NATIVE_HISTORY_HOST=1', 'QF_RAM_SIGNER_FD=9']), HostConfig=dict(Mounts=mounts))
    config = dict(Image=IMAGE, User='1000:1000', Entrypoint=['/usr/local/bin/python3.14'],
        WorkingDir=H.ROOT, OpenStdin=False, StdinOnce=False, Tty=False,
        ExposedPorts=None, Volumes=None, Hostname='qf-native-history', Cmd=[], Labels={},
        Env=['PATH=/usr/local/bin']+[k+'='+v for k,v in sorted(H.child_environment(parent).items())])
    host = dict(NetworkMode='none', ReadonlyRootfs=True, Privileged=False, CapDrop=['ALL'],
        CapAdd=None, RestartPolicy={'Name':'no','MaximumRetryCount':0}, AutoRemove=False,
        Memory=4*1024**3, NanoCpus=2_000_000_000, PidsLimit=128,
        ExtraHosts=['qf-public-egress:127.0.0.1'], SecurityOpt=['no-new-privileges'],
        Binds=None, Devices=[], DeviceRequests=None, PortBindings={}, VolumesFrom=None,
        Links=None, PidMode='', IpcMode='private', UTSMode='', UsernsMode='', Mounts=[])
    return request, parent, dict(schema='QF_NATIVE_HISTORY_CHILD_DESCRIPTOR_V1',
                                Config=config, HostConfig=host)


class Engine:
    def __init__(self, request, parent, contract):
        self.request, self.parent, self.contract = deepcopy(request), parent, contract
        self.cache = None
        self.plan_memory_proof = None
        self.created = None
        self.calls = []
        self.create_timeout = self.start_timeout = self.corrupt = False

    def call(self, args, *, timeout):
        self.calls.append(deepcopy(args))
        if args[0] == 'exec':
            if args[6] == H.READ_CODE:
                value = dict(self.request,_prediction_cache_mount=self.cache) if self.cache else self.request
            elif args[6] == H.READ_PLAN_MEMORY_CODE:
                if args[7:] != [self.request['experiment_id'], self.request['request']['sha256']]:
                    raise AssertionError('wrong request identity for memory proof')
                value = self.plan_memory_proof
            elif args[6] == H.COMPLETE_CODE:
                completion = json.loads(args[8])
                self.request = dict(self.request, phase='EXITED', host_exit=completion)
                value = self.request
            else: raise AssertionError('unrecognized guest command')
            return subprocess.CompletedProcess(args, 0, json.dumps(value).encode(), b'')
        if args[0] == 'create':
            if self.created is not None: raise AssertionError('duplicate create')
            expected = H.expected_descriptor(self.contract, self.parent, self.request, IMAGE,self.cache)
            if '--memory-swap' in args:
                expected['HostConfig']['Memory'] = int(args[args.index('--memory')+1])
                expected['HostConfig']['MemorySwap'] = int(args[args.index('--memory-swap')+1])
            self.created = dict(expected, Id=CID, Image=IMAGE,
                Name='/'+H.child_name(self.request),
                State=dict(Status='created', Running=False, Restarting=False, Dead=False,
                           ExitCode=0, FinishedAt='2026-11-19T03:00:00Z'),
                Mounts=[dict(Destination=r['Target'], Name=r['Source'], RW=not r.get('ReadOnly',False))
                        for r in expected['HostConfig']['Mounts']])
            if self.corrupt: self.created['HostConfig']['UnexpectedDaemonField'] = True
            if self.create_timeout: raise subprocess.TimeoutExpired(args, timeout)
            return subprocess.CompletedProcess(args, 0, (CID+'\n').encode(), b'')
        if args[0] == 'start':
            if self.start_timeout: raise subprocess.TimeoutExpired(args, timeout)
            self.created['State'].update(Status='running', Running=True)
            return subprocess.CompletedProcess(args, 0, (CID+'\n').encode(), b'')
        raise AssertionError('non-fixed Docker operation')

    def inspect(self, identity):
        if self.created is None: raise FileNotFoundError('original name not observed')
        if identity not in (CID, H.child_name(self.request)): raise AssertionError(identity)
        return deepcopy(self.created)


class HostCustody(unittest.TestCase):
    def test_cache_view_never_changes_durable_completion_identity(self):
        self.setup_monitor()
        self.engine.cache=dict(parent_experiment_id='prior_model',model_identifier='qf_1m_0123456789abcdef',
            request_sha256=self.engine.request['request']['sha256'])
        self.tick();self.tick()
        self.assertEqual((self.count('create'),self.count('start')),(1,1))
        self.engine.created['State'].update(Status='exited',Running=False)
        self.tick()
        self.assertEqual(self.state['native_history']['phase'],'EXITED_PUBLISHED')
        self.assertNotIn('_prediction_cache_mount',self.engine.request)
        self.assertEqual(len(self.engine.created['HostConfig']['Mounts']),7)
        altered=deepcopy(self.engine.created);altered['HostConfig']['Mounts'][-1]['ReadOnly']=False
        expected=H.expected_descriptor(self.engine.contract,self.engine.parent,self.engine.request,IMAGE,self.engine.cache)
        with self.assertRaisesRegex(ValueError,'descriptor_changed'):
            H.verify_container(altered,expected,H.child_name(self.engine.request),IMAGE)

    def test_cached_mount_is_readonly_same_volume_and_exact_request_bound(self):
        request,parent,contract=fixture()
        cache=dict(parent_experiment_id='prior_model',model_identifier='qf_1m_0123456789abcdef',
                   request_sha256=request['request']['sha256'])
        expected=H.expected_descriptor(contract,parent,request,IMAGE,cache)
        mount=expected['HostConfig']['Mounts'][-1]
        self.assertTrue(mount['ReadOnly']);self.assertEqual(mount['Source'],'qf-data')
        self.assertEqual(mount['VolumeOptions']['Subpath'],
            'runtime/records/prior_model/native_history/user_data/models/qf_1m_0123456789abcdef/backtesting_predictions')
        args=H.create_arguments(parent,request,IMAGE,cache)
        self.assertIn('type=volume,src=qf-data,dst='+mount['Target']+
            ',volume-subpath='+mount['VolumeOptions']['Subpath']+',readonly',args)
        for change in (dict(parent_experiment_id='../other'),dict(model_identifier='bad/path'),
                       dict(request_sha256='0'*64),dict(parent_experiment_id=request['experiment_id'])):
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,'cache_mount_binding'):
                H.child_mounts(parent,request,dict(cache,**change))

    def setup_monitor(self):
        request, parent, contract = fixture()
        self.engine = Engine(request, parent, contract)
        self.saved = []
        self.state = {'state':'ATTACH_EXISTING', 'generation':1}
        self.monitor = H.Monitor(parent=parent, contract=contract, image=IMAGE,
            call=self.engine.call, inspect=self.engine.inspect, state=self.state,
            persist=lambda value:self.saved.append(deepcopy(value)))

    def tick(self):
        self.monitor.next_read = 0
        self.monitor.tick()

    def count(self, operation):
        return sum(c[0] == operation for c in self.engine.calls)

    def test_source_rotation_reuses_only_the_exact_settled_slot(self):
        self.setup_monitor()
        self.tick()
        self.tick()
        self.engine.created['State'].update(Status='exited', Running=False)
        self.tick()
        original = deepcopy(self.engine.request)
        self.assertEqual(self.state['native_history']['phase'], 'EXITED_PUBLISHED')
        env = self.engine.parent['Config']['Env']
        env[env.index('QF_NODE_SOURCE_MANIFEST_SHA256='+'e'*64)] = 'QF_NODE_SOURCE_MANIFEST_SHA256='+'d'*64
        before = deepcopy(self.state)
        calls = len(self.engine.calls)
        saves = len(self.saved)

        self.monitor._observe_request(deepcopy(original))
        wrong_completion = deepcopy(original)
        wrong_completion['host_exit']['exit_code'] = 1
        wrong_container = deepcopy(original)
        wrong_container['host_exit']['container_id'] = '0'*64
        wrong_request = deepcopy(original)
        wrong_request['request']['sha256'] = '0'*64
        wrong_source = dict(original, source_manifest_sha256='d'*64)
        pending = dict(original, phase='REQUESTED', host_exit=None)
        for request, reason in (
            (wrong_completion, 'history_pointer_source'),
            (wrong_container, 'history_pointer_source'),
            (wrong_request, 'history_settled_receipt_binding'),
            (wrong_source, 'history_pointer_source'),
            (pending, 'history_pointer_source'),
        ):
            with self.subTest(reason=reason, request=request), self.assertRaisesRegex(ValueError, reason):
                self.monitor._observe_request(request)
        self.assertEqual(self.state, before)
        self.state['native_history']['phase'] = 'EXIT_PUBLISH_INTENT'
        with self.assertRaisesRegex(ValueError, 'history_pointer_source'):
            self.monitor._observe_request(deepcopy(original))
        self.assertEqual(self.state['native_history']['phase'], 'EXIT_PUBLISH_INTENT')
        self.assertEqual((len(self.engine.calls), len(self.saved)), (calls, saves))

    def test_frozen_child_limits_reach_create_and_readback(self):
        self.setup_monitor()
        self.engine.contract['HostConfig'].update(Memory=6*1024**3, NanoCpus=3_250_000_001)
        self.tick()
        args, = [c for c in self.engine.calls if c[0] == 'create']
        self.assertEqual(args[args.index('--memory')+1], str(6*1024**3))
        self.assertEqual(args[args.index('--cpus')+1], '3.250000001')
        self.assertEqual(self.count('start'), 1)
        self.engine.created['HostConfig']['NanoCpus'] -= 1
        self.tick()
        self.assertEqual(self.state['native_history']['reason'], 'history_full_container_descriptor_changed')

    def test_invalid_frozen_child_limits_do_not_create(self):
        for key, value in (('Memory', 6*1024**2-1), ('NanoCpus', 0), ('NanoCpus', True)):
            with self.subTest(key=key, value=value):
                self.setup_monitor()
                self.engine.contract['HostConfig'][key] = value
                self.tick()
                self.assertEqual(self.count('create'), 0)
                self.assertEqual(self.state['native_history']['reason'], 'history_child_isolation_contract')

    def test_exact_one_child_and_exit_publish_are_idempotent(self):
        self.setup_monitor(); self.tick()
        self.assertEqual((self.count('create'),self.count('start')), (1,1))
        self.tick()
        self.engine.created['State'].update(Status='exited', Running=False)
        self.tick()
        self.assertEqual(self.state['native_history']['phase'], 'EXITED_PUBLISHED')
        saved = len(self.saved)
        self.tick()
        self.assertEqual(len(self.saved), saved)
        self.assertEqual((self.count('create'),self.count('start')), (1,1))
        self.assertEqual(self.state['state'], 'ATTACH_EXISTING')

    def test_terminal_readback_updates_only_the_bound_settled_child(self):
        self.setup_monitor(); self.tick()
        with self.assertRaisesRegex(ValueError,'history_terminal_record_identity'):
            self.monitor._observe_request(dict(self.engine.request,_terminal_record_id='f'*64))
        self.engine.created['State'].update(Status='exited',Running=False)
        self.tick()
        original=deepcopy(self.engine.request)
        with self.assertRaisesRegex(ValueError,'history_terminal_record_identity'):
            self.monitor._observe_request(dict(original,_terminal_record_id='invalid'))
        self.monitor._observe_request(dict(original,_terminal_record_id=None))
        self.assertIsNone(self.state['native_history']['terminal_record_id'])
        self.monitor._observe_request(dict(original,_terminal_record_id='f'*64))
        saved=len(self.saved)
        self.monitor._observe_request(dict(original,_terminal_record_id='f'*64))
        self.monitor._observe_request(dict(original,_terminal_record_id=None))
        self.assertEqual(self.state['native_history']['terminal_record_id'],'f'*64)
        self.assertEqual(len(self.saved),saved)
        self.assertEqual((self.count('create'),self.count('start')),(1,1))

    def test_legacy_settled_child_keeps_its_original_wake_identity(self):
        self.setup_monitor()
        self.tick()
        self.engine.created['State'].update(Status='exited', Running=False)
        self.tick()
        custody = self.state['native_history']
        custody.pop('terminal_record_id', None)
        old_custody = deepcopy(custody)
        saved = len(self.saved)
        calls = len(self.engine.calls)

        self.monitor._observe_request(dict(self.engine.request, _terminal_record_id=None))
        self.monitor._observe_request(dict(self.engine.request, _terminal_record_id='4'*64))

        self.assertEqual(self.state['native_history'], old_custody)
        self.assertEqual(len(self.saved), saved)
        self.assertEqual(len(self.engine.calls), calls)

    def test_committed_completion_with_unknown_exec_result_does_not_block_next(self):
        self.setup_monitor();self.tick()
        self.engine.created['State'].update(Status='exited',Running=False)
        original=self.engine.call
        def committed_but_unknown(args,*,timeout):
            result=original(args,timeout=timeout)
            if args[0]=='exec'and args[6]==H.COMPLETE_CODE:
                raise subprocess.TimeoutExpired(args,timeout)
            return result
        self.monitor.call=committed_but_unknown;self.tick()
        self.assertEqual(self.state['native_history']['phase'],'EXIT_PUBLISH_INTENT')
        self.assertEqual(self.engine.request['phase'],'EXITED')
        request=deepcopy(self.engine.request)
        request.update(experiment_id='registered_next',running_record_id='7'*64,
                       phase='REQUESTED',host_exit=None)
        request['request']=dict(path=H.ROOT+'/records/registered_next/native_history/REQUEST.json',
                               bytes=1024,sha256='8'*64)
        self.engine.request=request;self.engine.created=None
        self.monitor.call=original;self.tick()
        self.assertEqual(self.count('create'),2)
        self.assertEqual(self.state['native_history']['request_sha256'],'8'*64)

    def test_unresolved_create_or_start_custody_still_rejects_another_request(self):
        for phase in ('CREATE_INTENT','CREATED','START_INTENT','START_REQUESTED'):
            with self.subTest(phase=phase):
                self.setup_monitor()
                self.state['native_history']=dict(request_sha256='9'*64,phase=phase)
                self.tick()
                self.assertEqual(self.count('create'),0)
                self.assertEqual(self.state['native_history']['reason'],
                                 'history_previous_custody_unresolved')

    def test_create_client_timeout_inspects_same_name_without_creating_again(self):
        self.setup_monitor(); self.engine.create_timeout = True; self.tick()
        self.assertEqual(self.state['native_history']['phase'], 'CREATE_INTENT')
        self.tick()
        self.assertEqual((self.count('create'),self.count('start')), (1,1))
        self.assertEqual(self.state['native_history']['container_id'], CID)

    def test_unknown_start_with_created_object_does_not_repeat_start(self):
        self.setup_monitor(); self.engine.start_timeout = True
        self.tick(); self.tick(); self.tick()
        self.assertEqual((self.count('create'),self.count('start')), (1,1))
        self.assertEqual(self.state['native_history']['phase'], 'START_INTENT')
        self.assertEqual(self.state['native_history']['observation'], 'INSPECT_ORIGINAL_NO_RESTART')

    def test_only_environment_order_may_differ_not_duplicates_or_keys_or_values(self):
        self.setup_monitor();self.tick();value=deepcopy(self.engine.created)
        expected=H.expected_descriptor(self.engine.contract,self.engine.parent,
                                       self.engine.request,IMAGE)
        value['Config']['Env'].reverse()
        changes=H.verify_container(value,expected,H.child_name(self.engine.request),IMAGE)
        self.assertTrue(any(c['path']=='/Config/Env'for c in changes))
        env=deepcopy(value['Config']['Env'])
        for bad in (env+['QF_RAM_SIGNER_FD=9'],env+[env[0]],env[1:],
                    [x+'-changed'if x.startswith('PATH=')else x for x in env]):
            with self.subTest(env=bad):
                value['Config']['Env']=bad
                with self.assertRaises(ValueError):
                    H.verify_container(value,expected,H.child_name(self.engine.request),IMAGE)

    def test_unknown_full_descriptor_field_is_rejected_before_start(self):
        self.setup_monitor(); self.engine.corrupt = True; self.tick()
        self.assertEqual(self.count('start'),0)
        self.assertEqual(self.state['native_history']['reason'], 'history_full_container_descriptor_changed')

    def test_only_observed_started_false_to_null_oom_field_is_permitted(self):
        self.setup_monitor();self.engine.contract['HostConfig']['OomKillDisable']=False
        self.tick()
        original=self.engine.created
        expected=H.expected_descriptor(self.engine.contract,self.monitor.parent,
            self.engine.request,IMAGE)
        original['HostConfig']['OomKillDisable']=None
        original['State'].update(Status='running',Running=True,StartedAt='2026-11-19T03:00:00Z')
        changes=H.verify_container(original,expected,H.child_name(self.engine.request),IMAGE)
        self.assertEqual(len(changes),1)
        original['HostConfig']['OomKillDisable']=True
        with self.assertRaisesRegex(ValueError,'history_full_container_descriptor_changed'):
            H.verify_container(original,expected,H.child_name(self.engine.request),IMAGE)
        original['HostConfig']['OomKillDisable']=None
        original['State'].update(Status='created',Running=False)
        with self.assertRaisesRegex(ValueError,'history_full_container_descriptor_changed'):
            H.verify_container(original,expected,H.child_name(self.engine.request),IMAGE)

    def test_only_started_network_none_empty_dns_default_normalization_is_permitted(self):
        self.setup_monitor();self.tick();original=deepcopy(self.engine.created)
        expected=H.expected_descriptor(self.engine.contract,self.monitor.parent,
            self.engine.request,IMAGE)
        original['HostConfig']['Dns']=[]
        original['State'].update(Status='exited',Running=False,
            StartedAt='2026-11-19T03:00:00Z')
        changes=H.verify_container(original,expected,H.child_name(self.engine.request),IMAGE)
        self.assertIn({'path':'/HostConfig/Dns','change':'EMPTY_DEFAULT_NULL_LIST_AFTER_START'},changes)

        reverse=deepcopy(original);reverse_expected=deepcopy(expected)
        reverse_expected['HostConfig']['Dns']=[];reverse['HostConfig']['Dns']=None
        H.verify_container(reverse,reverse_expected,H.child_name(self.engine.request),IMAGE)

        cases=[]
        bad=deepcopy(original);bad['HostConfig']['Dns']=['9.9.9.9'];cases.append(bad)
        bad=deepcopy(original);bad['HostConfig']['NetworkMode']='bridge';cases.append(bad)
        bad=deepcopy(original);bad['State'].update(Status='created',Running=False,StartedAt='0001-01-01T00:00:00Z');cases.append(bad)
        bad=deepcopy(original);bad['HostConfig']['PidsLimit']=129;cases.append(bad)
        for bad in cases:
            with self.subTest(state=bad['State'],host=bad['HostConfig']):
                with self.assertRaises(ValueError):
                    H.verify_container(bad,expected,H.child_name(self.engine.request),IMAGE)

    def test_large_slot_directory_read_is_by_original_index_and_slow_slots_rotate(self):
        request,parent,contract=fixture()
        pending=[]
        clock=[0.]
        def call(args,*,timeout):
            if args[6]==H.READ_CODE:value={'history_slots':[1,2,3,4]}
            elif args[6]==H.READ_SLOT_CODE:
                pending.append(int(args[7]));clock[0]+=11;value=None
            else:self.fail('only read-only observations expected')
            return subprocess.CompletedProcess(args,0,json.dumps(value).encode(),b'')
        monitor=H.Monitor(parent=parent,contract=contract,image=IMAGE,call=call,
                          inspect=None,state={},persist=lambda value:None)
        with patch.object(H.time,'monotonic',side_effect=lambda:clock[0]):
            for _ in range(5):monitor.tick()
        self.assertEqual(pending,[1,2,3,4,1])

    def test_equivalent_public_budget_json_does_not_strand_an_admitted_child(self):
        self.setup_monitor()
        projection=json.loads(H.slot_policy(self.engine.contract,3))
        self.monitor.parent['Config']['Env'].append('QF_RESEARCH_HISTORY_SLOTS='+json.dumps(projection,indent=2))
        self.tick()
        self.assertEqual((self.count('create'),self.count('start')),(1,1))

    def test_host_and_guest_reject_same_invalid_slot_environment_before_create(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))
        import throughput
        for raw in ('0','02','２','false','{"maximum":true}'):
            with self.subTest(raw=raw),patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':raw}):
                with self.assertRaises(ValueError):throughput.history_policy()
                self.setup_monitor()
                self.monitor.parent['Config']['Env'].append('QF_RESEARCH_HISTORY_SLOTS='+raw)
                self.tick()
                self.assertEqual(self.count('create'),0)

    def test_duplicate_slot_budget_rejected_by_guest_and_host_before_creation(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core/producer'))
        import throughput
        for field in ('maximum','nano_cpus','memory_bytes'):
            self.setup_monitor()
            projection=H.slot_policy(self.engine.contract,3)
            for first in (0,json.loads(projection)[field]):
                with self.subTest(field=field,first=first):
                    self.setup_monitor()
                    raw='{"'+field+'":'+str(first)+','+projection[1:]
                    with patch.dict(throughput.os.environ,{'QF_RESEARCH_HISTORY_SLOTS':raw}):
                        with self.assertRaisesRegex(ValueError,'duplicate'):throughput.history_policy()
                    self.monitor.parent['Config']['Env'].append('QF_RESEARCH_HISTORY_SLOTS='+raw)
                    self.tick()
                    self.assertEqual((self.count('create'),self.count('start')),(0,0))
                    self.assertEqual(self.state['native_history']['reason'],'history_duplicate_slot_field')

    def test_observed_child_cost_must_equal_original_frozen_descriptor(self):
        self.setup_monitor()
        projection=H.slot_policy(self.engine.contract,3)
        self.monitor.parent['Config']['Env'].append('QF_RESEARCH_HISTORY_SLOTS='+projection)
        self.engine.contract['HostConfig']['Memory']+=1024**2
        self.tick()
        self.assertEqual(self.count('create'),0)
        self.assertEqual(self.state['native_history']['reason'],'history_slot_resources_differ_from_descriptor')

    def setup_plan_memory(self):
        request, parent, contract = fixture()
        contract['HostConfig']['MemorySwap'] = 8 * 1024**3
        parent['Config']['Env'].append('QF_RESEARCH_HISTORY_SLOTS='+H.slot_policy(contract, 3))
        memory = 2 * 1024**3
        scope = dict(experiment_id=request['experiment_id'], plan_sha256='7'*64, memory_bytes=memory)
        self.engine = Engine(request, parent, contract)
        self.engine.plan_memory_proof = dict(request_sha256=request['request']['sha256'],
            running_record_id=request['running_record_id'], plan_sha256=scope['plan_sha256'],
            memory_bytes=memory, nano_cpus=2_000_000_000, budget_slots=1, capacity=1,
            active=0, additional=1, ok=True)
        self.state = {}
        self.descriptor = dict(contract, plan_memory=scope)
        self.restart_plan_memory()

    def restart_plan_memory(self):
        self.monitor = H.Monitor(parent=self.engine.parent, contract=self.descriptor, image=IMAGE,
            call=self.engine.call, inspect=self.engine.inspect, state=self.state, persist=lambda state:None)

    def test_plan_memory_recovers_the_same_child_after_an_unknown_create(self):
        self.setup_plan_memory()
        self.engine.create_timeout = True
        self.tick()
        self.assertEqual((self.count('create'), self.count('start')), (1, 0))
        self.assertEqual(self.state['native_history']['phase'], 'CREATE_INTENT')
        self.restart_plan_memory()
        self.tick()
        self.assertEqual((self.count('create'), self.count('start')), (1, 1))
        self.assertEqual(self.engine.created['HostConfig']['Memory'], 2 * 1024**3)
        self.assertEqual(self.engine.created['HostConfig']['MemorySwap'], 4 * 1024**3)
        self.engine.created['State'].update(Status='exited', Running=False)
        self.tick()
        self.assertEqual(self.state['native_history']['phase'], 'EXITED_PUBLISHED')
        self.assertEqual(self.engine.request['host_exit']['container_id'], CID)

    def test_plan_memory_rejects_changed_inputs_and_other_live_peers(self):
        for changed in ({'plan_sha256':'8'*64}, {'request_sha256':'9'*64}, {'running_record_id':'9'*64},
                        {'nano_cpus':1_000_000_000}, {'memory_bytes':3*1024**3},
                        {'active':1}, {'budget_slots':2}, {'capacity':True}):
            with self.subTest(changed=changed):
                self.setup_plan_memory()
                self.engine.plan_memory_proof.update(changed)
                self.tick()
                self.assertEqual(self.count('create'), 0)
                self.assertNotIn('phase', self.state['native_history'])

    def test_plan_memory_keeps_the_default_for_other_plans_and_full_budget(self):
        for selected in (False, True):
            with self.subTest(selected=selected):
                self.setup_plan_memory()
                if selected:
                    self.engine.plan_memory_proof['memory_bytes'] = 4 * 1024**3
                else:
                    self.descriptor['plan_memory']['experiment_id'] = 'different_plan'
                self.tick()
                args, = [row for row in self.engine.calls if row[0] == 'create']
                self.assertEqual(args[args.index('--memory')+1], str(4 * 1024**3))
                self.assertNotIn('--memory-swap', args)
                if not selected:
                    self.assertFalse(any(row[0] == 'exec' and row[6] == H.READ_PLAN_MEMORY_CODE
                                         for row in self.engine.calls))

    def test_plan_memory_does_not_treat_available_slots_as_claims(self):
        self.setup_plan_memory()
        self.engine.plan_memory_proof.update(budget_slots=2, capacity=2, additional=2)
        self.tick()
        self.assertEqual((self.count('create'), self.count('start')), (1, 1))
        self.engine.created['State'].update(Status='exited', Running=False)
        self.tick()
        count = self.count('exec')
        self.tick()
        self.assertEqual(self.count('exec'), count+1)
        self.assertEqual(self.state['native_history']['phase'], 'EXITED_PUBLISHED')

    def test_two_original_custodies_recover_after_interrupted_first_create(self):
        first,parent,contract=fixture()
        second=dict(first,experiment_id='second',running_record_id='2'*64,
                    registration_record_id='3'*64,recipe_key='4'*64,
                    request=dict(path=H.ROOT+'/records/second/native_history/REQUEST.json',bytes=1024,sha256='5'*64))
        engines=[Engine(first,parent,contract),Engine(second,parent,contract)]
        ids=['a'*64,'b'*64];engines[0].create_timeout=True
        names=[H.child_name(engine.request) for engine in engines]
        def call(args,*,timeout):
            if args[0]=='exec' and args[6]==H.READ_CODE:
                return subprocess.CompletedProcess(args,0,json.dumps([e.request for e in engines]).encode(),b'')
            if args[0]=='exec':i=[e.request['request']['sha256'] for e in engines].index(args[7])
            elif args[0]=='create':i=names.index(args[args.index('--name')+1])
            else:i=ids.index(args[1])
            with patch(__name__+'.CID',ids[i]):return engines[i].call(args,timeout=timeout)
        def inspect(identity):
            i=ids.index(identity) if identity in ids else names.index(identity)
            with patch(__name__+'.CID',ids[i]):return engines[i].inspect(identity)
        state={}
        def restart():return H.Monitor(parent=parent,contract=contract,image=IMAGE,call=call,
            inspect=inspect,state=state,persist=lambda current:None)
        restart().tick()
        self.assertEqual([state[k]['phase'] for k in ('native_history','native_history_2')],['CREATE_INTENT','START_REQUESTED'])
        restart().tick()
        for e in engines:e.created['State'].update(Status='exited',Running=False,ExitCode=0)
        restart().tick()
        for i,key in enumerate(('native_history','native_history_2')):
            self.assertEqual((state[key]['container_id'],state[key]['phase']),(ids[i],'EXITED_PUBLISHED'))
            self.assertEqual([c[0] for c in engines[i].calls].count('create'),1)
            self.assertEqual([c[0] for c in engines[i].calls].count('start'),1)
            self.assertEqual(engines[i].request['host_exit']['request_sha256'],engines[i].request['request']['sha256'])

    def test_fixed_arguments_exclude_signer_and_keep_original_lock_mount(self):
        request, parent, contract = fixture()
        args = H.create_arguments(parent, request, IMAGE)
        self.assertNotIn('QF_RAM_SIGNER_FD=9', args)
        self.assertNotIn('--privileged',args)
        self.assertIn('none',args)
        mounts = H.child_mounts(parent, request)
        state = next(r for r in mounts if r['Target'] == H.ROOT+'/state')
        original = next(r for r in parent['HostConfig']['Mounts'] if r['Target'] == H.ROOT+'/state')
        self.assertEqual((state['Source'],state['VolumeOptions']),
                         (original['Source'],original['VolumeOptions']))
        self.assertTrue(state['ReadOnly'])
        self.assertEqual(sum(not r.get('ReadOnly',False) for r in mounts),1)

    def test_create_preserves_parent_volume_nocopy_for_every_child_mount(self):
        request, parent, _ = fixture()
        for mount in parent['HostConfig']['Mounts']:
            mount['VolumeOptions']['NoCopy'] = True
        parent['HostConfig']['Mounts'].append(
            dict(Type='volume', Source=H.FREQAI_DEPS_VOLUME, Target=H.FREQAI_DEPS_TARGET,
                 ReadOnly=True, VolumeOptions={'NoCopy': True}))
        args = H.create_arguments(parent, request, IMAGE)
        mounts = [args[i + 1].split(',') for i, arg in enumerate(args) if arg == '--mount']
        self.assertEqual(len(mounts), 7)
        self.assertTrue(all('volume-nocopy' in options for options in mounts))
        self.assertEqual(sum('readonly' not in options for options in mounts), 1)
        writable = next(options for options in mounts if 'readonly' not in options)
        self.assertIn('volume-subpath=runtime/records/registered_rule/native_history', writable)

    def test_pointer_path_and_environment_duplicates_are_rejected(self):
        request, parent, contract = fixture()
        request['request']['path'] = '/root/.ssh/authorized_keys'
        with self.assertRaisesRegex(ValueError,'history_request_pin'):
            H.pointer(request,'e'*64)
        with self.assertRaisesRegex(ValueError,'history_duplicate_environment'):
            H.environment(['QF_X=1','QF_X=2'])

    def test_actual_public_config_root_volume_does_not_require_a_subpath(self):
        request,parent,contract=fixture()
        config=next(row for row in parent['HostConfig']['Mounts'] if row['Target']==H.ROOT+'/config')
        config.pop('VolumeOptions')
        args=H.create_arguments(parent,request,IMAGE)
        mounts=[args[i+1]for i,part in enumerate(args[:-1])if part=='--mount']
        actual=next(value for value in mounts if 'dst='+H.ROOT+'/config' in value)
        self.assertNotIn('volume-subpath',actual)
        self.assertTrue(actual.endswith(',readonly'))

    def test_freqai_inherits_only_the_fixed_parent_readonly_dependencies(self):
        request,parent,contract=fixture()
        deps=dict(Type='volume',Source=H.FREQAI_DEPS_VOLUME,Target=H.FREQAI_DEPS_TARGET,ReadOnly=True)
        parent['HostConfig']['Mounts'].append(deps)
        mounts=H.child_mounts(parent,request)
        self.assertIn(deps,mounts)
        self.assertEqual(sum(not r.get('ReadOnly',False) for r in mounts),1)
        args=H.create_arguments(parent,request,IMAGE)
        self.assertIn('type=volume,src='+H.FREQAI_DEPS_VOLUME+',dst=/deps,readonly',args)
        self.assertNotIn('QF_RAM_SIGNER_FD=9',args)
        engine=Engine(request,parent,contract);engine.call(args,timeout=30)
        expected=H.expected_descriptor(contract,parent,request,IMAGE)
        H.verify_container(engine.created,expected,H.child_name(request),IMAGE)
        actual=next(r for r in engine.created['Mounts']if r['Destination']=='/deps')
        actual['RW']=True
        with self.assertRaisesRegex(ValueError,'actual_mounts_changed'):
            H.verify_container(engine.created,expected,H.child_name(request),IMAGE)
        for change in ({'ReadOnly':False},{'Source':'other-deps'},
                       {'Type':'bind'},{'VolumeOptions':{'Subpath':'other'}},
                       {'BindOptions':{'Propagation':'rshared'}}):
            with self.subTest(change=change):
                parent['HostConfig']['Mounts'][-1]=dict(deps,**change)
                with self.assertRaisesRegex(ValueError,'parent_freqai_dependencies'):
                    H.create_arguments(parent,request,IMAGE)
        self.assertLess(H.PYTHON_BOOTSTRAP.index('/freqtrade'),H.PYTHON_BOOTSTRAP.index('/deps'))
        self.assertLess(H.PYTHON_BOOTSTRAP.index('/home/ftuser/.local'),H.PYTHON_BOOTSTRAP.index('/deps'))


class HostBackendScope(unittest.TestCase):
    def test_model_backend_stays_ready_without_fixed_dependencies(self):
        from tests.test_freqai_historical_run import NativeRegistered
        from producer import freqai_research as F, freqai_historical_run as N
        case=NativeRegistered('test_rule_backend_uses_same_journal_without_a_model_or_economic_promotion')
        case.setUp();self.addCleanup(case.doCleanups)
        case.register('pending_model')
        journal=case.root/'records/qfthin_research.jsonl';before=journal.read_bytes()
        with patch.object(N,'_host_mode',return_value=True), patch.object(N,'FREQAI_DEPS',case.base/'missing-deps'):
            notes=[]
            self.assertIsNone(F.next_registered_evaluation(case.root,observations=notes))
            self.assertEqual(notes[0]['state'],'WAIT_NATIVE_HOST_FREQAI_DEPS')
            result=F.run_registered_batch(case.root,['pending_model'])
        self.assertEqual(result['experiments'][0]['state'],'WAIT_NATIVE_HOST_FREQAI_DEPS')
        self.assertEqual(journal.read_bytes(),before)


if __name__ == '__main__': unittest.main()
