"""Compute isolated original-expression history needs; no publication or grant."""
HOUR_MS=3600000
DAY_MS=24*HOUR_MS


def required(spec):
    """Use the original AST/lookback and closed-bar activity convention."""
    import alpha_factory as A
    if type(spec)is not dict or type(spec.get('expression'))is not str:
        raise ValueError('expression_preheat_spec')
    expression=spec['expression'];node=A.parse(expression);lookback=A.lookback(node)
    if type(lookback)is not int or lookback<1:raise ValueError('expression_preheat_lookback')
    required_closed=lookback+A.ELIGIBILITY_HOURS
    preheat_days=(required_closed-1+23)//24
    return {'schema':'qf.expression-preheat-research.v1','expression':expression,
            'lookback_hours':lookback,'activity_hours':A.ELIGIBILITY_HOURS,
            'required_closed_hours':required_closed,'preheat_hours':preheat_days*24,
            'scope':'ISOLATED_NOT_PUBLISHED','qualification':'NOT_GRANTED'}


def prepare_from_original(*,root,coarse_state,experiment_id,packet_bytes,template_bytes):
    """Bind the lookback to a revalidated terminal and original selection."""
    from producer import expression_renderer_research_v1 as R, freqai_research as F
    rendered=R.render_from_original(root=root,coarse_state=coarse_state,experiment_id=experiment_id,
                                    packet_bytes=packet_bytes,template_bytes=template_bytes)
    proof=required(rendered['identity']['spec'])
    identity={'schema':'qf.expression-preheat-plan-research.v1','request_id':rendered['identity']['request_id'],
              'packet_sha256':rendered['identity']['packet_sha256'],'scientific_id':rendered['scientific_id'],
              'strategy_sha256':rendered['source_sha256'],'proof':proof}
    return {'identity':identity,'plan_id':F.digest(identity),'state':'ISOLATED_NOT_PUBLISHED','qualification':'NOT_GRANTED'}


def verify_clock(spec,clocks,*,download_start_ms,download_end_ms,preheat_hours,packet_end_ms=None):
    """Check closed hours; an optional packet-bound end permits a partial UTC day.

    The caller must obtain packet_end_ms from an already verified original
    packet. Without it the original whole-day contract is unchanged.
    """
    value=required(spec);period=spec.get('rebalance_hours');first=spec.get('first_execution_ms');last=spec.get('last_execution_ms')
    if (type(period)is not int or period<=0 or type(first)is not int or type(last)is not int
        or first%HOUR_MS or last%HOUR_MS or last<=first or (last-first)%(period*HOUR_MS)
        or type(preheat_hours)is not int or preheat_hours%24 or preheat_hours<value['preheat_hours']
        or type(download_start_ms)is not int or type(download_end_ms)is not int
        or download_start_ms%DAY_MS or download_end_ms%HOUR_MS or download_start_ms>=download_end_ms
        or (packet_end_ms is None and download_end_ms%DAY_MS)
        or (packet_end_ms is not None and (type(packet_end_ms)is not int or packet_end_ms!=download_end_ms))
        or download_start_ms>first//DAY_MS*DAY_MS-preheat_hours*HOUR_MS):
        raise ValueError('expression_preheat_clock_or_interval')
    if (type(clocks)is not list or not clocks or any(type(x)is not int for x in clocks)
        or clocks!=list(range(download_start_ms,download_end_ms,HOUR_MS))):
        raise ValueError('expression_preheat_input_gap')
    start,end=clocks[0],clocks[-1]+HOUR_MS;decision=list(range(first,last,period*HOUR_MS))
    if any(at-value['required_closed_hours']*HOUR_MS<start or at>end for at in decision):
        raise ValueError('expression_preheat_history_missing')
    return dict(value,decisions=len(decision),download_start_ms=start,download_end_ms=end)


def recursive_startups_research(spec, *, strategy_startup):
    """Propose finite-history comparisons; not an analysis receipt or grant.

    The execution plan must separately bind this result to the exact strategy
    source, packet, input data, and original request before any worker uses it.
    """
    proof = required(spec)
    lookback = proof['lookback_hours']
    base = max(24, lookback)
    if type(strategy_startup) is not int or strategy_startup < base:
        raise ValueError('recursive_strategy_startup_insufficient')
    requested = (base, base + 5, base + 15, base + 25)
    # Freqtrade adds its strategy startup to the explicitly requested list.
    effective = tuple(sorted(set((*requested, strategy_startup))))
    return {'schema': 'qf.expression-recursive-startups-research.v1',
            'lookback_hours': lookback, 'base_hours': base,
            'insufficient_control': base - 1,
            'requested': requested, 'strategy_startup': strategy_startup,
            'effective': effective, 'scope': 'ISOLATED_NOT_PUBLISHED',
            'qualification': 'NOT_GRANTED'}
