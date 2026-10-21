"""Source-only fixed r10 hook, appended to the existing daemon; no generic CLI."""
_R9_SCOPE_SHA = '6b599632e3724ee634e93fcde8ea10366d86eb4ba17e096b5d96e1de53472ebe'
_R9_BUILD = '04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r10/SCOPE_BUILD.json'
_R9_BUILD_SHA = '64fedcca950514209f009c0bb236a134ea4058c49bfecbcc49198a7a7884a429'
_R9_FIRST = '2026-10-21T16:30:00+00:00'
_R9_SCOPE_END = '2026-10-21T18:00:00+00:00'
_R9_POLICY_PREFIX = 'economic-loop-c01-finite-det-r19v2-r19ft921i-e'
_R9_KEY = 'fixed_r10_original_advance'
_R9_EPOCH_SECONDS = 1800
# Only an exact revoked predecessor can represent pre-registration epoch0.
_R9_PREDECESSOR_REF = {'path':'11_packages/research_supply/economic-loop-c01-finite-det-r19v2-r19ft921h-e1/policy.json',
    'sha256':'db432962f55c810ab51050b2f81f96a74bfe48e8b435b3f5f3e23c77f3757fe9'}
_R9_PREDECESSOR_REGISTRY_SHA = 'bd2530dda7e1a2d9be7d7e3c1e46ec6f2f41f108b73fb1c969c5758f19aec428'
# Exact actual Root receipts; a later Scope requires a new whole-pinned freeze.
_R9_RECEIPT_REF = {'path':'11_packages/research_supply/intake-09fc2139a09230b7cf7ce692314824f0225573df0d0bad122c54bd8132e66a0f/delegation-receipt.json',
    'sha256':'c66c5689119e8117125b617a2bea383ea898562b0e8561a7435cdb4b3f7ed14c'}
_R9_BUDGET_REF = {'path':'MAIN_R10_SINGLE_ISSUER_MEASUREMENT_BUDGET_R2.json',
    'sha256':'ed4f1f6b83662953ac9fd51f151101853e5c01241d4aac887fd2deb03590cd4c'}
_R9_BUDGET_SHA = 'ed4f1f6b83662953ac9fd51f151101853e5c01241d4aac887fd2deb03590cd4c'
_R9_SCOPE_REF = {'path':'04_reports/r19-owned-v2-threeleaf-a3-900s-scope-20261021-r10/scope.json',
    'sha256':'6b599632e3724ee634e93fcde8ea10366d86eb4ba17e096b5d96e1de53472ebe'}


def _r9_need(ok, code):
    if not ok:
        raise ValueError('fixed_r9_tick:' + code)


def _r9_read_json(relative, cap, expected_sha=None):
    """Only fixed/internal paths; no external command or file interface."""
    import stat
    _r9_need(type(relative) is str and not relative.startswith('/') and
             all(p not in ('', '.', '..') for p in relative.split('/')), 'PATH')
    path = ROOT / relative
    for part in (path, *path.parents):
        s = part.lstat()
        _r9_need(not stat.S_ISLNK(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022, 'PROTECTION')
    before = path.lstat()
    key = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)
    _r9_need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= cap, 'FILE_BOUND')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        _r9_need(key(os.fstat(stream.fileno())) == key(before), 'OPEN_CHANGED')
        raw = stream.read(cap + 1)
        _r9_need(key(os.fstat(stream.fileno())) == key(before) == key(path.lstat()), 'READ_CHANGED')
    _r9_need(len(raw) == before.st_size and
             (expected_sha is None or hashlib.sha256(raw).hexdigest() == expected_sha), 'WHOLE')
    def unique(items):
        result = {}
        for k, v in items:
            _r9_need(k not in result, 'JSON_DUPLICATE')
            result[k] = v
        return result
    value = json.loads(raw, object_pairs_hook=unique,
                       parse_constant=lambda _: _r9_need(False, 'JSON_NONFINITE'))
    _r9_need(type(value) is dict, 'OBJECT')
    return value, hashlib.sha256(raw).hexdigest()


def _r9_next_action(snapshot, prior, at):
    """Pure scheduling hint. Only the original issuer can authorize/commit."""
    _r9_need(type(prior) is dict and type(snapshot) is dict and
             set(snapshot) == {'registered_epoch', 'publication', 'issued_epochs', 'consumer_hint', 'program_publication'} and
             type(at) is datetime and at.tzinfo is not None, 'INPUT_TYPES')
    start = datetime.fromisoformat(_R9_FIRST)
    if at < start - timedelta(seconds=300):
        return {'status': 'WAIT_FIRST_WINDOW'}
    if at >= datetime.fromisoformat(_R9_SCOPE_END):
        return {'status': 'FINITE_SCOPE_EXPIRED'}
    epoch = snapshot['registered_epoch']
    _r9_need(type(epoch) is int and 0 <= epoch <= 3, 'REGISTERED_EPOCH')
    _r9_need(type(snapshot['publication']) is bool, 'PUBLICATION_TYPE')
    _r9_need(type(snapshot['consumer_hint']) is str and re.fullmatch('[0-9a-f]{64}', snapshot['consumer_hint']), 'HINT_TYPE')
    # Epoch0 is produced only by the exact disabled predecessor cut below.
    if epoch == 0:
        _r9_need(snapshot['publication'] is False and snapshot['program_publication'] is False, 'EPOCH0_STATE')
        target, phase = 1, 'PREPARE'
    elif not snapshot['publication']:
        target = epoch
        phase = 'RECOVER_REGISTERED_RECEIPT'
    elif epoch == 3:
        return {'status': 'ALL_THREE_GRANTS_REGISTERED_NOT_RESULT_ACCEPTANCE'}
    else:
        target = epoch + 1
        phase = 'PREPARE'
    begin = start + timedelta(seconds=(target - 1) * _R9_EPOCH_SECONDS)
    if at >= begin + timedelta(seconds=_R9_EPOCH_SECONDS):
        return {'status': 'HOLD_MISSED_NEXT_EPOCH', 'epoch': target}
    if phase != 'RECOVER_REGISTERED_RECEIPT':
        if at < begin - timedelta(seconds=300):
            return {'status': 'WAIT_NEXT_PRESIGN_WINDOW', 'epoch': target}
        issued = snapshot['issued_epochs']
        _r9_need(type(issued) is list and len(issued) <= 3 and
                 all(type(e) is int and 1 <= e <= 3 for e in issued), 'ISSUED_TYPES')
        if target in issued:
            if at < begin:
                return {'status': 'ISSUED_WAITING_START', 'epoch': target}
            phase = 'REGISTER_SAME_GRANT'
        elif at >= begin:
            return {'status': 'HOLD_NO_PRESIGNED_GRANT', 'epoch': target}
    attempts = prior.get('advance_attempts', 0)
    last = prior.get('last_attempt_unix', 0)
    _r9_need(type(attempts) is int and 0 <= attempts <= 18 and
             type(last) in (int, float) and type(last) is not bool and 0 <= last <= at.timestamp(), 'STATE_TYPES')
    if attempts >= 18:
        return {'status': 'HOLD_FINITE_ATTEMPT_CAP'}
    if at.timestamp() - last < 60:
        return {'status': 'WAIT_MINIMUM_TICK_INTERVAL'}
    if prior.get('outcome') in {'STARTED_NOT_RECONCILED', 'UNKNOWN', 'HOLD'}:
        # Issued alone cannot reconcile an unknown registration or partial transaction.
        _r9_need(type(prior.get('target_epoch')) is int and 1 <= prior['target_epoch'] <= 3, 'PRIOR_TARGET_TYPE')
        recovered = snapshot['publication'] and epoch >= prior['target_epoch']
        if not recovered:
            return {'status': 'HOLD_UNRESOLVED_PRIOR_ACTION', 'epoch': target}
    return {'status': 'DUE_ORIGINAL_ADVANCE', 'epoch': target, 'phase': phase}


def _r9_choose_action(snapshot, prior, at):
    """Observe current policy too; grant registration is not task publication."""
    _r9_need(type(prior) is dict and type(at) is datetime and at.tzinfo is not None and
             type(snapshot) is dict and set(snapshot)=={'registered_epoch','publication','issued_epochs','consumer_hint','program_publication'}, 'ACTION_TYPES')
    _r9_need(type(snapshot['publication']) is bool and
             type(snapshot['program_publication']) is bool and
             type(snapshot['consumer_hint']) is str and re.fullmatch('[0-9a-f]{64}',snapshot['consumer_hint']), 'ACTION_SNAPSHOT_TYPES')
    issued=snapshot['issued_epochs']
    _r9_need(type(issued) is list and len(issued)<=3 and
             all(type(e) is int and 1<=e<=3 for e in issued) and len(set(issued))==len(issued),'ISSUED_TYPES')
    last = prior.get('last_attempt_unix', 0)
    _r9_need(type(last) in (int, float) and type(last) is not bool and 0 <= last <= at.timestamp(), 'ACTION_CLOCK')
    for key, bound in [('attempts', 63), ('advance_attempts', 18), ('observe_attempts', 45)]:
        value = prior.get(key, 0)
        _r9_need(type(value) is int and 0 <= value <= bound, 'ACTION_COUNTER')
    observed = prior.get('last_observe_unix', 0)
    _r9_need(type(observed) in (int, float) and type(observed) is not bool and
             0 <= observed <= at.timestamp(), 'OBSERVE_CLOCK')
    _r9_need(prior.get('outcome') in {None, 'STARTED_NOT_RECONCILED', 'UNKNOWN', 'HOLD',
                                    'WAIT_PREDECESSOR', 'ORIGINAL_RETURNED'}, 'OUTCOME_TYPE')
    if at.timestamp() - last < 60:
        return {'status': 'WAIT_MINIMUM_TICK_INTERVAL'}
    if prior.get('operation') == 'observe' and prior.get('outcome') in {'STARTED_NOT_RECONCILED', 'UNKNOWN', 'HOLD'}:
        return {'status': 'HOLD_UNRECONCILED_OBSERVE'}
    start = datetime.fromisoformat(_R9_FIRST)
    if at >= datetime.fromisoformat(_R9_SCOPE_END):
        return {'status':'FINITE_SCOPE_EXPIRED'}
    epoch = snapshot['registered_epoch']
    _r9_need(type(epoch) is int and 0 <= epoch <= 3 and
             type(snapshot['program_publication']) is bool, 'CURRENT_PROGRAM_STATE')
    if prior.get('operation') == 'advance' and prior.get('outcome') in {'STARTED_NOT_RECONCILED','UNKNOWN','HOLD'}:
        target = prior.get('target_epoch')
        _r9_need(type(target) is int and 1 <= target <= 3, 'PRIOR_TARGET_TYPE')
        if not (snapshot['publication'] and epoch >= target):
            return {'status':'HOLD_UNRESOLVED_PRIOR_ACTION','epoch':target}
    if epoch == 0 or not snapshot['publication']:
        action = _r9_next_action(snapshot,prior,at)
        return dict(action,operation='advance') if action['status']=='DUE_ORIGINAL_ADVANCE' else action
    current_start = start + timedelta(seconds=(epoch-1)*_R9_EPOCH_SECONDS)
    current_end = current_start + timedelta(seconds=_R9_EPOCH_SECONDS)
    observed_epoch=prior.get('last_successful_observe_epoch',0)
    _r9_need(type(observed_epoch) is int and 0<=observed_epoch<=3,'OBSERVED_EPOCH_TYPE')
    # This is a durable original-call ordering marker, never consumption proof.
    # An original observe rc0/null must occur for this exact current epoch before
    # any successor advance, even if another caller already published a program.
    if observed_epoch != epoch and snapshot['program_publication']:
        if at < current_start:
            return {'status':'WAIT_CURRENT_EPOCH_START','epoch':epoch}
        if at >= current_end:
            return {'status':'HOLD_CURRENT_EPOCH_OBSERVE_NOT_RECORDED','epoch':epoch}
        if prior.get('observe_attempts',0)>=45:
            return {'status':'HOLD_FINITE_OBSERVE_CAP','epoch':epoch}
        return {'status':'DUE_ORIGINAL_OBSERVE','epoch':epoch,
                'operation':'observe','phase':'CURRENT_POLICY_OBSERVE'}
    if not snapshot['program_publication']:
        if at < current_start:
            return {'status':'WAIT_CURRENT_EPOCH_START','epoch':epoch}
        if at >= current_end:
            return {'status':'HOLD_EXPIRED_UNMATERIALIZED_CURRENT_EPOCH','epoch':epoch}
        if prior.get('observe_attempts',0) >= 45:
            return {'status':'HOLD_FINITE_OBSERVE_CAP','epoch':epoch}
        return {'status':'DUE_ORIGINAL_OBSERVE','epoch':epoch,
                'operation':'observe','phase':'CURRENT_POLICY_OBSERVE'}
    action = _r9_next_action(snapshot, prior, at)
    if action['status'] in {'WAIT_FIRST_WINDOW', 'FINITE_SCOPE_EXPIRED', 'WAIT_MINIMUM_TICK_INTERVAL'}:
        return action
    if snapshot['program_publication'] and observed_epoch == epoch and action['status'] in {'WAIT_NEXT_PRESIGN_WINDOW','ISSUED_WAITING_START','ALL_THREE_GRANTS_REGISTERED_NOT_RESULT_ACCEPTANCE'}:
        return {'status':'WAIT_PUBLISHED_LEAF_UNTIL_NEXT_PREPARE','epoch':epoch}
    if action['status'] == 'DUE_ORIGINAL_ADVANCE' and not (
            prior.get('operation') == 'advance' and prior.get('outcome') == 'WAIT_PREDECESSOR'):
        return dict(action, operation='advance')
    epoch = snapshot['registered_epoch']
    end = datetime.fromisoformat(_R9_FIRST) + timedelta(seconds=epoch * _R9_EPOCH_SECONDS)
    count = prior.get('observe_attempts', 0)
    _r9_need(type(count) is int and 0 <= count <= 45, 'OBSERVE_COUNT')
    if snapshot['publication'] and at < end and count < 45 and action['status'] not in {
            'HOLD_UNRESOLVED_PRIOR_ACTION', 'HOLD_FINITE_ATTEMPT_CAP'}:
        if prior.get('last_observe_hint') == snapshot['consumer_hint'] and (
                at.timestamp() - observed < 300) and not (
                prior.get('operation') == 'advance' and prior.get('outcome') == 'WAIT_PREDECESSOR'):
            return {'status': 'WAIT_UNCHANGED_CONSUMER_HINT'}
        return {'status': 'DUE_ORIGINAL_OBSERVE', 'epoch': epoch,
                'operation': 'observe', 'phase': 'CURRENT_POLICY_OBSERVE'}
    return action


def _r9_target_cut(epoch):
    """Small exact status-first cut, not a task-ledger scan or acceptance proof."""
    _r9_need(type(epoch) is int and 1 <= epoch <= 3, 'CUT_EPOCH')
    base = '11_packages/research_supply/' + _R9_POLICY_PREFIX + str(epoch) + '/'
    paths = ['09_configs/deterministic_research_issuer.json', '09_configs/research_programs_v1.json']
    paths += [base + n for n in ('epoch-policy-input.json', 'issued-grant.json',
                               'registration-intent.json', 'policy.json', 'publication.json')]
    for kind, ident in [('decision', 'r19v2-r19ft921i-g' + str(epoch)),
                        ('resource', 'r19v2-r19ft921i-r' + str(epoch))]:
        paths.append('11_packages/research_supply/.finite-consumed/' + kind + '-' +
                     hashlib.sha256(ident.encode()).hexdigest() + '.json')
    result = {}
    for rel in paths:
        if (ROOT / rel).exists():
            _, result[rel] = _r9_read_json(rel, 16777216)
        else:
            result[rel] = None
    return result


def _r9_status_snapshot():
    current, _ = _r9_read_json('09_configs/deterministic_research_issuer.json', 1048576)
    _r9_need(type(_R9_RECEIPT_REF) is dict and set(_R9_RECEIPT_REF) == {'path','sha256'} and
             current == _R9_RECEIPT_REF, 'EXACT_NATIVE_RECEIPT_REQUIRED')
    build, _ = _r9_read_json(_R9_BUILD, 16384, _R9_BUILD_SHA)
    _r9_need({k:build['scope_ref'][k] for k in ('path','sha256')} == _R9_SCOPE_REF and
             build['scope_ref']['sha256'] == _R9_SCOPE_SHA and
             build['new_grant'] is False and build['native_executed'] is False, 'FIXED_BUILD')
    registry, registry_sha = _r9_read_json('09_configs/research_programs_v1.json', 16777216)
    pointer = registry.get('development_supply')
    _r9_need(type(pointer) is dict, 'R9_REGISTERED_POINTER_REQUIRED')
    bootstrap = (registry_sha == _R9_PREDECESSOR_REGISTRY_SHA and
                 pointer.get('enabled') is False and
                 {k:pointer.get(k) for k in ('path','sha256')} == _R9_PREDECESSOR_REF)
    epoch = 0 if bootstrap else pointer.get('epoch')
    if bootstrap:
        issued=[]
        for number in range(1,4):
            rel='11_packages/research_supply/'+_R9_POLICY_PREFIX+str(number)+'/issued-grant.json'
            if (ROOT/rel).exists():
                grant,_=_r9_read_json(rel,131072)
                _r9_need(grant.get('issuer_delegation')==current and
                         type(grant.get('policy',{}).get('epoch')) is int and
                         grant['policy']['epoch']==number and
                         grant['policy']['policy_id']==_R9_POLICY_PREFIX+str(number),'ISSUED_SCOPE_JOIN')
                issued.append(number)
        hint=hashlib.sha256(json.dumps([registry_sha,current],sort_keys=True).encode()).hexdigest()
        return {'registered_epoch':0,'publication':False,'issued_epochs':issued,
                'consumer_hint':hint,'program_publication':False},build['exact_original_RUN_advance_argv']
    _r9_need(pointer.get('enabled') is True,'R9_REGISTERED_POINTER_REQUIRED')
    _r9_need(type(epoch) is int and 1 <= epoch <= 3, 'R9_FIRST_REGISTRATION_REQUIRED')
    base = '11_packages/research_supply/' + _R9_POLICY_PREFIX + str(epoch)
    _r9_need(pointer.get('path') == base + '/policy.json', 'FIXED_POLICY_PATH')
    policy, _ = _r9_read_json(pointer['path'], 131072, pointer['sha256'])
    _r9_need(policy['schema_version'] == 'deterministic_research_allocation_v1' and
             policy['epoch'] == epoch and policy['delegation'] == current and
             policy['revocation_generation'] == 10, 'CURRENT_POLICY_JOIN')
    publication = ROOT / base / 'publication.json'
    registered = False
    if publication.exists():
        receipt, _ = _r9_read_json(base + '/publication.json', 131072)
        _r9_need(receipt.get('status') == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE' and
                 receipt.get('policy') == {k: pointer[k] for k in ('path', 'sha256')} and
                 receipt.get('grant') == pointer.get('grant'), 'PUBLICATION_JOIN')
        registered = True
    issued = []
    for number in range(1, 4):
        relative = '11_packages/research_supply/' + _R9_POLICY_PREFIX + str(number) + '/issued-grant.json'
        if (ROOT / relative).exists():
            grant, _ = _r9_read_json(relative, 131072)
            _r9_need(grant.get('issuer_delegation') == current and
                     grant.get('policy', {}).get('epoch') == number and
                     type(grant['policy']['epoch']) is int and
                     grant['policy']['policy_id'] == _R9_POLICY_PREFIX + str(number), 'ISSUED_SCOPE_JOIN')
            issued.append(number)
    program_publication = False
    program_path = base + '/requests/001/publication.json'
    if (ROOT / program_path).exists():
        materialized, _ = _r9_read_json(program_path, 16777216)
        _r9_need(materialized.get('grant') == pointer.get('grant') and
                 materialized.get('catalog') == policy['catalog'][0], 'CURRENT_PROGRAM_PUBLICATION_JOIN')
        program_publication = True
    # A scheduling hint only: no ledgers/DB are scanned, no cached acceptance decision.
    # Dirty/unchanged hints never replace the original consumer/resource/terminal gates.
    marks = [registry_sha]
    for rel in ('14_ledgers/results.jsonl', '14_ledgers/v8_canonical_core.sqlite3',
                '14_ledgers/v8_canonical_core.sqlite3-wal', base + '/requests/001/publication.json'):
        path = ROOT / rel
        if path.exists():
            st = path.lstat()
            marks.append([st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns])
        else:
            marks.append(None)
    hint = hashlib.sha256(json.dumps(marks, separators=(',', ':')).encode()).hexdigest()
    return {'registered_epoch': epoch, 'publication': registered, 'issued_epochs': issued,
            'consumer_hint': hint, 'program_publication':program_publication}, build['exact_original_RUN_advance_argv']


def _r9_sample_phase(value, actor, at):
    """Protected-file scheduling hint only; original qualified FRESH60 remains."""
    _r9_need(type(value) is dict and type(actor) is dict and
             type(at) is datetime and at.tzinfo is not None, 'SAMPLE_PHASE_INPUT')
    workers = value.get('workers',value)
    if type(workers) is not dict:
        return None
    node = workers.get('local-01')
    if type(node) is not dict:
        return None
    sample = node.get('owned_leaf_native_sample')
    if type(sample) is not dict or sample.get('schema') != 'owned_leaf_native_resources_v1':
        return None
    if (type(node.get('runtime_instance_id')) is not str or
            type(node.get('runtime_pid')) is not int or
            node.get('runtime_instance_id') != actor.get('worker_generation') or
            node.get('runtime_pid') != actor.get('canonical_runtime_pid')):
        return None
    raw = sample.get('observed_at')
    if type(raw) is not str or not 0 < len(raw) <= 64:
        return None
    try:
        observed = datetime.fromisoformat(raw.replace('Z','+00:00'))
        if observed.tzinfo is None:
            return None
        age = (at-observed).total_seconds()
    except (ValueError,OverflowError):
        return None
    if not 5 <= age <= 20:
        return None
    return {'observed_at':raw,'age_seconds':age,'generation':node['runtime_instance_id'],
            'runtime_pid':node['runtime_pid'],'authority':'HINT_ONLY_ORIGINAL_FRESH60_UNCHANGED'}


def _r9_acquire_native_phase(build, deadline_UTC):
    """At most75s phase wait inside one existing tick; no business invocation."""
    ref = build['Main_record_refs']['qualification']
    qualification, _ = _r9_read_json(ref['path'], 131072, ref['sha256'])
    actor = qualification['canonical_runtime_actor']
    _r9_need(actor.get('node_id') == 'local-01' and
             type(actor.get('worker_generation')) is str and
             type(actor.get('canonical_runtime_pid')) is int, 'FIXED_SAMPLE_ACTOR')
    began = time.monotonic()
    for _ in range(39):
        at = datetime.now(timezone.utc)
        if at >= deadline_UTC or time.monotonic()-began >= 75:
            return None
        value, _ = _r9_read_json('14_ledgers/latest_node_state.json', 16777216)
        hint = _r9_sample_phase(value,actor,at)
        if hint is not None:
            return dict(hint,phase_wait_seconds=time.monotonic()-began)
        time.sleep(min(2,max(0,75-(time.monotonic()-began))))
    return None


def _r9_bounded_child(proc, deadline):
    """Bound both pipes of this newly owned, unreaped Popen/session only.

    Never poll/reap while pipes are open: the leader PID remains allocated,
    including as a zombie, so its verified session/group cannot be a reused PID.
    An overflow probe retains at most cap bytes and reads at most one extra byte.
    """
    import selectors, signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    pid=proc.pid
    _r9_need(type(pid) is int and pid>0 and proc.returncode is None and
             os.getpgid(pid)==pid and os.getsid(pid)==pid,'NEW_CHILD_SESSION_REQUIRED')
    owned_session=(pid,pid)
    selector=selectors.DefaultSelector();buffers={'stdout':bytearray(),'stderr':bytearray()}
    caps={'stdout':32768,'stderr':16384};reason=None;killed=False
    try:
        for name in ('stdout','stderr'):
            stream=getattr(proc,name)
            _r9_need(stream is not None,'NEW_CHILD_PIPE_REQUIRED')
            os.set_blocking(stream.fileno(),False)
            selector.register(stream,selectors.EVENT_READ,name)
        while selector.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0:
                reason='CHILD_WALL_LIMIT';break
            for entry,_ in selector.select(min(.25,remaining)):
                name=entry.data;left=caps[name]-len(buffers[name])
                try:chunk=os.read(entry.fd,min(4096,left+1))
                except BlockingIOError:continue
                if not chunk:
                    selector.unregister(entry.fileobj);entry.fileobj.close();continue
                buffers[name].extend(chunk[:left])
                if len(chunk)>left:
                    reason='CHILD_'+name.upper()+'_LIMIT';break
            if reason is not None:break
        if reason is None:
            while proc.returncode is None:
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    reason='CHILD_WALL_LIMIT';break
                try:proc.wait(timeout=min(.1,remaining))
                except subprocess.TimeoutExpired:pass
        if reason is not None:
            # No caller supplied PID, no service or old process lookup. Only this
            # function's un-reaped session leader may identify the kill group.
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:
                # Some Unix kernels hide a zombie leader from getpgid/getsid.
                # We have never reaped it while its pipes remain open; this
                # Popen still owns the allocated PID and initially verified group.
                current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass  # The owned group already ended.
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason or 'CHILD_RETURNED',
                    terminated_own_session=killed,owned_pid=pid)
    except Exception:
        reason='CHILD_CAPTURE_EXCEPTION_UNKNOWN'
        try:
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        except Exception:reason='CHILD_IDENTITY_OR_KILL_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason,
                    terminated_own_session=killed,owned_pid=pid)
    finally:
        for entry in list(selector.get_map().values()):
            selector.unregister(entry.fileobj);entry.fileobj.close()
        selector.close()


def _r9_spawn_bounded(args, limits):
    """Custody from successful new Popen through every local exception/cleanup.

    The original durable intent is written before calling this function. There
    is no persistence or other fallible callback between spawn and this guard.
    """
    import signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    proc=None;owned_pid=None;deadline=time.monotonic()+90
    captured=dict(stdout=b'',stderr=b'',returncode=None,
                  status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,owned_pid=None)
    try:
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,preexec_fn=limits,start_new_session=True,
                              cwd=ROOT,env={'PATH':'/usr/bin:/bin','PYTHONNOUSERSITE':'1'})
        owned_pid=proc.pid;captured['owned_pid']=owned_pid
        captured=_r9_bounded_child(proc,deadline)
    except Exception:
        captured=dict(stdout=b'',stderr=b'',returncode=None,
                      status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,
                      owned_pid=owned_pid)
    finally:
        if proc is not None:
            if proc.returncode is None and not (captured or {}).get('terminated_own_session'):
                try:
                    _r9_need(proc.pid==owned_pid and type(owned_pid) is int and owned_pid>0 and
                             signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'OWN_CHILD_SESSION_CHANGED')
                    try:session=(os.getpgid(owned_pid),os.getsid(owned_pid))
                    except ProcessLookupError:session=(owned_pid,owned_pid)
                    _r9_need(session==(owned_pid,owned_pid),'OWN_CHILD_SESSION_CHANGED')
                    try:os.killpg(owned_pid,signal.SIGKILL);captured['terminated_own_session']=True
                    except ProcessLookupError:pass
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:captured['status']='CHILD_KILL_NOT_REAPED_UNKNOWN'
                    captured['returncode']=proc.returncode
                except Exception:captured['status']='CHILD_IDENTITY_OR_KILL_UNKNOWN'
            for stream in (proc.stdout,proc.stderr):
                if stream is not None and not stream.closed:stream.close()
    return captured


def _r9_private_outputs(attempt, captured):
    """Create-only0600 bounded raw fragments; never public logs or mutable ledgers."""
    import stat
    _r9_need(type(attempt) is int and 1<=attempt<=63,'OUTPUT_ATTEMPT')
    for parent in (DAEMON_DIR,*DAEMON_DIR.parents):
        st=parent.lstat()
        _r9_need(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and
                 not stat.S_ISLNK(st.st_mode) and not st.st_mode&0o022,'OUTPUT_PARENT_PROTECTION')
    refs={}
    for name,cap in (('stdout',32768),('stderr',16384)):
        raw=captured[name]
        _r9_need(type(raw) is bytes and len(raw)<=cap,'OUTPUT_FRAGMENT_BOUND')
        path=DAEMON_DIR/(_R9_KEY+'-attempt-'+str(attempt).zfill(2)+'.'+name+'.private')
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            _r9_need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and
                     stat.S_IMODE(st.st_mode)==0o600,'OUTPUT_FILE_PROTECTION')
            with os.fdopen(fd,'wb',closefd=False) as stream:
                stream.write(raw);stream.flush();os.fsync(fd)
        finally:os.close(fd)
        refs[name]={'path':str(path.relative_to(ROOT)),'bytes':len(raw),
                    'sha256':hashlib.sha256(raw).hexdigest(),'private_mode':'0600'}
    fd=os.open(DAEMON_DIR,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
    return refs


def run_fixed_r9_advance_tick(state):
    """Existing daemon tick only; fixedr9, no tasks/credentials/financial writer."""
    import resource, signal, stat
    if datetime.now(timezone.utc) >= datetime.fromisoformat(_R9_SCOPE_END):
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='FINITE_SCOPE_EXPIRED')
        return
    if os.geteuid() != 0:
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='HOLD', public_code='ROOT_ISSUER_UID_REQUIRED')
        return
    lockpath = DAEMON_DIR / 'fixed-r10-original-advance.lock'
    fd = os.open(lockpath, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        lockstat = os.fstat(fd)
        _r9_need(stat.S_ISREG(lockstat.st_mode) and lockstat.st_uid == 0 and
                 lockstat.st_nlink == 1 and not lockstat.st_mode & 0o022, 'LOCK_PROTECTION')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        prior = state.get(_R9_KEY, {})
        snapshot, args = _r9_status_snapshot()
        action = _r9_choose_action(snapshot, prior, datetime.now(timezone.utc))
        if action['status'] not in {'DUE_ORIGINAL_ADVANCE', 'DUE_ORIGINAL_OBSERVE'}:
            state[_R9_KEY] = dict(prior, observed_status=action['status'], observed_epoch=action.get('epoch'))
            return
        # Phase wait is outside the child60CPU/90wall budget and bounded75s.
        # It never authorizes a task; the original g/resources recheck all gates.
        target_start = datetime.fromisoformat(_R9_FIRST) + timedelta(seconds=(action['epoch']-1)*_R9_EPOCH_SECONDS)
        deadline_UTC = target_start if action['phase'] == 'PREPARE' else target_start+timedelta(seconds=_R9_EPOCH_SECONDS)
        build, _ = _r9_read_json(_R9_BUILD, 16384, _R9_BUILD_SHA)
        sample_hint = _r9_acquire_native_phase(build,deadline_UTC)
        if sample_hint is None:
            state[_R9_KEY] = dict(prior,observed_status='WAIT_FRESH_NATIVE_SAMPLE_NO_BUSINESS_CALL')
            return
        fresh_snapshot, fresh_args = _r9_status_snapshot()
        fresh_action = _r9_choose_action(fresh_snapshot,prior,datetime.now(timezone.utc))
        if fresh_args != args or any(fresh_action.get(k) != action.get(k) for k in ('status','epoch','phase','operation')):
            state[_R9_KEY] = dict(prior,observed_status='WAIT_REEVALUATE_AFTER_SAMPLE_PHASE')
            return
        # No arbitrary argv input: immutable whole-pinned SCOPE_BUILD supplied these exact24 args.
        _r9_need(len(args) == 24 and args[-4:] == ['--root', '/opt/quant-fabric', '--operation', 'advance'] and
                 args[9] == '--profile-sha256' and args[10] == '1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6', 'FIXED_ARGV')
        _r9_need(action['operation'] in {'advance', 'observe'}, 'FIXED_OPERATION')
        args = [*args[:-1], action['operation']]
        _r9_need(type(_R9_BUDGET_REF) is dict and set(_R9_BUDGET_REF) == {'path','sha256'} and
                 _R9_BUDGET_REF['sha256'] == _R9_BUDGET_SHA, 'EXACT_MAIN_BUDGET_REQUIRED')
        budget, _ = _r9_read_json(_R9_BUDGET_REF['path'], 16384, _R9_BUDGET_SHA)
        _r9_need(budget['schema'] == 'Main_original_R10_finite_issuer_measurement_budget_v1' and
                 budget['Root_single_child_limits'] == {'AS_bytes':704643072,'CPU_seconds':60,
                    'concurrency':1,'stderr_max_bytes':16384,'stdout_max_bytes':32768,'wall_seconds':90} and
                 budget['conservative_tree_AS_reservation_bytes'] == 973078528,
                 'EXACT_MAIN_BUDGET_MAPPING')
        # Fixed fresh metadata/capacity reads within the original daemon hook.
        from urllib.request import build_opener, ProxyHandler
        opener = build_opener(ProxyHandler({}))
        metadata = {}
        for field in ('instance-id','region-id','eipv4'):
            with opener.open('http://100.100.100.200/latest/meta-data/'+field,timeout=2) as response:
                value = response.read(257)
            _r9_need(0 < len(value) <= 256, 'IMDS_BOUND')
            metadata[field] = value.decode('ascii').strip()
        _r9_need(metadata == {'instance-id':'i-j6c5p1lit9c8w4oq4wlr',
                 'region-id':'cn-hongkong','eipv4':'47.239.19.85'}, 'FIXED_CURRENT_HOST')
        disk = os.statvfs(ROOT)
        _r9_need(disk.f_bavail * disk.f_frsize >= 67108864, 'MAIN_DISK_HEADROOM')
        memory = {}
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.split(':')[0] in {'MemTotal', 'MemAvailable'}:
                memory[line.split(':')[0]] = int(line.split()[1]) * 1024
        _r9_need(memory['MemAvailable'] - 928 * 1024 * 1024 >= memory['MemTotal'] // 4, 'HEADROOM_25_PERCENT')
        item = dict(prior, attempts=prior.get('attempts', 0) + 1, last_attempt_unix=time.time(),
                    native_sample_phase_hint=sample_hint,
                    target_epoch=action['epoch'], phase=action['phase'], operation=action['operation'],
                    outcome='STARTED_NOT_RECONCILED')
        countkey = action['operation'] + '_attempts'
        item[countkey] = prior.get(countkey, 0) + 1
        if action['operation'] == 'observe':
            item.update(last_observe_hint=snapshot['consumer_hint'], last_observe_unix=item['last_attempt_unix'])
        before_cut = _r9_target_cut(action['epoch'])
        state[_R9_KEY] = item
        save_state(state)  # durable invocation intent before the original issuer can mutate anything
        def limits():
            resource.setrlimit(resource.RLIMIT_AS, (672 * 1024 * 1024, 672 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
            if hasattr(os, 'sched_getaffinity'):
                os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        try:
            captured=_r9_spawn_bounded(args,limits)
            item.update(owned_child_pid=captured['owned_pid'])
            item.update(private_output_fragments=_r9_private_outputs(item['attempts'],captured),
                        child_capture_status=captured['status'],
                        terminated_own_session=captured['terminated_own_session'])
            _r9_need(captured['status']=='CHILD_RETURNED','BOUNDED_CHILD_UNKNOWN_STATUS_FIRST')
            result = subprocess.CompletedProcess(args,captured['returncode'],captured['stdout'],captured['stderr'])
            item.update(stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),
                        stderr_sha256=hashlib.sha256(result.stderr).hexdigest(), returncode=result.returncode)
            if result.returncode == 0:
                value = json.loads(result.stdout)
                if action['operation'] == 'observe':
                    _r9_need(value is None, 'ORIGINAL_OBSERVE_OUTPUT')
                    item.update(outcome='ORIGINAL_RETURNED', observed_status='OBSERVE_RETURNED_NOT_RESULT_ACCEPTANCE',
                                last_successful_observe_epoch=action['epoch'],
                                last_successful_observe_hint=snapshot['consumer_hint'])
                else:
                    _r9_need(type(value) is dict and value.get('status') in {'FINITE_EPOCH_ISSUED_WAITING_START',
                              'FINITE_EPOCH_REGISTERED', 'FINITE_EPOCH_REGISTRATION_RECOVERED'} and
                             type(value.get('epoch')) is int and value['epoch'] == action['epoch'], 'ORIGINAL_OUTPUT_JOIN')
                    item.update(outcome='ORIGINAL_RETURNED', observed_status=value['status'])
            else:
                # No raw stderr/nonce/key logging. Original status artifacts must reconcile a failure.
                item.update(outcome='HOLD', observed_status='ORIGINAL_ISSUER_REFUSED_OR_FAILED')
                waitcodes = ('epoch_plan_predecessor_not_consumed', 'epoch_plan_result_not_consumed',
                             'predecessor_unknown_work')
                matched = [code for code in waitcodes if result.stderr.endswith(
                    ('ValueError: deterministic_grant:' + code + '\n').encode())]
                if action['operation'] == 'advance' and len(matched) == 1 and _r9_target_cut(action['epoch']) == before_cut:
                    item.update(outcome='WAIT_PREDECESSOR', observed_status=matched[0])
        except Exception as exc:
            item.update(outcome='UNKNOWN', observed_status='STATUS_FIRST_REQUIRED', exception_class=type(exc).__name__)
        save_state(state)
    except Exception as exc:
        state[_R9_KEY] = dict(state.get(_R9_KEY, {}), observed_status='HOLD_PREFLIGHT', public_code=type(exc).__name__)
    finally:
        os.close(fd)
