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
    connection=None
    try:
        live,selection,consumer=_current_execution_paths(root)
        selected,sp=_current_document(selection,16384)
        digest=selected['selected_package_sha256']
        if type(digest)is not str or re.fullmatch('[0-9a-f]{64}',digest)is None:raise ValueError('CURRENT_SELECTION_DIGEST')
        connection=_ri_readonly(consumer/'consumer.sqlite3')
        row=connection.execute('SELECT run_id,status,record FROM runs WHERE digest=?',(digest,)).fetchone()
        if row is None:raise ValueError('CURRENT_RUN_MISSING')
        rid,status_,raw=row;record=_ri_json(raw)
        if record.get('package_sha256')!=digest or record.get('run_id')!=rid or record.get('mode')!=('LIVE'if live else'DRYRUN'):raise ValueError('CURRENT_RECORD_BINDING')
        uid=selected['limits']['uid']
        if type(uid)is not int or not 0<uid<2**32:raise ValueError('CURRENT_PROCESS_UID')
        state_owners=(os.geteuid(),uid)
        base=consumer/digest
        loaded,lp=_current_document(base/'state/loaded_runtime.json',50000,owners=state_owners)
        heartbeat,hp=_current_document(base/'state/guardian_heartbeat.json',16384,owners=state_owners)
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
        gate,gp=_current_document(base/'control/entry_gate.json',50000)
        if (gate.get('run_id')!=rid or gate.get('package_sha256')!=digest
            or not _ri_time(gate['observed_at'])<=observed<_ri_time(gate['valid_until'])
            or type(gate.get('account_gate'))is not dict or type(gate['account_gate'].get('live_enabled'))is not bool
            or type(gate.get('new_entries_allowed'))is not bool
            or type(heartbeat.get('new_entries_allowed'))is not bool
            or gate['new_entries_allowed']!=heartbeat['new_entries_allowed']):raise ValueError('CURRENT_GATE_BINDING')
        process=_current_process_identity(loaded,record,uid)
        _,selection_after=_current_document(selection,16384)
        if selection_after!=sp:raise ValueError('CURRENT_SELECTION_CHANGED_DURING_READ')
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
        result.update(reason='CURRENT_ENGINE_SOURCE_OR_BINDING_UNAVAILABLE',error_class=type(error).__name__)
    finally:
        if connection is not None:connection.close()
    return result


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
    receipts=view['research_result_receipts']
    current={'schema':'current_mini_hub_report_v1','observed_at':view['observed_at'],
        'actor':CURRENT_ACTOR,'capacity':capacity_source,
        'results':{'status':receipts['status']if capacity is not None else 'UNKNOWN',
            'per_identity':receipts.get('per_identity',{})if capacity is not None else{},
            'receipt_is_economic_qualification':False,'global_trial_denominator':'UNKNOWN'},
        'feedback':_current_feedback(root,observed,capacity)if capacity is not None else {'status':'UNKNOWN','reason':'CAPACITY_NOT_BOUND'},
        'engine':_current_engine(root,observed),'Mini_runtime_version':'UNKNOWN_NO_DIRECT_MINI_PROCESS_SOURCE',
        'Mini_online':'UNKNOWN_RECEIPT_RECENCY_IS_NOT_HEARTBEAT'}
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
