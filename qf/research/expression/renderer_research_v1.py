"""Derive an isolated expression research class, never an authorization."""
import ast
import hashlib
import json
import math
import os
import re

TEMPLATE_SHA256='f8a158c66d9df67d4a7613b4eb3d22f431807ff1854dd27893ae7fb6a349d597'
FIXED_WINDOW_TEMPLATE_SHA256='41d366aa9a38dd1624ddd371b728ec22355d6cbd6098a9eb58a2b2d7ad7488c6'
NESTED_WINDOW_TEMPLATE_SHA256='acf2a33730f3746bcd8e4975d632b757840833d77abd43bf0f1012fdbe2dcc91'
# Empty until Main derives it once from the Mini-held original bytes (#1218); unpinned means refused.
STD_WINDOW_TEMPLATE_SHA256=''

_FORWARD_EXIT = '''    def populate_exit_trend(self, dataframe, metadata):
        result = super().populate_exit_trend(dataframe, metadata)
        ready = result["panel_status"].eq("READY")
        result.loc[~ready, ["exit_long", "exit_short"]] = 0
        return result
'''

_FIXED_CORRELATION = '''def ts_corr(x, y, d):
    """Compute Pearson correlation in each trailing window's own row order."""
    out = np.full(x.shape, np.nan)
    windows = x.shape[0] - d + 1
    if windows < 1:
        return out
    x0, y0 = x[:windows], y[:windows]
    mx, my, sxx, syy, sxy = (np.zeros(x0.shape) for _ in range(5))
    with np.errstate(invalid='ignore', divide='ignore'):
        for lag in range(d):
            dx = x[lag:lag + windows] - x0
            dy = y[lag:lag + windows] - y0
            mx += dx
            my += dy
            sxx += dx * dx
            syy += dy * dy
            sxy += dx * dy
        mx /= d
        my /= d
        sxx /= d
        syy /= d
        sxy /= d
        vx, vy = sxx - mx * mx, syy - my * my
        score = np.clip((sxy - mx * my) / np.sqrt(vx * vy), -1.0, 1.0)
        out[d - 1:] = np.where((vx <= TOL * sxx) | (vy <= TOL * syy), np.nan, score)
    return out'''


_FIXED_MEAN = '''def ts_mean(x, d):
    """Anchor sums and flat-window detection to the window's first sample."""
    out = np.full(x.shape, np.nan)
    windows = x.shape[0] - d + 1
    if windows < 1:
        return out
    anchor = x[:windows]
    total = np.zeros(anchor.shape)
    squares = np.zeros(anchor.shape)
    with np.errstate(invalid='ignore', over='ignore'):
        for lag in range(d):
            delta = x[lag:lag + windows] - anchor
            total += delta
            squares += delta * delta
        mean = total / d
        second = squares / d
        flat = second - mean * mean <= TOL * second
        result = np.where(flat, x[d - 1:], anchor + mean)
        out[d - 1:] = np.where(np.isfinite(second) & np.isfinite(result), result, np.nan)
    return out'''


_FIXED_STD = '''def ts_std(x, d):
    """Population std of each trailing window, centred on that window's own first row."""
    out = np.full(x.shape, np.nan)
    windows = x.shape[0] - d + 1
    if windows < 1:
        return out
    anchor = x[:windows]
    total = np.zeros(anchor.shape)
    squares = np.zeros(anchor.shape)
    bad = np.zeros(anchor.shape, dtype=bool)
    with np.errstate(invalid='ignore', over='ignore'):
        for lag in range(d):
            row = x[lag:lag + windows]
            bad |= ~np.isfinite(row)
            delta = row - anchor
            total += delta
            squares += delta * delta
        mean = total / d
        second = squares / d
        var = second - mean * mean
        flat = var <= TOL * second
        out[d - 1:] = np.where(bad, np.nan, np.sqrt(np.where(flat, 0.0, var)))
    return out'''


def fixed_window_template(original):
    """Derive a separate research template from the pinned original bytes."""
    if type(original) is not bytes or hashlib.sha256(original).hexdigest() != TEMPLATE_SHA256:
        raise ValueError('expression_renderer_template_changed')
    candidate = _replace_window_operator(original, 'ts_corr', _FIXED_CORRELATION)
    if hashlib.sha256(candidate).hexdigest() != FIXED_WINDOW_TEMPLATE_SHA256:
        raise ValueError('expression_renderer_fixed_template_changed')
    return candidate


def nested_window_template(original):
    """Derive a third identity for ts_corr expressions with rolling means."""
    fixed = fixed_window_template(original)
    candidate = _replace_window_operator(fixed, 'ts_mean', _FIXED_MEAN)
    if hashlib.sha256(candidate).hexdigest() != NESTED_WINDOW_TEMPLATE_SHA256:
        raise ValueError('expression_renderer_nested_template_changed')
    return candidate


def std_window_template(original):
    """Derive a fourth identity whose ts_std no longer depends on rows before the window (#1218)."""
    nested = nested_window_template(original)
    candidate = _replace_window_operator(nested, 'ts_std', _FIXED_STD)
    if not STD_WINDOW_TEMPLATE_SHA256 or hashlib.sha256(candidate).hexdigest() != STD_WINDOW_TEMPLATE_SHA256:
        raise ValueError('expression_renderer_std_template_changed')
    return candidate


def _replace_window_operator(original, name, replacement):
    source = original.decode('utf-8')
    for node in ast.parse(source).body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        call = node.value
        if not isinstance(call.func, ast.Name) or call.func.id != 'exec' or not call.args:
            continue
        literal = call.args[0]
        if not isinstance(literal, ast.Constant) or not isinstance(literal.value, str):
            continue
        embedded = literal.value
        functions = [definition for definition in ast.parse(embedded).body
                     if isinstance(definition, ast.FunctionDef) and definition.name == name]
        if not functions:
            continue
        if len(functions) != 1:
            break
        old_function = ast.get_source_segment(embedded, functions[0])
        old_literal = ast.get_source_segment(source, literal)
        if embedded.count(old_function) != 1 or source.count(old_literal) != 1:
            break
        updated = embedded.replace(old_function, replacement, 1)
        return source.replace(old_literal, repr(updated), 1).encode('utf-8')
    if name == 'ts_mean':
        raise ValueError('expression_renderer_mean_shape')
    if name == 'ts_std':
        raise ValueError('expression_renderer_std_shape')
    raise ValueError('expression_renderer_correlation_shape')


def _historical_selection(state, packet):
    """Replay the first recorded BY listing for offline diagnosis only."""
    import run_research_block as R

    block = packet['coarse_original_block']
    question = packet['question_id']
    if not re.fullmatch('[0-9a-f]{64}', block):
        raise ValueError('expression_history_block')
    log = state / 'blocks.jsonl'
    history = state / 'survivors.jsonl'
    for path in (log, history, state / 'receipts' / (block + '.json')):
        if path.resolve() != path or not path.is_file():
            raise ValueError('expression_history_source')
    matches = [r for r in R.read_jsonl(history) if r['block_id'] == block]
    if not matches:
        # Older development requests predate selection_scope. Absence of a BY
        # listing still requires the complete original development selection.
        row, raw_receipt, _, selected = R.fine_book_source(
            state, question, development_receipt=packet['coarse_original_receipt'])
        return row, raw_receipt, selected
    if len(matches) != 1 or matches[0]['question_id'] != question:
        raise ValueError('expression_history_listing')
    listing = matches[0]
    size = listing.get('listed_prefix', {}).get('bytes')
    raw = R.read_log_bytes(log)
    if type(size) is not int or not 0 < size <= len(raw):
        raise ValueError('expression_history_prefix')
    prefix = raw[:size]
    if hashlib.sha256(prefix).hexdigest() != listing['listed_prefix']['sha256']:
        raise ValueError('expression_history_prefix')
    lines = R.decode_log(prefix, log)
    # A matching receipt alone does not prove that this was the first selection.
    if not R.bound_first_listing(listing, R.first_by_listings(prefix, {block})):
        raise ValueError('expression_history_unverified')
    rows = [r for r in R.family_results(lines).values() if r['block_id'] == block]
    if len(rows) != 1 or rows[0]['status'] != 'DONE':
        raise ValueError('expression_history_terminal')
    row = rows[0]
    raw_receipt = R.bound_receipt_bytes(state, row)
    receipt = json.loads(raw_receipt)
    if (receipt['block_id'] != block or receipt['status'] != 'DONE'
            or receipt['spec'] != row['spec'] or question not in receipt['effective_ids']
            or row['spec']['funding_mark_source'] != R.EXACT_FUNDING_MARKS):
        raise ValueError('expression_history_receipt')
    selected = [r for r in receipt['output']['rows'] if r['id'] == question]
    if (len(selected) != 1 or selected[0]['status'] != 'COMPLETE'
            or any(selected[0][k] != listing[k] for k in ('expr', 'rebalance', 'quantile'))):
        raise ValueError('expression_history_coordinate')
    return row, raw_receipt, selected[0]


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
        if ('selection_scope' not in request and os.environ.get('QF_NATIVE_TEST_OFFLINE_ONCE') == '1'
                and os.environ.get('QF_NATIVE_TEST_RESIDENT') == '1'):
            row,receipt_raw,selected = _historical_selection(Path(coarse_state), packet)
        else:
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
    if type(template_bytes)is not bytes:
        raise ValueError('expression_renderer_template_changed')
    template_sha256=digest(template_bytes)
    if template_sha256 not in (TEMPLATE_SHA256,FIXED_WINDOW_TEMPLATE_SHA256,
                           NESTED_WINDOW_TEMPLATE_SHA256,STD_WINDOW_TEMPLATE_SHA256):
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
              'packet_sha256':digest(packet_bytes),'question_id':packet['question_id'],'template_sha256':template_sha256,'spec':spec}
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


def render_forward_from_finite(source_bytes, source_sha256):
    """Derive guarded forward research from a caller-authenticated finite plan."""
    if type(source_bytes) is not bytes or hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        raise ValueError('forward_finite_source_changed')
    try:
        source = source_bytes.decode('utf-8')
        tree = ast.parse(source)
    except (UnicodeDecodeError, SyntaxError) as exc:
        raise ValueError('forward_finite_source_shape') from exc
    prefix = 'QFExpressionPanel.panel_specification = '
    lines = source.splitlines(keepends=True)
    assignments = [
        node for node in tree.body if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == 'QFExpressionPanel' and target.attr == 'panel_specification'
            for target in node.targets
        )
    ]
    if len(assignments) != 1:
        raise ValueError('forward_finite_panel_shape')
    assignment, = assignments
    assignment_line = lines[assignment.lineno - 1]
    if (len(assignment.targets) != 1 or not isinstance(assignment.value, ast.Dict)
            or assignment.lineno != assignment.end_lineno
            or not assignment_line.startswith(prefix)
            or assignment.end_col_offset != len(assignment_line.rstrip('\r\n').encode('utf-8'))):
        raise ValueError('forward_finite_panel_shape')
    try:
        spec = ast.literal_eval(assignment.value)
    except (TypeError, ValueError) as exc:
        raise ValueError('forward_finite_panel_shape') from exc
    if len(assignment.value.keys) != len(spec) or set(spec) != {
        'expression', 'pairs', 'rebalance_hours', 'quantile', 'min_n',
        'first_execution_ms', 'last_execution_ms',
    }:
        raise ValueError('forward_finite_panel_shape')
    first = spec['first_execution_ms']
    last = spec['last_execution_ms']
    period = spec['rebalance_hours']
    hour_ms = 3_600_000
    if (any(type(value) is not int for value in (first, last, period))
            or first < 0 or last <= first or period <= 0
            or first % hour_ms or (last - first) % (period * hour_ms)):
        raise ValueError('forward_finite_clock')

    wrapper = tree.body[-1]
    if (not isinstance(wrapper, ast.ClassDef) or wrapper.lineno <= assignment.lineno
            or re.fullmatch(r'QFThinNR[0-9a-f]{16}', wrapper.name) is None
            or wrapper.decorator_list or wrapper.keywords or getattr(wrapper, 'type_params', ())
            or len(wrapper.bases) != 1 or not isinstance(wrapper.bases[0], ast.Name)
            or len(wrapper.body) != 1 or not isinstance(wrapper.body[0], ast.Pass)):
        raise ValueError('forward_finite_wrapper_shape')
    parent = wrapper.bases[0].id
    classes = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    if (re.fullmatch(r'QFResearch[0-9a-f]{16}', parent) is None
            or classes.count(parent) != 1 or classes.count(wrapper.name) != 1):
        raise ValueError('forward_finite_wrapper_shape')

    spec['last_execution_ms'] = None
    lines[assignment.lineno - 1] = prefix + repr(spec) + '\n'
    common = ''.join(lines[:wrapper.lineno - 1]).rstrip() + '\n'
    suffix = hashlib.sha256((common + _FORWARD_EXIT).encode('utf-8')).hexdigest()[:16]
    strategy_class = 'QFForward' + suffix
    rendered = f'{common}\n\nclass {strategy_class}({parent}):\n{_FORWARD_EXIT}'
    return {
        'schema': 'qf.expression-forward-renderer-research.v1',
        'finite_source_sha256': source_sha256,
        'finite_last_execution_ms': last,
        'strategy_class': strategy_class,
        'source': rendered,
        'source_sha256': hashlib.sha256(rendered.encode('utf-8')).hexdigest(),
        'state': 'ISOLATED_UNREGISTERED',
        'qualification': 'NOT_GRANTED',
    }
