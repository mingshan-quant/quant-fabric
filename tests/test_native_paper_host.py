"""Original Host monitor; injected Docker outcomes and a separately runnable offline mount test."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib,io,json,os
from pathlib import Path
import subprocess,sys,tarfile,tempfile,unittest,uuid
from unittest.mock import patch

from producer import macos_resident_host as host, native_paper_host as paper


def fixture_state():
    parent=dict(Id='1'*64,HostConfig=dict(Mounts=[
        paper.volume('qf-application',paper.ROOT),paper.volume('qf-paper','/papers'),
        *(paper.volume('qf-data',paper.ROOT+'/'+area,'runtime/'+area,False) for area in ('state','freeze'))]))
    spec=dict(code_volume='qf-test-code',code_sha256='a'*64,policy_volume='qf-policy',policy_sha256='b'*64,source_commit='c'*40)
    view=dict(selection_id='d'*64,package_id='research-01-forward-'+'f'*32,checkpoint_id='f'*64,
        prepared_sha256='e'*64,package_sha256='2'*64,origin_trial_record_id='a'*64,
        expires_at=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat())
    return parent,spec,view


class Engine:
    def __init__(self,parent,spec,view,cid=None):
        self.parent,self.spec,self.view=parent,spec,view
        self.cid=cid or '8'*64
        self.image=host.IMAGE
        self.calls=[];self.ids=[];self.last_object=None;self.count=0;self.lose=None
        self.terminal=None
        self.retirement=None
    def call(self,args,timeout=20):
        self.calls.append(list(args))
        op=args[0];result=''
        if op=='exec':
            result=json.dumps({'development_disabled':True} if args[-2:]==['','development'] else
                              self.retirement if args[2]=='0:0' else
                              self.terminal if args[-4]==paper.PAPERS else self.view)
        elif op=='ps':result='\n'.join(self.ids)
        elif op=='image':result='{"Env":["PATH=/bin"]}'
        elif op=='run':result='"PAPER_INPUTS_AND_DIRECTORY_VERIFIED"'
        elif op=='create':
            self.count+=1;cid=self.cid;self.ids=[cid];result=cid
            opts=lambda k:[args[i+1] for i,v in enumerate(args) if v==k]
            mounts=[]
            for raw in opts('--mount'):
                fields=dict(p.split('=',1) for p in raw.split(',') if '=' in p)
                m=dict(Type='volume',Source=fields['src'],Target=fields['dst'],VolumeOptions={'NoCopy':True})
                if 'volume-subpath' in fields:m['VolumeOptions']['Subpath']=fields['volume-subpath']
                if 'readonly' in raw.split(','):m['ReadOnly']=True
                mounts.append(m)
            self.last_object=dict(Id=cid,Image=self.image,Name='/'+opts('--name')[0],Config=dict(Image=self.image,User='0:0',WorkingDir=paper.CODE,
                Entrypoint=[paper.PYTHON],Cmd=args[args.index(self.image)+1:],Env=['PATH=/bin',*opts('--env')],
                Labels=dict(x.split('=',1) for x in opts('--label'))),
                HostConfig=dict(NetworkMode=paper.NETWORK,ReadonlyRootfs=True,Privileged=False,CapDrop=['ALL'],CapAdd=['CAP_'+c for c in opts('--cap-add')],
                    SecurityOpt=['no-new-privileges'],Memory=1024**3,MemorySwap=1024**3,NanoCpus=10**9,PidsLimit=128,
                    AutoRemove=False,RestartPolicy=dict(Name='no',MaximumRetryCount=0),IpcMode='private',Runtime='runc',Mounts=mounts,
                    Tmpfs={'/tmp':'rw,nosuid,nodev,size=128m'}),Mounts=[dict(Type='volume',Destination=m['Target'],Name=m['Source'],
                    RW=not m.get('ReadOnly',False)) for m in mounts],State=dict(Status='created',Running=False,StartedAt='0001-01-01T00:00:00Z'))
        elif op=='start':
            self.last_object['State']=dict(Status='running',Running=True,StartedAt='2026-01-01T10:00:00Z')
        elif op=='stop':
            self.last_object['State'].update(Status='exited', Running=False, ExitCode=0)
        else:raise AssertionError(args)
        if op==self.lose:
            self.lose=None
            raise subprocess.TimeoutExpired(op,timeout)
        return subprocess.CompletedProcess(args,0,result.encode(),b'')
    def inspect(self,_):
        return deepcopy(self.last_object)


class HostPaper(unittest.TestCase):
    def setUp(self):
        self.parent,self.spec,self.view=fixture_state()
        self.engine=Engine(self.parent,self.spec,self.view);self.state={'native_history':{'phase':'old-four-arms'}}
        self.saved=[]
        self.module=Path(paper.__file__).read_bytes()
        self.mon=paper.Monitor(config=self.spec,forward_sha='a'*64,parent=self.parent,image=host.IMAGE,
            call=self.engine.call,inspect=self.engine.inspect,state=self.state,persist=lambda s:self.saved.append(deepcopy(s)),module_bytes=self.module)
    def tick(self):
        self.mon.next_read=0;self.mon.tick()
    def test_absence_expiry_foreign_and_descriptor_mismatch_preserve_parent(self):
        self.engine.view=None;self.tick()
        self.engine.view=dict(self.view,expires_at='2001-01-01T00:00:00Z');self.tick()
        self.engine.view=self.view;self.engine.ids=['6'*64];self.tick()
        self.assertEqual(self.engine.count,0)
        self.assertEqual(self.state['native_paper']['reason'],'paper_exact_name_without_host_intent')
        self.assertEqual(self.state['native_history'],{'phase':'old-four-arms'})
        self.assertNotIn('start',[r[0] for r in self.engine.calls])
    def test_ft11_needs_its_own_readonly_parent_volume_and_scoped_runner(self):
        self.engine.image=paper.PAPER_FT11_IMAGE
        self.engine.view=dict(self.view,paper_engine='2026.11')
        self.mon.image=self.engine.image
        self.tick()
        self.assertEqual(self.state['native_paper']['reason'],'paper_parent_experiment_mount')
        self.assertEqual(self.engine.count,0)
        mounts=self.parent['HostConfig']['Mounts']
        for unsafe in (paper.volume('qf-paper','/paper-trials'),
                       paper.volume('qf-trials','/paper-trials',ro=False),
                       paper.volume('qf-trials','/paper-trials','subpath')):
            mounts.append(unsafe)
            with self.assertRaisesRegex(ValueError,'paper_parent_experiment_mount'):
                paper.Monitor(config=self.spec,forward_sha='a'*64,parent=self.parent,image=self.engine.image,
                    call=self.engine.call,inspect=self.engine.inspect,state=self.state,
                    persist=lambda s:self.saved.append(deepcopy(s)),module_bytes=self.module)
            mounts.pop()
        mounts.append(paper.volume('qf-trials','/paper-trials'))
        self.mon=paper.Monitor(config=self.spec,forward_sha='a'*64,parent=self.parent,image=self.engine.image,
            call=self.engine.call,inspect=self.engine.inspect,state=self.state,
            persist=lambda s:self.saved.append(deepcopy(s)),module_bytes=self.module)
        self.tick(); self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'RUNNING')
        self.assertEqual(self.mon.paper_trials,'qf-trials')
        output, = (m for m in self.engine.last_object['Mounts'] if m['RW'])
        self.assertEqual((output['Name'],output['Destination']),
                         ('qf-trials',paper.PAPER_TRIALS+'/'+self.view['package_sha256']))
        self.assertTrue(all(m['Name']!='qf-paper' for m in self.engine.last_object['Mounts']))

    def test_development_custody_mounts_immutable_graph_and_only_its_own_book(self):
        pin = '9'*64
        self.engine.image = paper.PAPER_FT11_IMAGE
        self.engine.view = dict(self.view, paper_engine='2026.11', development=True, checkpoint_id=pin,
            prepared_sha256=pin, selection_id=pin, package_id='research-01-dev-'+pin)
        self.parent['HostConfig']['Mounts'].append(paper.volume('qf-trials','/paper-trials'))
        self.mon = paper.Monitor(config=self.spec,forward_sha='a'*64,parent=self.parent,image=self.engine.image,
            call=self.engine.call,inspect=self.engine.inspect,state=self.state,
            persist=lambda s:self.saved.append(deepcopy(s)),module_bytes=self.module)
        self.tick()
        self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'RUNNING')
        obj = self.engine.last_object
        rows = {m['Target']:m for m in obj['HostConfig']['Mounts']}
        original = rows['/input/freeze/development']
        self.assertTrue(original['ReadOnly'])
        self.assertEqual(original['VolumeOptions']['Subpath'],'runtime/freeze/development')
        self.assertNotIn('/tariff',rows)
        self.assertIn('--development',obj['Config']['Cmd'])
        self.assertIn('/input/freeze/development/'+pin+'.json',obj['Config']['Cmd'])
        self.assertEqual([m['Destination'] for m in obj['Mounts'] if m['RW']],
                         [paper.PAPER_TRIALS+'/'+self.view['package_sha256']])
        with self.assertRaisesRegex(ValueError,'paper_development_view_changed'):
            self.mon.child_contract(dict(self.engine.view,prepared_sha256='3'*64))

    def test_generated_return_mounts_only_the_pinned_replay_and_package(self):
        pin = '1'*64
        self.engine.image = paper.PAPER_FT11_IMAGE
        self.engine.view = dict(self.view,paper_engine='2026.11',generated_return_replay_sha256=pin)
        self.parent['HostConfig']['Mounts'].append(paper.volume('qf-trials','/paper-trials'))
        self.mon = paper.Monitor(config=self.spec,forward_sha='a'*64,parent=self.parent,image=self.engine.image,
            call=self.engine.call,inspect=self.engine.inspect,state=self.state,
            persist=lambda s:self.saved.append(deepcopy(s)),module_bytes=self.module)
        self.tick()
        self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'RUNNING')
        desc = self.engine.last_object
        mounts = {m['Target']:m for m in desc['HostConfig']['Mounts']}
        replay = '/input/generated-return-replay.json'
        for path, member in ((replay,'generated_return_inputs/'+pin+'.json'),
                             ('/input/prepared','return-'+self.view['checkpoint_id'])):
            self.assertTrue(mounts[path]['ReadOnly'])
            self.assertEqual(mounts[path]['VolumeOptions']['Subpath'],'runtime/freeze/forward/'+member)
        self.assertEqual(desc['Config']['Cmd'][-2:],['--generated-return-replay',replay])

    def test_lost_create_and_start_recover_same_cid_and_known_failure_restarts_same(self):
        self.engine.lose='create';self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'CREATE_INTENT')
        self.engine.lose='start';self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'START_INTENT')
        self.tick();self.assertEqual(self.state['native_paper']['phase'],'RUNNING')
        tested=len(self.engine.calls);self.mon.tick();self.assertEqual(len(self.engine.calls),tested)
        self.engine.last_object['State'].update(Status='exited',Running=False,ExitCode=23)
        self.tick();self.tick()
        self.assertEqual(self.engine.count,1)
        self.assertEqual([cmd[1] for cmd in self.engine.calls if cmd[0]=='start'],['8'*64]*2)
        self.engine.last_object['HostConfig']['Mounts'][-1]['VolumeOptions']['Subpath']=''
        self.tick();self.assertEqual(self.state['native_paper']['reason'],'paper_child_mount_options')
        self.engine.ids=[];self.tick();self.assertEqual(self.state['native_paper']['reason'],'paper_original_container_missing')
        self.assertEqual(self.engine.count,1)
    def test_definite_daemon_rejection_retries_one_original_and_timeout_does_not(self):
        original=self.mon.call
        def refuse(args,timeout=20):
            if args[0]!='start':
                return original(args,timeout=timeout)
            self.engine.calls.append(args)
            self.engine.last_object['State'].update(Error='OCI runtime refused this start',ExitCode=127,Pid=0)
            return subprocess.CompletedProcess(args,1,b'',b'refused')
        self.mon.call=refuse
        for _ in range(10):
            self.tick()
        state=self.state['native_paper']
        self.assertEqual(state['phase'],'START_REJECTED')
        self.assertEqual(state['reason'],'paper_same_container_restart_budget')
        self.assertEqual(self.engine.count,1)
        self.assertEqual([r[1] for r in self.engine.calls if r[0]=='start'],['8'*64]*4)

        self.setUp()
        original=self.mon.call
        def before_daemon(args,timeout=20):
            if args[0]!='start':
                return original(args,timeout=timeout)
            self.engine.calls.append(args)
            raise subprocess.TimeoutExpired(args,timeout)
        self.mon.call=before_daemon
        self.tick();self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'START_INTENT')
        with patch.object(paper,'datetime',wraps=datetime) as clock:
            clock.now.return_value=datetime.fromisoformat(self.view['expires_at'])+timedelta(seconds=1)
            self.tick();self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'HOLD_UNKNOWN_START')
        self.assertEqual([r[1] for r in self.engine.calls if r[0]=='start'],['8'*64])

    def test_orderly_restart_preserves_failure_budget_and_verified_expiry_allows_next_pin(self):
        self.tick();self.tick()
        for _ in range(5):
            self.engine.last_object['State'].update(Status='exited',Running=False,ExitCode=0)
            self.tick();self.tick()
            self.assertEqual(self.state['native_paper']['start_attempts'],1)
        self.engine.last_object['State'].update(Status='exited',Running=False,ExitCode=0)
        self.engine.terminal=dict(state='EXPIRED_FLAT')
        with patch.object(paper,'datetime',wraps=datetime) as clock:
            clock.now.return_value=datetime.fromisoformat(self.view['expires_at'])+timedelta(seconds=1)
            self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'FINISHED')
        self.assertEqual(self.state['native_paper']['observation'],'ORIGINAL_EXPIRED_FLAT_PROOF')
        self.mon.forward='f'*64
        self.mon.config_sha='f'*64
        self.engine.view=dict(self.view,selection_id='e'*64,package_sha256='3'*64)
        self.engine.ids=[]
        self.tick()
        self.assertEqual(self.engine.count,2)
        self.assertEqual(self.state['native_paper']['view'],self.engine.view)

    def test_expired_unknown_paper_retires_only_same_custody_preserves_original_uncertainty(self):
        self.tick()
        self.tick()
        cid = self.state['native_paper']['container_id']
        later = datetime.fromisoformat(self.view['expires_at'])+timedelta(seconds=1)
        proof = dict(state='EXPIRED_EMPTY_ORIGINAL_UNKNOWN', package_sha256=self.view['package_sha256'],
                     prepared_sha256=self.view['prepared_sha256'], valid_until=(later+timedelta(seconds=14)).isoformat(),
                     snapshot_sha256='1'*64, unresolved_sha256='2'*64, unresolved_count=1)
        with patch.object(paper,'datetime',wraps=datetime) as clock:
            clock.now.return_value=later
            self.tick()
            self.engine.retirement=dict(proof, package_sha256='3'*64)
            self.tick()
            self.assertEqual(self.state['native_paper']['reason'],'paper_retirement_probe_identity')
            self.engine.retirement=dict(proof, valid_until=(later-timedelta(seconds=1)).isoformat())
            self.tick()
            self.assertEqual(self.state['native_paper']['reason'],'paper_retirement_probe_expired')
            self.assertEqual(self.state['native_paper']['phase'],'RUNNING')
            self.assertNotIn('stop',[cmd[0] for cmd in self.engine.calls])
            self.engine.retirement=proof
            self.engine.lose='stop'
            self.tick()
            self.assertEqual(self.state['native_paper']['phase'],'RETIRE_UNRESOLVED_INTENT')
            self.tick()
            saved=self.state['native_paper']
        self.assertEqual(saved['phase'],'FINISHED')
        self.assertEqual(saved['retirement'],proof)
        self.assertNotIn('terminal',saved)
        self.assertEqual(saved['observation'],'ORIGINAL_EXPIRED_UNRESOLVED_RETAINED')
        self.assertEqual([cmd for cmd in self.engine.calls if cmd[0]=='stop'],[['stop','--time','45',cid]])
        self.assertEqual([cmd[1] for cmd in self.engine.calls if cmd[0]=='start'],[cid])
        self.assertEqual(self.state['native_history'],{'phase':'old-four-arms'})

    def test_retirement_checks_deadline_after_fsync_and_prefers_real_flat_proof(self):
        self.tick()
        self.tick()
        later = datetime.fromisoformat(self.view['expires_at'])+timedelta(seconds=1)
        deadline = later+timedelta(seconds=14)
        self.engine.retirement = dict(state='EXPIRED_EMPTY_ORIGINAL_UNKNOWN',
            package_sha256=self.view['package_sha256'],prepared_sha256=self.view['prepared_sha256'],
            valid_until=deadline.isoformat(),unresolved_count=1)
        with patch.object(paper,'datetime',wraps=datetime) as clock:
            clock.now.return_value=later
            persist=self.mon.persist
            def slow_fsync(state):
                persist(state)
                if state['native_paper']['phase']=='RETIRE_UNRESOLVED_INTENT':
                    clock.now.return_value=deadline
            self.mon.persist=slow_fsync
            self.tick()
            self.assertEqual(self.state['native_paper']['phase'],'RETIRE_UNRESOLVED_INTENT')
            self.assertNotIn('stop',[cmd[0] for cmd in self.engine.calls])
            self.assertTrue(self.engine.last_object['State']['Running'])
            # The original custody can settle and exit on its own during this wait.
            self.engine.terminal = dict(state='EXPIRED_FLAT')
            self.engine.last_object['State'].update(Status='exited',Running=False,ExitCode=0)
            self.tick()
            self.assertEqual(self.state['native_paper']['observation'],'ORIGINAL_EXPIRED_FLAT_PROOF')
            self.assertEqual(self.state['native_paper']['terminal'],self.engine.terminal)
            self.assertNotIn('stop',[cmd[0] for cmd in self.engine.calls])

    def test_exact_created_container_expiring_before_first_start(self):
        self.engine.lose='create';self.tick()
        before=self.state['native_paper']['view']['expires_at']
        later=datetime.fromisoformat(before)+timedelta(seconds=1)
        with patch.object(paper,'datetime',wraps=datetime) as clock:
            clock.now.return_value=later
            self.tick()
        self.assertEqual(self.state['native_paper']['observation'],'EXPIRED_BEFORE_FIRST_START')
        self.assertEqual(self.engine.count,1)
        self.assertNotIn('start',[r[0] for r in self.engine.calls])

    def test_exit_zero_reopens_same_registered_cid_once_after_expiry_without_flat_claim(self):
        self.tick();self.tick()
        cid=self.state['native_paper']['container_id']
        later=datetime.fromisoformat(self.view['expires_at'])+timedelta(seconds=1)
        with patch.object(paper,'datetime',wraps=datetime) as clock:
            clock.now.return_value=later
            self.engine.last_object['State'].update(Status='exited',Running=False,ExitCode=0)
            self.tick();self.tick()
            self.engine.last_object['State'].update(Status='exited',Running=False,ExitCode=0)
            self.tick();self.tick()
        self.assertEqual(self.state['native_paper']['phase'],'EXITED_ZERO_REVIEW')
        self.assertEqual(self.engine.count,1)
        self.assertEqual([r[1] for r in self.engine.calls if r[0]=='start'],[cid,cid])
    def test_no_durable_intent_means_no_create(self):
        with patch.object(self.mon,'persist',side_effect=OSError('isolated full disk')):
            self.tick()
        self.assertEqual(self.engine.count,0)
        self.assertEqual(self.state,{'native_history':{'phase':'old-four-arms'}})

    def test_rollover_retains_original_and_recovers_a_later_independent_paper(self):
        self.view['rollover'] = True
        self.tick()
        self.tick()
        old = self.engine
        old_deadline = datetime.fromisoformat(self.view['expires_at'])
        equal = dict(self.view, package_sha256='3'*64, package_id='research-01-forward-'+'4'*32, checkpoint_id='4'*64)
        following = dict(equal, expires_at=(old_deadline+timedelta(minutes=15)).isoformat())
        other = Engine(self.parent, self.spec, following, cid='9'*64)
        current = equal

        def dispatch(args, timeout=20):
            op = args[0]
            if op == 'exec' and args[8] == self.mon.reader:
                value = {self.view['checkpoint_id']: self.view, following['checkpoint_id']: following}.get(args[-1], current)
                return subprocess.CompletedProcess(args, 0, json.dumps(value).encode(), b'')
            target = other if any(other.cid in arg or following['package_sha256'] in arg for arg in args[1:]) else old
            return target.call(args, timeout)

        def inspect(cid):
            return (other if cid == other.cid else old).inspect(cid)

        self.mon.call = dispatch
        self.mon.inspect = inspect
        self.tick()
        self.assertEqual(other.count, 0)
        self.assertNotIn('native_paper_following', self.state)

        current = dict(following, origin_trial_record_id='6'*64)
        self.tick()
        self.assertEqual(other.count, 0)
        self.assertEqual(self.state['native_paper_following']['reason'], 'paper_following_registration_changed')

        current = following
        other.lose = 'create'
        self.tick()
        self.assertEqual(self.state['native_paper_following']['phase'], 'CREATE_INTENT')
        self.assertEqual(self.state['native_paper']['container_id'], old.cid)
        self.assertEqual(old.last_object['State']['Status'], 'running')

        # Reload the Host after losing the create result. The exact named
        # successor is recovered while the original keeps its own writable book.
        self.state = deepcopy(self.saved[-1])
        self.mon = paper.Monitor(config=self.spec, forward_sha='a'*64, parent=self.parent, image=host.IMAGE,
            call=dispatch, inspect=inspect, state=self.state, persist=lambda s:self.saved.append(deepcopy(s)),
            module_bytes=self.module)
        other.lose = 'start'
        self.tick()
        self.assertEqual(self.state['native_paper_following']['phase'], 'START_INTENT')
        self.assertTrue(other.last_object['State']['Running'])
        self.tick()
        self.assertEqual(self.state['native_paper']['phase'], 'RUNNING')
        self.assertEqual(self.state['native_paper_following']['phase'], 'RUNNING')
        self.assertEqual(self.state['native_paper_following']['container_id'], other.cid)
        self.assertEqual(old.count, 1)
        self.assertEqual(other.count, 1)
        for engine in (old, other):
            output, = (mount for mount in engine.last_object['Mounts'] if mount['RW'])
            self.assertEqual(output['Destination'], paper.PAPERS+'/'+engine.view['package_sha256'])

        # A third pointer must not displace either live paper or its
        # immutable preregistration. No stop is sent to make room.
        current = dict(following, package_sha256='5'*64, checkpoint_id='5'*64,
            expires_at=(old_deadline+timedelta(minutes=30)).isoformat())
        self.tick()
        self.assertFalse(any(c[0] == 'stop' for c in old.calls + other.calls))
        self.assertEqual(old.count, 1)
        self.assertEqual(other.count, 1)

        current = following
        old.last_object['State'].update(Status='exited', Running=False, ExitCode=0)
        old.terminal = dict(state='EXPIRED_FLAT')
        with patch.object(paper, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = old_deadline+timedelta(seconds=1)
            self.tick()
            self.assertEqual(self.state['native_paper']['phase'], 'FINISHED')
            self.assertEqual(self.state['native_paper']['terminal'], old.terminal)
            self.tick()
        self.assertNotIn('native_paper_following', self.state)
        self.assertEqual(self.state['native_paper']['view'], following)
        self.assertEqual(self.state['native_paper']['container_id'], other.cid)
        self.assertEqual([c[1] for c in other.calls if c[0] == 'start'], [other.cid])

    def test_development_book_recovers_without_writing_the_registered_book(self):
        self.parent['HostConfig']['Mounts'].append(paper.volume('qf-trials','/paper-trials'))
        primary = dict(self.view, paper_engine='2026.11', generated_return_replay_sha256='7'*64)
        pin = '5'*64
        development = dict(self.view, paper_engine='2026.11', development=True,
            selection_id=pin, prepared_sha256=pin, checkpoint_id=pin,
            package_id='research-01-dev-'+pin, package_sha256='6'*64)
        incumbent = Engine(self.parent,self.spec,primary)
        candidate = Engine(self.parent,self.spec,development,cid='9'*64)
        incumbent.image=candidate.image=paper.PAPER_FT11_IMAGE
        development_spec = dict(code_volume='qf-test-development-code',code_sha256='4'*64,
            policy_volume='qf-test-development-policy',policy_sha256='3'*64,source_commit='2'*40)
        current_development = None

        def dispatch(args, timeout=20):
            if args[0]=='exec' and args[8]==self.mon.reader:
                view=current_development if args[-2:]==['','development'] else primary
                return subprocess.CompletedProcess(args,0,json.dumps(view).encode(),b'')
            engine = candidate if any(candidate.cid in arg or development['package_sha256'] in arg
                                      for arg in args[1:]) else incumbent
            return engine.call(args,timeout)

        def inspect(cid):
            return (candidate if cid==candidate.cid else incumbent).inspect(cid)

        def monitor():
            return paper.Monitor(config=self.spec,forward_sha='a'*64,parent=self.parent,
                image=paper.PAPER_FT11_IMAGE,call=dispatch,inspect=inspect,state=self.state,
                persist=lambda s:self.saved.append(deepcopy(s)),module_bytes=self.module,development_spec=development_spec)

        self.mon=monitor()
        self.tick(); self.tick()
        before=deepcopy(self.state['native_paper'])
        self.assertEqual(before['observation'],'EXACT_CUSTODY_RUNNING')
        self.assertEqual(self.state['native_paper_development']['observation'],'WAIT_SELECTED_UNSIGNED_ORIGINAL')
        current_development=development
        candidate.lose='create'
        self.tick()
        self.assertEqual(self.state['native_paper_development']['phase'],'CREATE_INTENT')
        self.state=deepcopy(self.saved[-1])
        self.mon=monitor()
        self.tick(); self.tick()
        self.assertEqual(self.state['native_paper'],before)
        self.assertEqual(self.state['native_paper_development']['phase'],'RUNNING')
        self.assertEqual((incumbent.count,candidate.count),(1,1))
        self.assertFalse(any(call[0]=='stop' for call in incumbent.calls+candidate.calls))
        for engine in (incumbent,candidate):
            output, = (mount for mount in engine.last_object['Mounts'] if mount['RW'])
            self.assertEqual(output['Destination'],paper.PAPER_TRIALS+'/'+engine.view['package_sha256'])
        self.assertFalse(any(m['Destination']=='/tariff' for m in candidate.last_object['Mounts']))
        for engine, spec in ((incumbent,self.spec),(candidate,development_spec)):
            mounted = {m['Destination']:m['Name'] for m in engine.last_object['Mounts']}
            self.assertEqual(mounted[paper.CODE],spec['code_volume'])
            self.assertEqual(mounted['/input/policy.json'],spec['policy_volume'])
            self.assertEqual(engine.last_object['Config']['Labels']['com.quant-fabric.paper.code'],spec['code_sha256'])
            command=engine.last_object['Config']['Cmd']
            self.assertEqual(command[command.index('--paper-policy-sha256')+1],spec['policy_sha256'])
            self.assertEqual(command[command.index('--source-commit')+1],spec['source_commit'])
        self.mon=monitor()
        self.mon.development_spec=None
        self.tick()
        self.assertEqual(self.state['native_paper'],before)
        self.assertEqual(self.state['native_paper_development']['reason'],'paper_development_spec_required')
        self.assertEqual((incumbent.count,candidate.count),(1,1))

    def test_disabled_no_calls_and_code_is_pinned(self):
        self.assertIsNone(host.paper_monitor({},None,None,None,{},None))
        pin=dict(filename='native_paper_host.py',bytes=len(self.module),sha256='0'*64)
        with self.assertRaisesRegex(ValueError,'paper_Host_source_changed'):
            host.paper_monitor({'native_paper':dict(self.spec,module=pin)},self.parent,None,None,{},None)
    def test_original_log_is_requested_only_for_the_missing_generated_observation(self):
        selector='a'*64
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve(); path=root/'config/forward_prepare.json';path.parent.mkdir()
            config={'paper_engine':'2026.11','generated_return_selection':{'family':'GENERATED_PAST_RETURN_1H',
                    'prereg_sha256':selector,'paper_root':'/papers/pinned'},
                    'eligibility_inputs':{'paper_log_source':'ROOT_ORIGINAL_CONTAINER_V1',
                    'paper_bound_originals':{'start':{'sha256':'b'*64,'path':'/untrusted/start.json'}}}}
            path.write_text(json.dumps(config));pin=hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertIsNone(paper.selection_view(root,pin))
            state=root/'state/continuation.json';state.parent.mkdir()
            def waiting(reason):
                state.write_text(json.dumps({'native_transport':{'forward_prepare':{'missing':[reason]}}}))
            waiting('generated_return_current_commission_original_missing')
            self.assertIsNone(paper.selection_view(root,pin))
            waiting('return_prepare_current_paper_observation_missing')
            with self.assertRaisesRegex(ValueError,'paper_risk_start_ref'):
                paper.selection_view(root,pin)
            waiting('return_prepare_original_delivery_inspect')
            self.assertIsNone(paper.selection_view(root,pin))

    def test_requested_observation_preserves_the_selected_custody_view(self):
        from unittest.mock import Mock
        selected = dict(self.view, paper_engine='2026.11')
        request = dict(risk_log_request='2'*64,container='1'*64,config='/papers/pinned/config.json',selected=selected)
        self.mon.checked = Mock(return_value=json.dumps(request).encode())
        self.mon.refresh_original_log = Mock()
        self.mon.next_log_read = 0
        self.assertEqual(self.mon.selected_view(),selected)
        self.assertEqual(self.mon.selected_view(),selected)
        self.mon.refresh_original_log.assert_called_once_with(request)

    def test_registered_successor_can_follow_active_paper_with_equal_expiry(self):
        from unittest.mock import Mock
        original=dict(self.view,paper_engine='2026.11',generated_return_replay_sha256='1'*64)
        candidate=dict(original,checkpoint_id='4'*64,package_sha256='3'*64)
        self.state['native_paper']={'observation':'EXACT_CUSTODY_RUNNING','phase':'RUNNING','view':original}
        self.mon.selected_view=Mock(return_value=candidate)
        self.mon.reconcile=Mock()
        self.mon.development_enabled=False
        self.mon.observe()
        self.mon.reconcile.assert_called_once_with('native_paper',None)
        binding=dict(handoff='ACTIVE_CONFIRMED_V1',checkpoint_id=original['checkpoint_id'],
            prepared_sha256=original['prepared_sha256'],manifest_sha256=original['package_sha256'],
            expires_at=original['expires_at'])
        candidate['active_handoff_predecessor']=dict(binding,manifest_sha256='5'*64)
        self.mon.reconcile.reset_mock()
        self.mon.observe()
        self.mon.reconcile.assert_called_once_with('native_paper',None)
        self.assertEqual(self.state['native_paper_following']['reason'],'paper_active_predecessor_changed')
        candidate['active_handoff_predecessor']=binding
        self.mon.reconcile.reset_mock()
        self.mon.observe()
        self.assertEqual(self.mon.reconcile.call_args_list,[
            unittest.mock.call('native_paper',None),unittest.mock.call('native_paper_following',candidate)])
        self.assertIs(self.state['native_paper']['view'],original)
        self.mon.image=paper.PAPER_FT11_IMAGE
        self.mon.paper_trials='trial-fixture-volume'
        for view, expected in ((original,'paper_execution_commission'),(candidate,'candidate_execution_commission')):
            _, _, mounts, _, _ = self.mon.child_contract(view)
            fee, = (mount for mount in mounts if mount['Target']=='/tariff')
            self.assertEqual(fee['VolumeOptions']['Subpath'],'runtime/state/'+expected)
            self.assertTrue(fee['ReadOnly'])

    def test_current_log_read_is_bound_to_the_original_paper_and_stable_docker_identity(self):
        import gzip
        cid='1'*64;selector='2'*64;cfg='/papers/return1h-'+'3'*64+'/config.json'
        req={'risk_log_request':selector,'container':cid,'config':cfg}
        obj={'Id':cid,'Image':paper.PAPER_FT11_IMAGE,'Path':paper.PYTHON,
             'Args':['-B','-m','freqtrade','trade','--dry-run','--config',cfg],
             'Created':'2026-11-30T23:59:59Z','RestartCount':0,
             'State':{'Running':True,'StartedAt':'2026-12-01T00:00:00Z'},
             'HostConfig':{'LogConfig':{'Type':'json-file','Config':{'max-file':'2','max-size':'5m'}}}}
        folder=Path(cfg).parent
        mappings=[paper.volume(self.mon.papers,str(folder),folder.name,False),
                  paper.volume(self.mon.papers,str(folder/'strategies'),folder.name+'/strategies')]
        obj['HostConfig']['Mounts']=mappings
        obj['Mounts']=[dict(Destination=m['Target'],Name=m['Source'],Type='volume',RW=not m.get('ReadOnly',False)) for m in mappings]
        raw=b'2026-12-01T19:00:00Z native source\n'
        self.mon.image=paper.PAPER_FT11_IMAGE;self.mon.paper_trials='qf-original-paper-trials'
        writes=[]
        def call(args, **opts):
            if args[0]=='exec':
                return subprocess.CompletedProcess(args,0,'\0'.join([obj['Path'],*obj['Args']]).encode()+b'\0',b'')
            if args[0]=='logs':
                self.assertTrue(opts['combined']);self.assertEqual(args[-1],cid)
                return subprocess.CompletedProcess(args,0,raw,None)
            self.assertEqual(args[0],'run');self.assertIn('--network',args);self.assertIn('none',args)
            mounts=[args[i+1] for i,arg in enumerate(args) if arg=='--mount']
            self.assertEqual(mounts,['type=volume,src=qf-original-paper-trials,dst=/output,volume-subpath=native_frozen_rounds,volume-nocopy'])
            header,body=gzip.decompress(opts['input']).split(b'\n',1)
            writes.append((json.loads(header),body))
            return subprocess.CompletedProcess(args,0,b'"PAPER_ORIGINAL_LOG_REPLACED"',b'')
        self.mon.call=call
        self.mon.inspect=lambda _:obj
        self.mon.refresh_original_log(req)
        header,body=writes[0]
        self.assertEqual((header['container']['id'],body,header['sha256']),(cid,raw,hashlib.sha256(raw).hexdigest()))
        for bad in [dict(obj,RestartCount=1),dict(obj,Args=obj['Args'][:-1]+['/other/config.json']),
                    dict(obj,Id='4'*64),dict(obj,HostConfig=dict(obj['HostConfig'],LogConfig={'Type':'json-file','Config':{}})),
                    dict(obj,Mounts=[dict(obj['Mounts'][0],Name='unrelated'),obj['Mounts'][1]]),
                    dict(obj,HostConfig=dict(obj['HostConfig'],Mounts=[dict(mappings[0],VolumeOptions={'Subpath':'other'}),mappings[1]]))]:
            self.mon.inspect=lambda _,bad=bad:bad
            with self.assertRaises(ValueError):
                self.mon.refresh_original_log(req)
        self.mon.inspect=unittest.mock.Mock(side_effect=[obj,dict(obj,Created='2026-12-01T01:00:00Z')])
        with self.assertRaisesRegex(ValueError,'paper_risk_log_read'):
            self.mon.refresh_original_log(req)
        self.assertEqual(len(writes),1)

    def test_missing_original_hash_is_never_a_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();p=root/'config/forward_prepare.json';p.parent.mkdir()
            p.write_text(json.dumps(dict(paper_shadow={'selection_id':self.view['selection_id']})))
            h=hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertIsNone(paper.selection_view(root,h))
            with self.assertRaisesRegex(ValueError,'config_pin'):
                paper.selection_view(root,'1'*64)
            sel=root/'state/native_paper_selections'/(self.view['selection_id']+'.json');sel.parent.mkdir(parents=True)
            sel.write_text(json.dumps({'selection_id':self.view['selection_id'],'package_id':self.view['package_id'],
                                       'checkpoint_id':self.view['checkpoint_id']}))
            with self.assertRaisesRegex(ValueError,'selection_changed'):
                paper.selection_view(root,h)
