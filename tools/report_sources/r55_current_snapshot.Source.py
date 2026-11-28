# New collections only. Frozen reports lacking this marker keep their old renderer.
CURRENT_ACTOR = 'research-01'
CURRENT_FEEDBACK_SHA = 'e0898161016017ed6b32f7f4e11b2136870eca964162834f0c368de1778d1596'


def _current_document(path, maximum, expected=None, owners=None):
    path = Path(path).absolute()
    owners=(os.geteuid(),)if owners is None else tuple(owners)
    if path.resolve(strict=True) != path:
        raise ValueError('CURRENT_DOCUMENT_PHYSICAL')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or before.st_uid not in owners or before.st_mode & 0o022
            or not 0 < before.st_size <= maximum):
            raise ValueError('CURRENT_DOCUMENT_PROTECTION')
        raw = os.read(fd, maximum+1)
        shape = lambda s: (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        if len(raw)!=before.st_size or shape(before)!=shape(os.fstat(fd)) or shape(before)!=shape(path.lstat()):
            raise ValueError('CURRENT_DOCUMENT_CHANGED')
    finally:os.close(fd)
    digest=hashlib.sha256(raw).hexdigest()
    if expected is not None and digest!=expected:raise ValueError('CURRENT_DOCUMENT_PIN')
    return _ri_json(raw,limit=maximum), {'path':str(path),'sha256':digest,'bytes':len(raw)}


def _current_capacity(root):
    try:
        # The read-only report observes the protected current configuration.
        # Intake admission still verifies its separately adopted release pin.
        doc,pin=_current_document(root/'09_configs/research_intake_v1/result_capacity_v1.json',4096)
        return doc,dict(status='READ',**pin)
    except (OSError,ValueError,TypeError,KeyError)as error:
        return None,dict(status='UNKNOWN',reason='CURRENT_ADOPTED_CAPACITY_UNAVAILABLE',error_class=type(error).__name__)


def _current_window_gaps(gaps, window_start):
    historical, current = 0, []
    for gap in gaps:
        try:
            before = bool(gap.get('received_at')) and stamp(gap['received_at']) < window_start
        except (ValueError, TypeError, OverflowError, OSError):
            before = False  # An unplaceable gap stays visible; it is not a zero.
        if before:
            historical += 1
        else:
            current.append(gap)
    return historical, current


def _current_research_supply(root, observed):
    """Read a disabled legacy source as history, without rebinding its policy."""
    root = Path(root).resolve()
    try:
        registry, registry_source = _current_document(root/'09_configs/research_programs_v1.json', 1024*1024)
        ref = registry['development_supply']
        if type(ref) is not dict:
            reason = 'SUPPLY_SOURCE_CONTRACT'
            return ({'schema':'report_research_supply_v1','status':'UNKNOWN','reason':reason,
                     'current_supply_claim':False,'economic_acceptance':False,'consumer_execution_proven':False},
                    dict(registry_source,status='UNKNOWN',reason=reason,source_observed_at=iso(observed)))
        if ref.get('enabled') is not False:
            return read_research_supply(root, observed)
        policy_path = (root/ref['path']).resolve(strict=True)
        policy_path.relative_to(root/'11_packages/research_supply')
        policy, policy_source = _current_document(policy_path, 65536, ref['sha256'])
        state, state_source = _current_document(root/'14_ledgers/research_development_supply_state.json', 65536)
        if (state.get('schema_version', state.get('schema')) != 'research_development_supply_v1'
                or state.get('economic_acceptance') is not False
                or state.get('status') not in SUPPLY_STATUSES
                or state.get('task_owner') != 'observer_candidate_bridge'):
            raise ValueError('SUPPLY_SOURCE_CONTRACT')
        generated = stamp(state['generated_at'])
        if generated > stamp(observed):
            raise ValueError('SUPPLY_SOURCE_FUTURE')
        view = {'schema':'report_research_supply_v1', 'status':'RETIRED_DISABLED',
            'freshness':'HISTORICAL_NOT_CURRENT', 'reason':'DISABLED_LEGACY_HUB_SUPPLY_NOT_CURRENT_MINI',
            'declared_status':state['status'], 'generated_at':iso(generated),
            'policy_id':state.get('policy_id'), 'declared_policy_sha256':state.get('policy_sha256'),
            'registered_policy_id':policy.get('policy_id'),
            'registered_policy_schema':policy.get('schema_version', policy.get('schema')),
            'policy_binding':'OLD_STATE_NOT_REBOUND_TO_REGISTERED_POLICY',
            'current_supply_claim':False, 'economic_acceptance':False,
            'consumer_execution_proven':False}
        source = dict(state_source, status='READ', source_observed_at=iso(observed),
            source_generated_at=iso(generated), reason=view['reason'],
            scope='DISABLED_LEGACY_SOURCE_ONLY_NOT_CURRENT_MINI', current_supply_claim=False,
            registry=registry_source, registered_policy=policy_source)
        return view, source
    except (OSError,ValueError,TypeError,KeyError):
        # Keep the original failure semantics if retirement cannot be read.
        return read_research_supply(root, observed)


def _current_feedback(root, observed, capacity):
    result={'status':'UNKNOWN','actor':CURRENT_ACTOR,'cursor':None,'pending_events':None,
        'source_event_count':None,'local_disposition_effect':'NOT_PROVEN_BY_HUB_ACK',
        'reason':'CURRENT_FEEDBACK_NOT_READ'}
    connection=None
    try:
        policy,pin=_current_document(root/'09_configs/research_executor_v1/feedback_policy_v1.json',16384,CURRENT_FEEDBACK_SHA)
        if policy.get('mode')!='TEST' or policy.get('live')is not False:raise ValueError('CURRENT_FEEDBACK_POLICY_MODE')
        owners=policy['read_owners'][CURRENT_ACTOR]
        if type(owners)is not list or not 0<len(owners)<=16 or any(type(x)is not str for x in owners)or len(set(owners))!=len(owners):raise ValueError('CURRENT_FEEDBACK_SCOPE')
        connection=_ri_readonly(root/'14_ledgers/research_intake_v1/intake.sqlite3',result_capacity=capacity)
        scope_sha=hashlib.sha256(_ri_dump(sorted(owners))).hexdigest()
        ack=connection.execute('SELECT cursor,updated_at,scope_sha256 FROM research_feedback_ack_v1 WHERE actor=?',(CURRENT_ACTOR,)).fetchone()
        cursor=0
        if ack is not None:
            cursor,updated,bound=ack
            if type(cursor)is not int or cursor<0 or bound!=scope_sha or _ri_time(updated)>observed:raise ValueError('CURRENT_ACK_SCOPE_OR_CLOCK')
        connection.create_function('qf_daily_time',1,lambda x:_ri_time(x).isoformat(timespec='microseconds'),deterministic=True)
        places=','.join('?'for _ in owners)
        row=connection.execute('SELECT COUNT(*),COALESCE(SUM(seq>?),0),MAX(seq) FROM research_feedback_events_v1 WHERE owner IN ('+places+') AND qf_daily_time(first_seen_at)<=?',(cursor,*owners,observed.isoformat(timespec='microseconds'))).fetchone()
        if cursor and (row[2] is None or cursor>row[2]):raise ValueError('CURRENT_ACK_AHEAD_OF_SCOPED_EVENTS')
        result.update(status='READ',reason=None,cursor=cursor,pending_events=row[1],source_event_count=row[0],last_scoped_sequence=row[2],source_owners=owners,policy=pin,ack_present=ack is not None)
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error)as error:
        result.update(reason='CURRENT_FEEDBACK_SOURCE_OR_SCOPE_UNAVAILABLE',error_class=type(error).__name__)
    finally:
        if connection is not None:connection.close()
    return result


def _current_process_identity(loaded, record, uid, proc_root=Path('/proc')):
    """Read birth/namespace PID/ELF only; never cmdline, environment or a CLI."""
    try:
        namespace_pid=loaded['pid'];ticks=loaded['process_start_ticks']
        expected=record['execution_profile']['engine']['python_entry_sha256']
        if (type(namespace_pid)is not int or namespace_pid<=0 or type(ticks)is not int or ticks<=0
            or loaded.get('python_entry_sha256')!=expected or re.fullmatch('[0-9a-f]{64}',expected)is None):return None
        candidates=[];began=time.monotonic();paths=list(proc_root.iterdir())
        if len(paths)>4096:return None
        for path in paths:
            if time.monotonic()-began>2:return None
            if not path.name.isdigit():continue
            try:
                if path.stat().st_uid!=uid:continue
                before=(path/'stat').read_bytes()
                def tick(raw):return int(raw.rsplit(b')',1)[1].split()[19])
                if len(before)>16384 or tick(before)!=ticks:continue
                raw=(path/'status').read_bytes()
                if len(raw)>65536:continue
                ns=[line.split()[1:]for line in raw.splitlines()if line.startswith(b'NSpid:')]
                if len(ns)!=1 or not ns[0]or int(ns[0][-1])!=namespace_pid:continue
                h=hashlib.sha256();count=0
                with (path/'exe').open('rb')as stream:
                    for block in iter(lambda:stream.read(65536),b''):
                        count+=len(block)
                        if count>64_000_000 or time.monotonic()-began>2:return None
                        h.update(block)
                if h.hexdigest()!=expected:continue
                after=(path/'stat').read_bytes()
                if tick(after)!=ticks or before.split(b')',1)[0]!=after.split(b')',1)[0]or path.stat().st_uid!=uid:continue
                candidates.append({'host_pid':int(path.name),'namespace_pid':namespace_pid,
                    'process_start_ticks':ticks,'python_sha256':expected,'uid':uid})
            except (OSError,ValueError,IndexError):continue
        return candidates[0]if len(candidates)==1 else None
    except (OSError,ValueError,KeyError,TypeError):return None


def _current_execution_paths(root):
    switch=root/'09_configs/research_executor_v1/live_switch.json'
    live=False
    if switch.exists():
        state,_=_current_document(switch,16384)
        if(state.get('schema_version')!=1 or type(state.get('enabled'))is not bool
           or type(state.get('manage_existing'))is not bool):raise ValueError('CURRENT_EXECUTION_SELECTION')
        live=state['manage_existing']
    return(live,root/('09_configs/research_executor_v1/native_live_runtime.json'if live else'09_configs/research_executor_v1/native_runtime.json'),
           root/'14_ledgers'/('research_live_consumer_v1'if live else'research_consumer_v1'))


def _current_engine(root, observed):
    # Never run a default CLI or infer a live version from a directory name.
    result={'status':'UNKNOWN','live_process_version':None,'loaded_source_version':None,
        'required_version':None,'reason':'CURRENT_ENGINE_NOT_READ','live_authority_granted_by_report':False}
    connection=None;sp=None;read_stage='selection'
    try:
        live,selection,consumer=_current_execution_paths(root)
        selected,sp=_current_document(selection,16384)
        digest=selected['selected_package_sha256']
        if type(digest)is not str or re.fullmatch('[0-9a-f]{64}',digest)is None:raise ValueError('CURRENT_SELECTION_DIGEST')
        result.update(selected_package_sha256=digest,selected_source=sp)
        read_stage='consumer_run'
        connection=_ri_readonly(consumer/'consumer.sqlite3')
        row=connection.execute('SELECT run_id,status,record FROM runs WHERE digest=?',(digest,)).fetchone()
        if row is None:raise ValueError('CURRENT_RUN_MISSING')
        rid,status_,raw=row;record=_ri_json(raw)
        if record.get('package_sha256')!=digest or record.get('run_id')!=rid or record.get('mode')!=('LIVE'if live else'DRYRUN'):raise ValueError('CURRENT_RECORD_BINDING')
        result.update(selected_run_id=rid,selected_consumer_status=status_)
        uid=selected['limits']['uid']
        if type(uid)is not int or not 0<uid<2**32:raise ValueError('CURRENT_PROCESS_UID')
        state_owners=(os.geteuid(),uid)
        base=consumer/digest
        read_stage='loaded_runtime'
        loaded,lp=_current_document(base/'state/loaded_runtime.json',50000,owners=state_owners)
        read_stage='guardian_heartbeat'
        heartbeat,hp=_current_document(base/'state/guardian_heartbeat.json',16384,owners=state_owners)
        read_stage='loaded_binding'
        for key in ('run_id','package_sha256','strategy_class','strategy_sha256','params_sha256'):
            if loaded.get(key)!=record.get(key)or loaded.get(key)is None:raise ValueError('CURRENT_LOADED_BINDING')
        if loaded.get('dry_run')is not(not live)or loaded.get('exchange_credentials_present')is not live:raise ValueError('CURRENT_MODE_CONFLICT')
        if (type(loaded.get('pid'))is not int or loaded['pid']<=0
            or type(loaded.get('process_start_ticks'))is not int or loaded['process_start_ticks']<=0
            or type(heartbeat.get('pid'))is not int or type(heartbeat.get('process_start_ticks'))is not int):
            raise ValueError('CURRENT_PROCESS_IDENTITY_MISSING')
        age=(observed-_ri_time(heartbeat['at'])).total_seconds()
        if (heartbeat.get('run_id')!=rid or not 0<=age<=30 or heartbeat.get('pid')!=loaded.get('pid')
            or heartbeat.get('process_start_ticks')!=loaded.get('process_start_ticks')):raise ValueError('CURRENT_HEARTBEAT_STALE_OR_IDENTITY')
        required=record.get('freqtrade_version_required');version=loaded.get('freqtrade_version')
        if type(version)is not str or re.fullmatch(r'20\d\d\.\d{1,2}',version)is None or required!=version:raise ValueError('CURRENT_LOADED_VERSION')
        engine_profile=record['execution_profile']['engine']
        profile_sha=record.get('execution_profile_sha256')
        sdk=engine_profile.get('sdk_sha256')
        python_sha=engine_profile.get('python_entry_sha256')
        if (type(profile_sha)is not str or re.fullmatch('[0-9a-f]{64}',profile_sha)is None
            or type(python_sha)is not str or re.fullmatch('[0-9a-f]{64}',python_sha)is None
            or type(sdk)is not dict or not sdk or any(type(k)is not str or type(v)is not str or re.fullmatch('[0-9a-f]{64}',v)is None for k,v in sdk.items())
            or type(engine_profile.get('image'))is not str or re.fullmatch(r'[A-Za-z0-9_./-]+@sha256:[0-9a-f]{64}',engine_profile['image'])is None
            or engine_profile.get('freqtrade_version')!=version
            or loaded.get('execution_profile_sha256')!=record.get('execution_profile_sha256')
            or loaded.get('engine_image')!=engine_profile.get('image')
            or loaded.get('sdk_sha256')!=engine_profile.get('sdk_sha256')
            or loaded.get('python_entry_sha256')!=engine_profile.get('python_entry_sha256')):
            raise ValueError('CURRENT_FROZEN_ENGINE_PROFILE_BINDING')
        read_stage='entry_gate'
        gate,gp=_current_document(base/'control/entry_gate.json',50000)
        if (gate.get('run_id')!=rid or gate.get('package_sha256')!=digest
            or not _ri_time(gate['observed_at'])<=observed<_ri_time(gate['valid_until'])
            or type(gate.get('account_gate'))is not dict or type(gate['account_gate'].get('live_enabled'))is not bool
            or type(gate.get('new_entries_allowed'))is not bool
            or type(heartbeat.get('new_entries_allowed'))is not bool
            or gate['new_entries_allowed']!=heartbeat['new_entries_allowed']):raise ValueError('CURRENT_GATE_BINDING')
        process=_current_process_identity(loaded,record,uid)
        read_stage='selection_recheck'
        _,selection_after=_current_document(selection,16384)
        if selection_after!=sp:raise ValueError('CURRENT_SELECTION_CHANGED_DURING_READ')
        result['selected_stable']=True
        result.update(status='LIVE_PROCESS_BOUND'if process is not None else 'LOADED_SOURCE_BOUND_FRESH_GUARDIAN',reason=None,required_version=required,
            loaded_source_version=version,run_id=rid,producer_id=record.get('producer_id'),package_sha256=digest,
            consumer_status=status_,source_reported_engine_image=loaded.get('engine_image'),
            process_binding=process,live_process_version=version if process is not None else None,
            new_entries_allowed=gate.get('new_entries_allowed'),reconciliation=gate.get('reconciliation'),
            execution_mode='LIVE'if live else'TEST',live_enabled=gate['account_gate']['live_enabled'],
            equity=gate.get('equity'),positions=gate.get('live_venue',{}).get('reconciliation',{}).get('venue_quantities'),
            day_halt=gate.get('day_halt'),drawdown_halt=gate.get('drawdown_halt'),
            sources={'selection':sp,'loaded':lp,'guardian':hp,'gate':gp},guardian_age_seconds=age)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error)as error:
        result.update(reason='CURRENT_ENGINE_SOURCE_OR_BINDING_UNAVAILABLE',error_class=type(error).__name__,
            read_failure_stage=read_stage)
        if sp is not None:
            try:result['selected_stable']=_current_document(selection,16384)[1]==sp
            except (OSError,ValueError,TypeError,KeyError):result['selected_stable']=False
    finally:
        if connection is not None:connection.close()
    return result


def _current_cutover(root, observed, *, work=None, inspect_unit=None):
    """Explain the existing R187 fence without refreshing or opening its gate."""
    import subprocess
    work=work or Path('/var/lib/quant-fabric-r51-engineering/candidates/r187-owner-coordinated-df6a8593')
    if not (work/'CUTOVER_IN_PROGRESS').exists():return {'status':'NOT_PRESENT'}
    result={'status':'UNKNOWN','observed_at':iso(observed),'reason':'CUTOVER_BINDING_UNAVAILABLE'}
    try:
        marker,mp=_current_document(work/'CUTOVER_IN_PROGRESS',16384)
        intent,ip=_current_document(work/'ADOPTION_INTENT.json',16384)
        held,hp=_current_document(work/'BEFORE_POST_PARENT_HELD.json',16384)
        switch,sp=_current_document(root/'09_configs/research_executor_v1/live_switch.json',16384)
        run= switch['run_id'];digest=switch['package_sha256']
        if (re.fullmatch('live-[0-9a-f]{32}',run)is None or marker.get('old')!=digest
            or intent.get('old_run')!=run or intent.get('old_package_sha256')!=digest
            or marker.get('source_commit')!=intent.get('source_commit')
            or not switch.get('manage_existing')or switch.get('phase')!='ON'
            or not all(held.get(k)is True for k in ('old_parent_stopped','old_child_retained','start_fence_armed'))
            or held.get('old_new_entries_allowed')is not False
            or not _ri_time(held['atUTC'])<=observed):raise ValueError('CUTOVER_RUN_CHANGED')
        if inspect_unit is None:
            def inspect_unit(unit):
                q=subprocess.run(['/usr/bin/systemctl','show',unit,'--property=ActiveState,MainPID'],
                    capture_output=True,text=True,timeout=3)
                if q.returncode:raise ValueError('CUTOVER_UNIT_UNAVAILABLE')
                return dict(line.split('=',1)for line in q.stdout.splitlines()if '='in line)
        parent=inspect_unit('qf-native-supervisor.service');child=inspect_unit('qf-native-'+run+'.service')
        if parent.get('ActiveState')!='inactive'or parent.get('MainPID')!='0'or child.get('ActiveState')!='active'or int(child.get('MainPID','0'))<=0:
            raise ValueError('CUTOVER_CURRENT_UNITS_CHANGED')
        gate,gp=_current_document(root/'14_ledgers/research_live_consumer_v1'/digest/'control/entry_gate.json',50000)
        if gate.get('run_id')!=run or gate.get('package_sha256')!=digest or gate.get('new_entries_allowed')is not False:
            raise ValueError('CUTOVER_GATE_CHANGED')
        stage='WAIT_MINI_HOST_ORIGINAL_PUBLICATION'
        if(work/'R187_EXACT_PUBLICATION_RECEIVED.json').exists():stage='PUBLICATION_RECORDED_WAIT_HUB_ADOPTION'
        elif(work/'R187_RESUME_R258_INTENT.json').exists():stage='R258_RESUME_RECORDED_WAIT_PUBLICATION'
        if _current_document(work/'CUTOVER_IN_PROGRESS',16384)[1]!=mp or _current_document(root/'09_configs/research_executor_v1/live_switch.json',16384)[1]!=sp:
            raise ValueError('CUTOVER_CHANGED_DURING_READ')
        result.update(status='ORIGINAL_CUTOVER_HOLD_BOUND',reason=None,run_id=run,stage=stage,
            hold_started_at=held['atUTC'],gate_observed_at=gate.get('observed_at'),gate_valid_until=gate.get('valid_until'),
            parent=parent,child=child,next_action='按#233当前唯一行动卡续原Host/签包回执及同digest采用，不重启旧Parent',
            sources={'marker':mp,'intent':ip,'held':hp,'switch':sp,'gate':gp})
    except(OSError,ValueError,TypeError,KeyError,subprocess.TimeoutExpired)as error:result.update(error_class=type(error).__name__)
    return result


def _owner_test_archive(path, scratch, status):
    """Read an unmounted TEST ledger and its WAL from its original state image."""
    import subprocess

    image = path.parent.parent/'state.ext4'
    if (status == 'PREPARED' and not (path.parent/'loaded_runtime.json').exists()
            and (not image.exists() or os.path.ismount(path.parent))):
        return None

    def command(args, stdout=subprocess.PIPE):
        try:
            return subprocess.run(args, stdout=stdout, stderr=subprocess.PIPE,
                                  check=True, timeout=5, env={'LC_ALL': 'C'})
        except subprocess.SubprocessError as exc:
            raise ValueError('TEST_ARCHIVE_READ') from exc

    def signature():
        st = image.lstat()
        if (image.resolve() != image or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                or st.st_uid != os.geteuid() or st.st_mode & 0o022 or not 0 < st.st_size <= 134217728
                or os.path.ismount(path.parent) or command(['/usr/sbin/losetup', '-j', str(image)]).stdout):
            raise ValueError('TEST_ARCHIVE_SOURCE_OR_MOUNT')
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    def file_size(name):
        probe = command(['/usr/sbin/debugfs', '-R', 'stat /'+name, str(image)])
        if b'File not found' in probe.stderr and not probe.stdout:
            return None
        if not re.search(rb'(?m)^Inode: +\d+ +Type: regular', probe.stdout):
            raise ValueError('TEST_ARCHIVE_FILE_TYPE')
        size = re.search(rb'\bSize: (\d+)', probe.stdout)
        if size is None or int(size[1]) > 134217728:
            raise ValueError('TEST_ARCHIVE_FILE_SIZE')
        return int(size[1])

    before = signature()
    size = file_size(path.name)
    if size is None:
        if status == 'PREPARED' and file_size('loaded_runtime.json') is None and signature() == before:
            return None
        raise ValueError('TEST_ARCHIVE_TRADE_LEDGER_MISSING')
    for name, expected in ((path.name, size), (path.name+'-wal', file_size(path.name+'-wal'))):
        if expected is None or expected == 0:
            continue
        target = scratch/name
        with target.open('xb') as stream:
            command(['/usr/sbin/debugfs', '-R', 'cat /'+name, str(image)], stdout=stream)
        if target.stat().st_size != expected:
            raise ValueError('TEST_ARCHIVE_FILE_CHANGED')
    if signature() != before:
        raise ValueError('TEST_ARCHIVE_IMAGE_CHANGED')
    return image


def _owner_venue_original(receipt, endpoint):
    """Read the already retained response body, never a quote or network source."""
    import base64
    found = None
    for source in receipt['sources']:
        if source['endpoint'] != endpoint:continue
        raw = base64.b64decode(source['body_base64'],validate=True)
        if (len(raw) != source['bytes'] or len(raw) > 4_000_000
                or hashlib.sha256(raw).hexdigest() != source['sha256']):
            raise ValueError('MONEY_VENUE_SOURCE_CHANGED')
        value = _ri_json(raw,limit=4_000_000)
        if found is not None and value != found:raise ValueError('MONEY_VENUE_SOURCE_CONFLICT')
        found = value  # Repeated identical source receipts do not add another fill.
    if found is None:raise ValueError('MONEY_VENUE_SOURCE_MISSING')
    return found


def _owner_live_round_cost(consumer, db, record, trade, seen_fills):
    """One native closed trade, joined to original paid USDT fills/funding."""
    from decimal import Decimal, InvalidOperation
    def number(value):
        if type(value) not in (str,int,float):raise ValueError('MONEY_VENUE_NUMBER')
        try:value = Decimal(str(value))
        except InvalidOperation:raise ValueError('MONEY_VENUE_NUMBER')from None
        if not value.is_finite() or abs(value) >= Decimal('1e100'):raise ValueError('MONEY_VENUE_NUMBER')
        return value
    tid,pair,native_funding = trade
    run = record['run_id'];symbol = pair.split('/')[0]+'USDT'
    if type(tid) is not int or tid <= 0 or not run or re.fullmatch('[A-Z0-9]+/USDT:USDT',pair) is None:
        raise ValueError('MONEY_VENUE_TRADE_BINDING')
    fills = {};orders = set();balance = Decimal(0);fees = gross = Decimal(0)
    for oid,ft_pair,filled in db.execute('SELECT order_id,ft_pair,filled FROM orders WHERE ft_trade_id=?',(tid,)):
        oid = str(oid)
        if ft_pair != pair or re.fullmatch('[0-9]{1,32}',oid)is None:raise ValueError('MONEY_VENUE_ORDER_BINDING')
        if oid in orders:continue
        orders.add(oid)
        row = consumer.execute('SELECT body FROM live_venue_orders_v1 WHERE pair=? AND order_id=?',(pair,oid)).fetchone()
        if row is None:raise ValueError('MONEY_VENUE_ORDER_MISSING')
        receipt = _ri_json(row[0],limit=4_000_000);order = receipt['order']
        if (receipt['complete'] is not True or str(order['orderId']) != oid or order['symbol'] != symbol
                or order['status'] not in ('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')
                or _owner_venue_original(receipt,'/fapi/v1/order') != order
                or _owner_venue_original(receipt,'/fapi/v1/userTrades') != receipt['fills']
                or len(receipt['fills']) >= 1000):raise ValueError('MONEY_VENUE_ORDER_INCOMPLETE')
        unique = {}
        for fill in receipt['fills']:
            if type(fill['id'])not in(int,str)or re.fullmatch('[0-9]{1,32}',str(fill['id']))is None:raise ValueError('MONEY_VENUE_FILL_BINDING')
            key = (pair,str(int(fill['id'])))
            if (str(fill['orderId']) != oid or fill['symbol'] != symbol or fill['side'] != order['side']
                    or type(fill['time']) is not int or fill['time'] < 0
                    or fill['commissionAsset'] != 'USDT' or number(fill['qty']) <= 0
                    or number(fill['price']) <= 0 or number(fill['commission']) < 0):
                raise ValueError('MONEY_VENUE_FILL_BINDING')
            if key in unique and unique[key] != fill:raise ValueError('MONEY_VENUE_FILL_CONFLICT')
            unique[key] = fill
        quantity = sum((number(f['qty'])for f in unique.values()),Decimal(0))
        if abs(quantity-number(order['executedQty'])) > Decimal('.00000001') or abs(quantity-number(filled)) > Decimal('.00000001'):
            raise ValueError('MONEY_VENUE_PARTIAL_FILL')
        for key,fill in unique.items():
            if key in fills or key in seen_fills:raise ValueError('MONEY_VENUE_FILL_REUSED')
            if fill['side'] not in ('BUY','SELL'):raise ValueError('MONEY_VENUE_FILL_BINDING')
            balance += number(fill['qty'])*(1 if fill['side']=='BUY'else -1)
            fees += number(fill['commission']);gross += number(fill['realizedPnl']);fills[key] = fill
    if not fills or abs(balance) > Decimal('.00000001'):raise ValueError('MONEY_VENUE_ROUND_INCOMPLETE')
    seen_fills.update(fills)
    result = dict(fees=fees,funding=None,net_profit=None)
    try:
        row = consumer.execute('SELECT body FROM live_funding_v1 WHERE run_id=? AND trade_id=?',(run,tid)).fetchone()
        if row is None:raise ValueError('MONEY_VENUE_FUNDING_MISSING')
        funding = _ri_json(row[0],limit=4_000_000)
        first,last = min(f['time']for f in fills.values()),max(f['time']for f in fills.values())
        if (funding['complete'] is not True or funding['native_agrees'] is not True or funding['currency'] != 'USDT'
                or funding['basis'] != 'EXCHANGE_INCOME_HISTORY_AT_COLLECTION'
                or type(funding['start_time'])is not int or type(funding['end_time'])is not int
                or funding['start_time'] != first or funding['end_time'] != last):raise ValueError('MONEY_VENUE_FUNDING_BINDING')
        incomes = _owner_venue_original(funding,'/fapi/v1/income')
        if type(incomes) is not list or len(incomes) >= 1000:raise ValueError('MONEY_VENUE_FUNDING_INCOMPLETE')
        total = Decimal(0);income_ids = set()
        for income in incomes:
            if (income['symbol'] != symbol or income['incomeType'] != 'FUNDING_FEE' or income['asset'] != 'USDT'
                    or type(income['time']) is not int or not first <= income['time'] <= last):raise ValueError('MONEY_VENUE_FUNDING_BINDING')
            identity = json.dumps(income,sort_keys=True,separators=(',',':'))
            if identity in income_ids:raise ValueError('MONEY_VENUE_FUNDING_DUPLICATE')
            income_ids.add(identity);total += number(income['income'])
        if abs(total-number(funding['amount'])) > Decimal('.00000001') or abs(total-number(native_funding)) > Decimal('.00000001'):
            raise ValueError('MONEY_VENUE_FUNDING_DISAGREES')
        result.update(funding=total,net_profit=gross-fees+total)
    except (ValueError,TypeError,KeyError,sqlite3.Error)as error:result['reason'] = str(error)[:100]
    return result


def _owner_retired_money_missing(root, connection, digest, status_, raw, engine):
    """Only a complete retained retirement can exclude one historical run."""
    run = None
    try:
        run = _ri_json(raw).get('run_id')
        if status_ != 'STOPPED' or type(run) is not str or re.fullmatch('live-[0-9a-f]{32}',run) is None:
            raise ValueError('MONEY_RETIREMENT_NOT_STOPPED_BOUND_RUN')
        path = root/'09_configs/research_executor_v1/native_live_runtime.json'
        if (type(engine) is not dict or engine.get('selected_stable') is not True
                or engine.get('selected_source',{}).get('path') != str(path)
                or type(engine.get('selected_run_id')) is not str
                or re.fullmatch('live-[0-9a-f]{32}',engine['selected_run_id']) is None
                or type(engine.get('selected_package_sha256')) is not str
                or re.fullmatch('[0-9a-f]{64}',engine['selected_package_sha256']) is None
                or run == engine['selected_run_id'] or digest == engine['selected_package_sha256']):
            raise ValueError('MONEY_RETIREMENT_NOT_PROVEN_NONCURRENT')
        _, selection = _current_document(path,16384)
        if selection != engine['selected_source']:raise ValueError('MONEY_RETIREMENT_SELECTION_CHANGED')
        # The release builder must bind this to the UNCHANGED backup implementation.
        # No installed-module fallback, absence heuristic or duplicate protocol body.
        reader = globals().get('_owner_retired_missing_reader')
        pin = globals().get('_owner_retirement_reader_pin')
        if (not callable(reader) or pin != {'bytes':109780,
                'sha256':'5d88d9160ea4f4b9fc7bd513899bcb50282f265230b597916637aa6fee475bd3'}):
            raise ValueError('MONEY_RETIREMENT_READER_NOT_BOUND')
        bound = reader(root,connection,run,digest)
        if bound.get('status') != 'STOPPED' or bound.get('run_id') != run or bound.get('package_sha256') != digest:
            raise ValueError('MONEY_RETIREMENT_BINDING')
        if _current_document(path,16384)[1] != selection:raise ValueError('MONEY_RETIREMENT_SELECTION_CHANGED')
        return dict(status='NOT_APPLICABLE',reason='HISTORICAL_COMPLETE_NEVER_LOADED_RETIREMENT',
            run_id=run,package_sha256=digest,record_sha256=bound['record_sha256'],
            retirement_packet={k:bound['packet'][k]for k in ('bytes','sha256')},
            selection=selection,reader=pin)
    except (OSError,RuntimeError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error)as error:
        return dict(status='UNKNOWN',run_id=run,package_sha256=digest,
            reason=str(error)[:100],error_class=type(error).__name__)


class _OwnerMoneyConsumer:
    """Debit the LIVE consumer budget only while that SQLite handle is working."""

    class Rows:
        def __init__(self, owner, cursor):
            self.owner = owner
            self.cursor = cursor

        def __iter__(self):
            return self

        def __next__(self):
            return self.owner._sql(next, self.cursor)

        def fetchone(self):
            return self.owner._sql(self.cursor.fetchone)

    def __init__(self, path):
        from time import monotonic

        self._clock = monotonic
        self._elapsed = 0.0
        self._active_at = None
        self._checkpoints = 0
        self._connection = _ri_readonly(path)
        # Retain the normal 2s and 2M VM-instruction bounds. The outer report
        # timeout still covers filesystem work and individual trade databases.
        self._connection.set_progress_handler(self._stop, 1000)

    def _stop(self):
        self._checkpoints += 1
        elapsed = self._elapsed + (self._clock() - self._active_at)
        return int(self._checkpoints > 2000 or elapsed > 2)

    def _sql(self, operation, *args):
        self._active_at = self._clock()
        try:
            return operation(*args)
        finally:
            self._elapsed += self._clock() - self._active_at
            self._active_at = None

    def execute(self, sql, parameters=()):
        return self.Rows(self, self._sql(self._connection.execute, sql, parameters))

    def close(self):
        self._connection.close()


def _owner_daily_money(root, mode, start, end, engine=None):
    """Recorded fills and closed-round costs, streamed across actual native runs."""
    from contextlib import ExitStack, closing
    from tempfile import TemporaryDirectory

    consumer=root/'14_ledgers'/('research_consumer_v1'if mode=='TEST'else'research_live_consumer_v1')
    result={'status':'UNKNOWN','filled_orders':None,'closed_rounds':None,'fees':None,
        'funding':None,'net_profit':None,'source':str(consumer), 'databases':[],
        'cost_scope':'ROUNDS_CLOSED_IN_WINDOW_NET_ALREADY_INCLUDES_FEES_AND_FUNDING'}
    connection=None;totals=[0,0,0.0,0.0,0.0];seen=False
    live_totals={k:0 for k in ('fees','funding','net_profit')};coverage={k:0 for k in live_totals}
    gaps=[];seen_fills=set();counts_complete=True;retired=[]
    try:
        path = consumer/'consumer.sqlite3'
        connection = _OwnerMoneyConsumer(path) if mode == 'LIVE' else _ri_readonly(path)
        for digest,status_,raw in connection.execute('SELECT digest,status,record FROM runs ORDER BY digest'):
            record=_ri_json(raw)
            if record.get('mode')!=('DRYRUN'if mode=='TEST'else'LIVE'):continue
            if re.fullmatch('[0-9a-f]{64}',digest)is None or record.get('package_sha256')!=digest:raise ValueError('MONEY_RUN_BINDING')
            path=consumer/digest/'state'/('trades.dryrun.sqlite'if mode=='TEST'else'trades.live.sqlite')
            source=path
            with ExitStack() as stack:
                if not path.exists():
                    if mode=='TEST':
                        scratch=Path(stack.enter_context(TemporaryDirectory(prefix='qf-report-test-')))
                        source=_owner_test_archive(path,scratch,status_)
                        if source is None:continue
                        path=scratch/path.name
                    else:
                        classification=_owner_retired_money_missing(root,connection,digest,status_,raw,engine)
                        if classification['status']=='NOT_APPLICABLE':retired.append(classification);continue
                        counts_complete=False;gaps.append(dict(package_sha256=digest,run_id=classification['run_id'],
                            reason='MONEY_TRADE_DATABASE_MISSING',retirement_classification=classification));continue
                db=stack.enter_context(closing(_ri_readonly(path)))
                if db.execute('SELECT 1 FROM orders WHERE filled>0 AND julianday(order_filled_date) IS NULL LIMIT 1').fetchone():raise ValueError('MONEY_UNDATED_FILL')
                if mode=='LIVE'and db.execute('SELECT 1 FROM trades WHERE is_open=0 AND julianday(close_date) IS NULL LIMIT 1').fetchone():raise ValueError('MONEY_UNDATED_CLOSE')
                count=db.execute('SELECT COUNT(*) FROM orders WHERE filled>0 AND julianday(order_filled_date)>=julianday(?) AND julianday(order_filled_date)<julianday(?)',(start,end)).fetchone()[0]
                totals[0]+=count
                closed=db.execute('SELECT COUNT(*) FROM trades WHERE is_open=0 AND julianday(close_date)>=julianday(?) AND julianday(close_date)<julianday(?)',(start,end)).fetchone()[0]
                totals[1]+=closed;seen=True;result['databases'].append(str(source))
                if mode=='LIVE':
                    try:
                        rows=db.execute('SELECT id,pair,funding_fees FROM trades WHERE is_open=0 AND julianday(close_date)>=julianday(?) AND julianday(close_date)<julianday(?)',(start,end))
                        for trade in rows:
                            try:cost=_owner_live_round_cost(connection,db,record,trade,seen_fills)
                            except (ValueError,TypeError,KeyError,sqlite3.Error)as error:cost={'reason':str(error)[:100]}
                            for key in live_totals:
                                if cost.get(key)is not None:live_totals[key]+=cost[key];coverage[key]+=1
                            if cost.get('reason'):gaps.append(dict(package_sha256=digest,trade_id=trade[0],reason=cost['reason']))
                    except sqlite3.Error as error:gaps.append(dict(package_sha256=digest,reason=str(error)[:100]))
                    continue
                rows=db.execute('SELECT fee_open_cost,fee_open_currency,fee_close_cost,fee_close_currency,funding_fees,close_profit_abs FROM trades WHERE is_open=0 AND julianday(close_date)>=julianday(?) AND julianday(close_date)<julianday(?)',(start,end))
                for a,ac,b,bc,funding,net in rows:
                    values=(a+b if type(a)in(int,float)and type(b)in(int,float)and ac==bc=='USDT'else None,funding,net)
                    for i,value in enumerate(values,2):
                        if mode=='LIVE' or type(value)not in(int,float)or not(-1e100<value<1e100):totals[i]=None
                        elif totals[i]is not None:totals[i]+=value
        if not seen:raise ValueError('MONEY_NO_EXECUTED_LEDGER')
        result.update(status='READ',**dict(zip(('filled_orders','closed_rounds','fees','funding','net_profit'),totals)))
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error)as error:
        counts_complete=False
        result.update(reason=str(error)[:100],error_class=type(error).__name__)
    finally:
        if connection is not None:connection.close()
    if mode=='LIVE':
        result.update(known_costs={k:str(v)if coverage[k]else None for k,v in live_totals.items()},
            covered_rounds=coverage,cost_gaps=gaps,never_loaded_not_applicable=retired,cost_basis='EXCHANGE_FILLS_MINUS_USDT_COMMISSION_PLUS_FUNDING')
        for key in live_totals:
            result[key]=str(live_totals[key])if seen and counts_complete and coverage[key]==totals[1]else None
        if not counts_complete:
            result.update(status='UNKNOWN',filled_orders=None,closed_rounds=None)
            result.setdefault('reason','MONEY_TRADE_DATABASE_MISSING')
        if gaps:result['cost_reason']='VENUE_COST_COVERAGE_INCOMPLETE'
    return result


def _comment_report_intervals(path, window_start, window_end, observed):
    """Completed GitHub publication gaps, never host availability or human activity."""
    roles=('Main','dot','Claude现场','Claude云审')
    result={'status':'UNKNOWN','source':str(path),'roles':{},'window_complete':False}
    try:
        doc,pin=_current_document(path,1024*1024)
        if type(doc)is not dict or doc.get('schema')!='qf.comment-report-times.v1':raise ValueError('COMMENT_TIMES_SCHEMA')
        start,end,now=map(_ri_time,(window_start,window_end,observed))
        captured=_ri_time(doc['captured_at'])
        if captured>now or end<=start:raise ValueError('COMMENT_TIMES_OBSERVATION')
        stop=min(end,now,captured)
        if stop<start:raise ValueError('COMMENT_TIMES_BEFORE_WINDOW')
        unique={};bad=0
        for row in doc['comments']:
            try:
                ident=row['id'];when=_ri_time(row['created_at']);role=row['role']
                if type(ident)is not int or ident<=0 or role not in roles:raise ValueError('COMMENT_ROW')
                if when<=stop and when<end:unique.setdefault(ident,(when,role))
            except (KeyError,ValueError,TypeError):bad+=1
        for role in roles:
            events=sorted((when,ident)for ident,(when,actor)in unique.items()if actor==role)
            pairs=[((right[0]-left[0]).total_seconds(),left[1],right[1])
                   for left,right in zip(events,events[1:])if start<=right[0]<end]
            maximum=max(pairs,default=None)
            result['roles'][role]={'reports_in_window':sum(start<=t<end for t,_ in events),
                'completed_intervals':len(pairs),'max_completed_gap_seconds':maximum[0]if maximum else None,
                'max_gap_comment_ids':list(maximum[1:])if maximum else [],
                'last_report_at':events[-1][0].isoformat()if events else None,
                'since_last_report_seconds':(stop-events[-1][0]).total_seconds()if events else None}
        result.update(status='OBSERVED_COMMENTS_ONLY',source_pin=pin,source_captured_at=doc['captured_at'],
            covered_through=stop.isoformat(),window_complete=stop==end and doc.get('complete_listing')is True and bad==0,
            invalid_rows=bad,offline_duration='UNKNOWN',role_basis=doc.get('role_basis'))
    except (OSError,ValueError,TypeError,KeyError)as error:
        result.update(reason=type(error).__name__)
    return result


def _owner_scale_markdown(report,current,view,test_draft):
    """A short QQ view of the unchanged sealed sources, not a new metric."""
    from datetime import timezone, timedelta
    def text(v):return str('UNKNOWN'if v is None else v).replace('\n',' ').replace('\r',' ')[:200]
    def jst(v, form='%m/%d %H:%M JST'):
        return _ri_time(v).astimezone(timezone(timedelta(hours=9))).strftime(form)if v else 'UNKNOWN'
    scale=current['owner_scale_v1'];engine=current['engine'];feedback=current['feedback']
    try:generated=jst(report.get('generated_at'),'%m/%d %H:%M:%S JST')
    except (TypeError,ValueError,OverflowError):generated='UNKNOWN'
    lines=['Quant Fabric日报｜程序来源 Hub日报程序｜原日报 '+text(report.get('report_id'))+
        '｜生成 '+generated+'｜排程 '+jst(report['scheduled_at'])+'｜统计 '+jst(view['window']['start'])+' → '+jst(view['window']['end'])]
    if test_draft:lines.append('测试样稿，未自然封口/投递。')
    money=[]
    for mode,label in(('LIVE','实盘'),('TEST','模拟TEST')):
        m=scale[mode]
        part=(label+'：成交 '+text(m['filled_orders'])+' 单，平仓 '+text(m['closed_rounds'])+
            ' 回合，费用 '+text(m['fees'])+'，资金费 '+text(m['funding'])+'，全日净额 '+text(m['net_profit'])+' USDT')
        if mode=='LIVE'and any(m.get('covered_rounds',{}).values()):
            k=m['known_costs'];c=m['covered_rounds']
            part+='；已核小计：费用 '+text(k['fees'])+'（'+str(c['fees'])+'回合），资金费 '+text(k['funding'])+'（'+str(c['funding'])+'回合），净额 '+text(k['net_profit'])+'（'+str(c['net_profit'])+'回合）'
        money.append(part)
    lines.append('G1｜'+'。'.join(money)+'。成本归当窗平仓回合，净额已含手续费及资金费；小计不代全日或账户权益净变动，缺证不补零。')
    reconcile=engine.get('reconciliation')if engine.get('execution_mode')=='LIVE'else None
    running=('运行｜实盘对账 '+text(reconcile)+'；Hub实载 '+text(engine.get('live_process_version'))+
        '（进程观察 '+jst(engine.get('source_observed_at'))+'）；Mini实载 UNKNOWN（缺直接进程原件）')
    if engine.get('selected_package_sha256'):
        running+='；'+('配置已选'if engine.get('selected_stable')is True else'配置选中未核稳')+'，选中不等于加载'
    if engine.get('read_failure_stage'):
        running+='；读取失败 '+text(engine['read_failure_stage'])+'/'+text(engine.get('error_class'))+'（详情见原JSON）'
    cutover=current.get('cutover',{})
    if cutover.get('status')=='ORIGINAL_CUTOVER_HOLD_BOUND':
        stages={'WAIT_MINI_HOST_ORIGINAL_PUBLICATION':'等待Mini原交付',
            'PUBLICATION_RECORDED_WAIT_HUB_ADOPTION':'交付已记，待Hub采用',
            'R258_RESUME_RECORDED_WAIT_PUBLICATION':'接续已记，待交付'}
        running+='；换包自 '+jst(cutover['hold_started_at'])+' 暂停新开，旧父进程已停、子进程仍管存量，'+stages.get(cutover['stage'],text(cutover['stage']))+'；本报不改门禁，不把旧门禁观测当作当前对账'
    elif cutover.get('status')=='UNKNOWN':
        running+='；换包 UNKNOWN（原等待与当前节点未绑定，不推断故障或准新开）'
    lines.append(running+'。')
    intervals=current.get('report_intervals',{});gaps=[]
    for role in('Main','dot','Claude现场','Claude云审'):
        seconds=intervals.get('roles',{}).get(role,{}).get('max_completed_gap_seconds')
        gaps.append(role+' '+('UNKNOWN'if seconds is None else str(round(seconds/3600,2))+'h'))
    lines.append('O1｜人手动作/转话/最长掉线/首阻停留 UNKNOWN：缺操作者动作ID、原消息、连续存活及首坏样本；不能报零。评论最长回报间隔（非掉线）：'+'；'.join(gaps)+'；覆盖至 '+jst(intervals.get('covered_through'))+'，完整统计窗 '+text(intervals.get('window_complete'))+'。')
    lines.append('G2｜闭环轮数 UNKNOWN（缺同一反馈ID的Mini决定及后继实跑）；MATCH/MISMATCH UNKNOWN/UNKNOWN（缺Mini同窗回放结果）；改进数 UNKNOWN（缺已采用版本的可比后效）。反馈游标 '+text(feedback.get('cursor'))+'／待交 '+text(feedback.get('pending_events'))+'；ACK只证交接。')
    lines.append('研究与原件｜新增有效试验/成熟预测/晋级候选/Mini磁盘净增 UNKNOWN（缺Mini同窗原件，Hub收件不代产出）。原日报 '+text(report.get('report_id'))+'：源索引、逐项缺证、历史分类及校验值保留在同一封口JSON；UNKNOWN表示缺证，技术运行与经济资格分记。')
    return '\n'.join(lines)+'\n'


_capacity_collect_research_operating_v1=collect_research_operating_v1

def collect_research_operating_v1(root, **kwargs):
    root=Path(root).resolve();capacity,capacity_source=_current_capacity(root)
    kwargs['result_capacity']=capacity if capacity is not None else False
    # The base reader is explicitly simulation-only. Current engine selection
    # is observed separately and may be unavailable or select LIVE.
    if kwargs.get('consumer_db') is None:
        kwargs['consumer_db']=root/'14_ledgers/research_consumer_v1/consumer.sqlite3'
    view=_capacity_collect_research_operating_v1(root,**kwargs)
    observed=_ri_time(view['observed_at'])
    from datetime import datetime, timezone
    # Statistics may take seconds; a newer heartbeat is not a future process.
    # Freeze its own read time without relabeling the statistical cutoff.
    engine_observed=datetime.now(timezone.utc)
    engine=_current_engine(root,engine_observed)
    engine['source_observed_at']=engine_observed.isoformat().replace('+00:00','Z')
    receipts=view['research_result_receipts']
    current={'schema':'current_mini_hub_report_v1','observed_at':view['observed_at'],
        'actor':CURRENT_ACTOR,'capacity':capacity_source,
        'results':{'status':receipts['status']if capacity is not None else 'UNKNOWN',
            'per_identity':receipts.get('per_identity',{})if capacity is not None else{},
            'receipt_is_economic_qualification':False,'global_trial_denominator':'UNKNOWN'},
        'feedback':_current_feedback(root,observed,capacity)if capacity is not None else {'status':'UNKNOWN','reason':'CAPACITY_NOT_BOUND'},
        'engine':engine,'cutover':_current_cutover(root,engine_observed),'report_intervals':_comment_report_intervals(
            Path('/var/lib/quant-fabric-r51-engineering/COMMENT_REPORT_TIMES.json'),
            view['window']['start'],view['window']['end'],view['observed_at']),
        'Mini_runtime_version':'UNKNOWN_NO_DIRECT_MINI_PROCESS_SOURCE',
        'Mini_online':'UNKNOWN_RECEIPT_RECENCY_IS_NOT_HEARTBEAT',
        'owner_scale_v1':{m:_owner_daily_money(root,m,view['window']['start'],view['window']['end'],engine)for m in('LIVE','TEST')}}
    view['current_mini_hub_v1']=current
    view.pop('projection_sha256',None);view['projection_sha256']=hashlib.sha256(_ri_dump(view)).hexdigest()
    return view


def _current_source_scopes(result):
    workers = result['source_watermarks'].get('workers', {})
    if workers.get('reason') == 'RETIRED_WINDOWS_CURRENT_SOURCE_NOT_READ':
        result['retired_source_watermarks'] = {'workers':dict(workers)}
        workers.update(status='NOT_APPLICABLE', reason='RETIRED_WINDOWS_SOURCE_NOT_CURRENT_MINI',
            scope='LEGACY_WINDOWS_SOURCE_ONLY', read_attempted=False, current_worker_claim=False)
        result['gaps'] = [g for g in result['gaps'] if not (
            g.get('source') == 'workers' and g.get('reason') == 'RETIRED_WINDOWS_CURRENT_SOURCE_NOT_READ')]
    result['current_state']['research_supply_scope'] = {
        'legacy_hub_source':'research_supply',
        'current_receipt_observations':'current_mini_hub_v1',
        'receipts_prove_active_research_or_online':False}
    # Preserve canonical, optional and global UNKNOWN coverage. In particular,
    # a disabled old source is not a replacement for Cloud/native event providers.
    result['source_identity'] = digest(result['source_watermarks'])
    return result


_previous_research_renderer=render_research_operating_v1

def render_research_operating_v1(report, *, test_draft=False, frontpage=False):
    view=report['research_operating_v1'];current=view.get('current_mini_hub_v1')
    if current is None:return _previous_research_renderer(report,test_draft=test_draft,frontpage=frontpage)
    copied=_ri_json(_ri_dump(view),limit=2_000_000);digest=copied.pop('projection_sha256',None)
    if current.get('schema')!='current_mini_hub_report_v1'or hashlib.sha256(_ri_dump(copied)).hexdigest()!=digest:raise ValueError('CURRENT_REPORT_VIEW_BINDING')
    if current.get('owner_scale_v1')is not None:
        return _owner_scale_markdown(report,current,view,test_draft)
    def text(x):return str('UNKNOWN'if x is None else x).replace('\n',' ').replace('\r',' ')[:180]
    stats=current['results']['per_identity'];actor=stats.get(CURRENT_ACTOR,{})
    feedback=current['feedback'];engine=current['engine']
    lines=['研究工蜂一号／Hub：当前观察 '+text(current['observed_at'])+'；日统计窗 '+text(view['window']['start'])+'→'+text(view['window']['end'])+' [start,end)。']
    if test_draft:lines.append('测试样稿；不代自然封口、发送或验收。')
    lines += ['1．research-01首收结果：当前累计='+text(actor.get('accepted_total_as_of_observed'))+'；本日窗首收='+text(actor.get('window_first_received'))+'；来源='+text(current['results']['status'])+'。首收不代有效试验或经济合格。',
        '2．历史身份结果单列：'+text(stats.get('local-01-qfthin',{}).get('accepted_total_as_of_observed'))+'；旧分母保留；跨身份试验去重及全局试验分母UNKNOWN。',
        '3．Hub已载版本='+text(engine.get('loaded_source_version'))+'；记录要求='+text(engine.get('required_version'))+'；活进程版本='+text(engine.get('live_process_version'))+'；来源='+text(engine.get('status'))+'。',
        '   同回合run='+text(engine.get('run_id'))+'；对账='+text(engine.get('reconciliation'))+'；允许新开仓='+text(engine.get('new_entries_allowed'))+'。',
        '   环境='+text(engine.get('execution_mode'))+'；开关读回='+text(engine.get('live_enabled'))+'；'+('交易所权益='if engine.get('execution_mode')=='LIVE'else'模拟权益=')+text(engine.get('equity'))+' USDT；持仓='+text(engine.get('positions'))+'；日亏/回撤停新开='+text(engine.get('day_halt'))+'/'+text(engine.get('drawdown_halt'))+'。',
        '4．反馈：Hub持久ACK游标='+text(feedback.get('cursor'))+'；待交事件='+text(feedback.get('pending_events'))+'；来源='+text(feedback.get('status'))+'。ACK不代本地后效/G2。',
        '5．Mini实际运行版本及在线状态待直接机器源；不使用旧Windows心跳或默认CLI。容量来源='+text(current['capacity']['status'])+'。',
        '首阻/下一步：'+text(view.get('first_blocker'))+'／'+text(view.get('next_action'))+'。技术观察与经济资格分判。',
        '原日报ID '+text(report.get('report_id'))+'；此当前视图不改历史封口或已发MAIN。']
    rendered='\n'.join(lines)+'\n'
    if len(rendered)>3900:raise ValueError('CURRENT_RENDER_BOUND')
    return rendered
