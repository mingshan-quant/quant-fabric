"""Original-source input binding for isolated expression analysis only."""
import hashlib,json,math
from decimal import Decimal,InvalidOperation
from pathlib import Path
from producer import expression_renderer_research_v1 as Renderer


def _same_json(left,right):
    if isinstance(left,bool) or isinstance(right,bool):return type(left)is bool and type(right)is bool and left==right
    if type(left) in (int,float) and type(right) in (int,float):
        return math.isfinite(left) and math.isfinite(right) and left==right
    if type(left)is not type(right):return False
    if type(left)is list:return len(left)==len(right) and all(_same_json(a,b) for a,b in zip(left,right))
    if type(left)is dict:return left.keys()==right.keys() and all(_same_json(left[k],right[k]) for k in left)
    return type(left) in (str,type(None)) and left==right


def _same_funding_projection(original, hourly, events, source, identity, index_sha256):
    """Prove both file shapes from the same verified, exact settlement events."""
    parent = source.get('archive_parent')
    if (identity.get('analysis_only') is not True
            or identity.get('analysis_publication_contract') != 'MULTIPARENT_FUNDING_V1'
            or identity.get('funding_archive_index_sha256') != index_sha256
            or not isinstance(parent, dict) or not isinstance(parent.get('index'), dict)
            or parent['index'].get('sha256') != index_sha256
            or 'original_sdk_projection' in source or source.get('matched_existing') is not True
            or source.get('rate_types') != ['Regular'] or not events):
        return False

    # Only a one-to-one projection is reversible. Never infer an event time
    # from a candle, combine settlements, or compare a rounded fee.
    hours = [stamp // 3600000 * 3600000 for stamp, _, _ in events]
    if len(set(hours)) != len(hours):
        return False
    exact = [[stamp, rate, rate, rate, rate, 0] for stamp, rate, _ in events]
    projected = [[hour, event[1]] for hour, event in zip(hours, events)]
    return (_same_json(original, exact) and _same_json(hourly, projected)
            and all(type(row[0]) is int for rows in (original, hourly) for row in rows))


def bind_original(*,root,coarse_state,experiment_id,packet_bytes,template_bytes,input_version,funding_index_path):
    """Resolve a published input with the original program and compare source data.

    A matching binding is not a job, receipt, signature, or trading authority.
    """
    import input_versions as I
    from producer import fine_analysis_bridge as Bridge
    from producer import research_funding_clock as Funding
    render=Renderer.render_from_original(root=root,coarse_state=coarse_state,experiment_id=experiment_id,
                                         packet_bytes=packet_bytes,template_bytes=template_bytes)
    request=Bridge.request_for_terminal(root,experiment_id,minimum_trades=1)
    if render['identity']['request_id']!=request['request_id']:
        raise ValueError('expression_input_terminal_changed')
    context=I.resolve(root,{'input_version':input_version});manifest=context['manifest'];cfg=context['config'];packet=json.loads(packet_bytes)
    published_original=manifest['identity'].get('expression_analysis_originals',{})
    if published_original.get('strategy_sha256')!=render['source_sha256']:
        raise ValueError('expression_input_published_strategy_changed')
    base=Path(cfg['datadir']).resolve(strict=True);original=Path(root).resolve()/'freeze/coarse-books'/request['packet_sha256']/'futures'
    if not original.is_dir() or original.is_symlink():raise ValueError('expression_input_original_book_missing')
    files=manifest['identity']['files'];members=packet.get('path_members')
    if type(members)is not dict or not members:raise ValueError('expression_input_packet_members')
    byte_equal=semantic_equal=0
    pending_funding={}
    for name,pin in members.items():
        if type(name)is not str or Path(name).name!=name or name not in files:raise ValueError('expression_input_member_missing')
        original_path=original/name;published=base/'futures'/name
        if original_path.is_symlink() or published.is_symlink():raise ValueError('expression_input_member_changed')
        raw=original_path.read_bytes();new=published.read_bytes()
        # The original publisher preserves the downloaded hourly SDK preimage
        # when exact-ms funding requires a normalized projection. Compare the
        # frozen packet to that pinned preimage; Funding validates the exact
        # event pages separately below.
        if name.endswith('-funding_rate.json'):
            funding_source=manifest.get('download_receipt',{}).get('funding_completion',{}).get(name,{})
            preimage=funding_source.get('original_sdk_projection')
            if preimage is not None:
                rel=Path(preimage['path'])
                if rel.is_absolute() or '..' in rel.parts:raise ValueError('expression_input_projection_changed')
                original_sdk=base/rel
                if original_sdk.is_symlink() or original_sdk.resolve()!=original_sdk:
                    raise ValueError('expression_input_projection_changed')
                new=original_sdk.read_bytes()
                if len(new)!=preimage['bytes'] or hashlib.sha256(new).hexdigest()!=preimage['sha256']:
                    raise ValueError('expression_input_projection_changed')
        if (len(raw)!=pin['bytes'] or hashlib.sha256(raw).hexdigest()!=pin['sha256']):raise ValueError('expression_input_original_changed')
        if raw==new:byte_equal+=1
        else:
            try:left,right=json.loads(raw),json.loads(new)
            except (ValueError,UnicodeDecodeError) as exc:raise ValueError('expression_input_projection_changed') from exc
            if _same_json(left,right):
                semantic_equal+=1
            elif name.endswith('-funding_rate.json') and preimage is None:
                # Wait for the existing page, archive and event checks below.
                pending_funding[name]=(left,right,funding_source)
            else:
                raise ValueError('expression_input_projection_changed')
    config_path=Path(root).resolve()/'records'/experiment_id/'native_history/config.json';original_config=config_path.read_bytes()
    if hashlib.sha256(original_config).hexdigest()!=request['execution_config_sha256']:
        raise ValueError('expression_input_original_config_changed')
    old=json.loads(original_config)
    try:
        if (Decimal(str(old['fee']))!=Decimal(str(packet['source_fee_per_side']))*2
            or Decimal(str(cfg['fee']))!=Decimal(str(packet['source_fee_per_side']))
            or any(cfg.get(k)!=old.get(k) for k in ('dry_run','dry_run_wallet','stake_amount','max_open_trades','timeframe','trading_mode'))):
            raise ValueError('expression_input_economics_changed')
    except (KeyError,InvalidOperation,TypeError) as exc:raise ValueError('expression_input_economics_changed') from exc
    index_raw=Path(funding_index_path).read_bytes()
    if hashlib.sha256(index_raw).hexdigest()!=packet['exact_funding_index_sha256']:
        raise ValueError('expression_input_funding_index_changed')
    index=json.loads(index_raw);pairs=list(render['identity']['spec']['pairs']);funding=Funding.make_binding(base,manifest,pairs);events=Funding.load_events(funding)
    for pair in pairs:
        symbol=pair.split('/')[0]+'USDT';source=[]
        for pin in index[symbol]:
            archived=base/'original-pages'/(pin['sha256']+'.json')
            path=archived if archived.is_file() and not archived.is_symlink() else Path(pin['path'])
            if path.is_symlink():raise ValueError('expression_input_funding_page_changed')
            raw=path.read_bytes()
            if len(raw)!=pin['bytes'] or hashlib.sha256(raw).hexdigest()!=pin['sha256']:raise ValueError('expression_input_funding_page_changed')
            source.extend(json.loads(raw))
        record=funding['pairs'][pair];lo=record.get('start_ms');hi=record.get('end_ms')
        if type(lo)is not int or type(hi)is not int or record.get('time_resolution_contract')!='EXACT_MS_V1':
            raise ValueError('expression_input_funding_clock_missing')
        original_events=[(x['fundingTime'],float(x['fundingRate']),float(x['markPrice'])) for x in source if lo<=x['fundingTime']<hi]
        if original_events!=events[pair]:raise ValueError('expression_input_funding_events_changed')
        name=record.get('source_name')
        if name in pending_funding:
            left,right,receipt=pending_funding.pop(name)
            if not _same_funding_projection(left,right,events[pair],receipt,manifest['identity'],
                                            packet['exact_funding_index_sha256']):
                raise ValueError('expression_input_projection_changed')
            semantic_equal+=1
    if pending_funding:
        raise ValueError('expression_input_projection_changed')
    identity={'schema':'qf.expression-input-binding-research.v1','input_version':input_version,'request_id':request['request_id'],
              'terminal_record_id':request['terminal_record_id'],'packet_sha256':request['packet_sha256'],
              'strategy_sha256':render['source_sha256'],'funding_index_sha256':hashlib.sha256(index_raw).hexdigest(),
              'funding_binding_sha256':hashlib.sha256(Funding._canonical(funding)).hexdigest()}
    return {'identity':identity,'binding_id':Bridge.F.digest(identity),'source':render['source'],
            'data_projection':{'byte_equal':byte_equal,'semantic_equal':semantic_equal},
            'state':'ISOLATED_NOT_REGISTERED','qualification':'NOT_GRANTED'}
