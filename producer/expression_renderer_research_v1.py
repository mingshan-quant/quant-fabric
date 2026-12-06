"""Derive an isolated expression research class, never an authorization."""
import ast
import hashlib
import json
import math
import re

TEMPLATE_SHA256='f8a158c66d9df67d4a7613b4eb3d22f431807ff1854dd27893ae7fb6a349d597'


def render_from_original(*,root,coarse_state,experiment_id,packet_bytes,template_bytes):
    """Reconstruct selection from original terminal and receipt, not caller values."""
    import sys
    from pathlib import Path
    tools=Path(root)/'tools'
    if tools.is_dir() and str(tools) not in sys.path:sys.path.insert(0,str(tools))
    from producer import fine_analysis_bridge as Bridge
    import run_research_block as R
    if type(packet_bytes)is not bytes:raise ValueError('expression_renderer_packet')
    try:packet=json.loads(packet_bytes)
    except (UnicodeDecodeError,ValueError) as exc:raise ValueError('expression_renderer_packet') from exc
    request=Bridge.request_for_terminal(root,experiment_id,minimum_trades=1)
    if request.get('packet_sha256')!=hashlib.sha256(packet_bytes).hexdigest():
        raise ValueError('expression_renderer_terminal_packet_changed')
    try:
        row,receipt_raw,_,selected=R.fine_book_source(coarse_state,packet['question_id'],
            development_receipt=packet['coarse_original_receipt'])
        if (row['block_id']!=packet['coarse_original_block']
            or hashlib.sha256(receipt_raw).hexdigest()!=packet['coarse_original_receipt']):
            raise ValueError('expression_renderer_receipt_changed')
        min_n=row['spec']['min_n']
    except (KeyError,TypeError) as exc:raise ValueError('expression_renderer_receipt_missing') from exc
    return render(template_bytes=template_bytes,packet_bytes=packet_bytes,request=request,selected=selected,min_n=min_n)


def render(*,template_bytes,packet_bytes,request,selected,min_n):
    """Use verified upstream records; caller must independently verify provenance."""
    from producer import freqai_research as F
    digest=lambda data:hashlib.sha256(data).hexdigest()
    if type(template_bytes)is not bytes or digest(template_bytes)!=TEMPLATE_SHA256:
        raise ValueError('expression_renderer_template_changed')
    if type(packet_bytes)is not bytes or type(request)is not dict or type(selected)is not dict:
        raise ValueError('expression_renderer_input')
    if request.get('packet_sha256')!=digest(packet_bytes) or request.get('economic_qualification')!='NOT_GRANTED':
        raise ValueError('expression_renderer_packet_binding')
    body={k:v for k,v in request.items() if k not in ('request_id','isolated_originals','selection_minimum_trades')}
    if request.get('request_id')!=F.digest(body):raise ValueError('expression_renderer_request_changed')
    try:packet=json.loads(packet_bytes)
    except (UnicodeDecodeError,ValueError) as exc:raise ValueError('expression_renderer_packet') from exc
    if (type(packet)is not dict or selected.get('id')!=packet.get('question_id')
       or selected.get('expr')!=packet.get('expression') or selected.get('rebalance')!=packet.get('period_hours')):
        raise ValueError('expression_renderer_selection_changed')
    pool=packet.get('pool');points=packet.get('rebalance_points');period=packet.get('period_hours');q=selected.get('quantile')
    if (type(pool)is not list or len(pool)<2 or pool!=sorted(set(pool))
       or any(type(s)is not str or re.fullmatch(r'[A-Z0-9]{1,26}USDT',s) is None for s in pool)
       or type(period)is not int or period<=0 or type(q) not in (int,float) or not math.isfinite(q) or not 0<q<=.5
       or type(min_n)is not int or not 2<=min_n<=len(pool) or type(points)is not list or len(points)<2):
        raise ValueError('expression_renderer_parameters')
    times=[]
    for point in points:
        if (type(point)is not dict or type(point.get('executable_open_ms'))is not int
            or point['executable_open_ms']%3600000 or point.get('decision_candle_open_ms')!=point['executable_open_ms']-3600000
            or type(point.get('long'))is not list or type(point.get('short'))is not list):
            raise ValueError('expression_renderer_clock')
        times.append(point['executable_open_ms'])
    if (points[-1]['long'] or points[-1]['short'] or any(b-a!=period*3600000 for a,b in zip(times,times[1:]))):
        raise ValueError('expression_renderer_terminal')
    spec={'expression':packet['expression'],'pairs':tuple(s[:-4]+'/USDT:USDT' for s in pool),
          'rebalance_hours':period,'quantile':q,'min_n':min_n,'first_execution_ms':times[0],'last_execution_ms':times[-1]}
    identity={'schema':'qf.research-expression-renderer.v1','request_id':request['request_id'],
              'packet_sha256':digest(packet_bytes),'question_id':packet['question_id'],'template_sha256':TEMPLATE_SHA256,'spec':spec}
    scientific_id=F.digest(identity);strategy_class='QFResearch'+scientific_id[:16]
    try:source=template_bytes.decode('utf-8');tree=ast.parse(source)
    except (UnicodeDecodeError,SyntaxError) as exc:raise ValueError('expression_renderer_template_invalid') from exc
    hits=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Attribute) and isinstance(t.value,ast.Name)
          and t.value.id=='QFExpressionPanel' and t.attr=='panel_specification' for t in n.targets)]
    if len(hits)!=1 or hits[0].lineno!=hits[0].end_lineno:raise ValueError('expression_renderer_template_shape')
    lines=source.splitlines(keepends=True);lines[hits[0].lineno-1]='QFExpressionPanel.panel_specification = '+repr(spec)+'\n'
    source=''.join(lines);old='return min(proposed_stake, max_stake) if proposed_stake >= (min_stake or 0) else 0.0'
    new='requested = max(proposed_stake, min_stake or 0)\n        return requested if requested <= max_stake else 0.0'
    if source.count(old)!=1:raise ValueError('expression_renderer_stake_shape')
    source=source.replace(old,new)+'\nclass '+strategy_class+'(QFExpressionPanel):\n    pass\n';ast.parse(source)
    return {'identity':identity,'scientific_id':scientific_id,'strategy_class':strategy_class,'source':source,
            'source_sha256':digest(source.encode()),'state':'ISOLATED_UNREGISTERED','qualification':'NOT_GRANTED'}
