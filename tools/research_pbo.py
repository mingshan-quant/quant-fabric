"""Retrospective CSCV diagnostic, never a strategy qualification or scheduler.

Bailey et al., Algorithm 2.3: https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf
The caller supplies ALL trials of one frozen comparison on a synchronous time
grid, including negative and zero-trade columns. Missing trials are not zero.
The score is mean net P&L per initial capital, not a Sharpe ratio. This tests
that selection criterion, not the production TEST queue's compound ranking.
Resampling observed history is not untouched forward performance. Selection
ties use the supplied, pre-outcome column order; OOS ties use midranks. Median
ties are reported separately so flat columns cannot manufacture certainty.
"""
import argparse
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import sys


def comparison_protocol(config_raw):
    value=json.loads(config_raw,object_pairs_hook=unique_object)['comparison_sprint']
    if (type(value)is not dict or value.get('state')not in ('DRAFT_NOT_FROZEN','FROZEN_METHOD_NOT_RANKING')
            or value.get('execution_scope')!='OFFLINE_EVALUATOR_ONLY' or value.get('rankings_enabled')is not False):
        raise ValueError('comparison_draft_scope')
    if value['state']=='FROZEN_METHOD_NOT_RANKING':
        metric=value['metric'];budget=value['budget'];normalization=metric['normalization']
        minimum=budget['minimum_data_and_compute'];observer=value.get('expected_observer_source',{})
        if (not value.get('frozen_at_utc') or len(value['data'].get('is_interval_utc',[]))!=2
                or not 0<float(metric['target_volatility'])<1
                or not 0<float(normalization['target_relative_tolerance'])<1
                or normalization['maximum_additional_is_corrections']!=1
                or type(minimum)is not dict
                or any(type(minimum.get(k))is not int or minimum[k]<1 for k in
                    ('per_family_recipe_configurations','full_evaluation_days_per_recipe','minimum_allocated_cpu_seconds_per_family'))
                or type(observer)is not dict or set(observer)!={'bytes','sha256'}
                or type(observer['bytes'])is not int or observer['bytes']<=0
                or type(observer['sha256'])is not str or len(observer['sha256'])!=64
                or any(c not in '0123456789abcdef' for c in observer['sha256'])):
            raise ValueError('comparison_frozen_method_incomplete')
    return value


def native_is_diagnostic(spec, draft):
    """Consume the existing native sidecar without relabelling it OOS or LIVE."""
    from datetime import datetime
    from producer.backtest_observation import MAX_BYTES, read_observation, observation_name, open_observation
    from producer.research_evaluation import is_risk_scale, path_statistics
    if (type(spec) is not dict or set(spec) != {'observation','binding','initial_capital_usdt',
            'final_balance_usdt','data_use'} or spec['data_use'] != 'IS_ENGINEERING'):
        raise ValueError('native_diagnostic_is_engineering_only')
    pin=spec['observation'];path=Path(pin['path'])
    if (set(pin) != {'path','bytes','sha256'} or not path.is_absolute() or path.resolve()!=path
            or path.name!=observation_name(spec['binding']) or path.is_symlink()
            or type(pin['bytes'])is not int or not 0<pin['bytes']<=MAX_BYTES
            or path.stat().st_size!=pin['bytes']):
        raise ValueError('native_observation_pin')
    with path.open('rb')as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=pin['sha256']:
            raise ValueError('native_observation_changed')
    with open_observation(path,spec['binding']) as stream:
        header=json.loads(stream.readline(1024*1024+1),object_pairs_hook=unique_object)
    # Only inspect the bound HEADER before the permitted-window test. In
    # particular, rejected sealed-window records must never reach the decoder.
    start,end=[datetime.fromisoformat(header[k].replace('Z','+00:00'))for k in ('start','end')]
    sealed=datetime.fromisoformat(draft['data']['sealed_interval_utc'][0].replace('Z','+00:00'))
    if (start.tzinfo is None or end.tzinfo is None or sealed.tzinfo is None
            or not start<end<=sealed or header['binding']!=spec['binding']):
        raise ValueError('native_is_window_sealed_or_unbound')
    sampling=draft['metric']['return_grid_and_resampling']
    frozen=draft['state']=='FROZEN_METHOD_NOT_RANKING'
    if frozen:
        if float(spec['initial_capital_usdt'])!=float(draft['metric']['normalization']['initial_committed_capital_usdt']):
            raise ValueError('native_frozen_capital_binding')
        observer_pin=spec['binding'].get('backtest_observation',{})
        if ({k:observer_pin.get(k)for k in ('bytes','sha256')}!=draft['expected_observer_source']
                or 'backtest_valuation_grid' not in spec['binding']):
            raise ValueError('native_frozen_cutoff_source_or_grid_required')
    if sampling.get('method') != 'MOVING_BLOCK_BOOTSTRAP_SHARPE_LOWER_5PCT':
        raise ValueError('native_comparison_method_not_implemented')
    convention=sampling.get('native_valuation_convention')
    if convention != 'NATIVE_PRE_BAR_WITH_TERMINAL_FORCE_EXIT':
        raise ValueError('native_comparison_valuation_convention')
    window=draft['data'].get('is_interval_utc')
    if 'is_interval_utc' in draft['data'] and (type(window)not in(list,tuple)or len(window)!=2
            or any(type(x)is not str for x in window)):
        raise ValueError('native_comparison_window_required')
    if 'backtest_valuation_grid' in spec['binding']:
        grid=spec['binding']['backtest_valuation_grid']
        if (type(grid)is not dict or set(grid)!={'start','end','step_seconds'}
                or grid['step_seconds']!=sampling['grid_step_seconds']
                or any(type(grid[k])is not str for k in ('start','end'))
                or window is not None and
                    [datetime.fromisoformat(x.replace('Z','+00:00'))for x in window]!=
                    [datetime.fromisoformat(grid[k].replace('Z','+00:00'))for k in ('start','end')]):
            raise ValueError('native_comparison_grid_binding')
        window=(grid['start'],grid['end'])
    view=read_observation(path,binding=spec['binding'],initial_capital=spec['initial_capital_usdt'],
        final_balance=spec['final_balance_usdt'],grid_step_seconds=sampling['grid_step_seconds'],
        expected_window=window)
    parameters={k:sampling[k]for k in ('grid_step_seconds','block_periods','bootstrap_samples','seed')}
    result={k:v for k,v in view.items()if k!='equity_path'}
    result.update(scope='SUPPLIED_NATIVE_SEEN_IS_DIAGNOSTIC_NOT_OOS_OR_CANDIDATE_RANKING',
        observation=pin,valuation_convention=convention,
        path_statistics=path_statistics(view['equity_path'],**parameters,valuation_convention=convention),
        risk_scale=is_risk_scale(view['equity_path'],grid_step_seconds=view['grid_step_seconds'],
            target_annual_volatility=draft['metric']['target_volatility'],
            valuation_convention=convention,data_use=spec['data_use']))
    if frozen:
        scale=result['risk_scale'];tolerance=float(draft['metric']['normalization']['target_relative_tolerance'])
        relative=(abs(scale['observed_annualized_volatility']/scale['target_annualized_volatility']-1)
            if scale['status']=='IS_SCALE_PLAN_ONLY' else None)
        result['normalization_check']=dict(scope='OBSERVED_IS_PATH_NOT_PROOF_OF_QUANTITY_REEXECUTION',
            relative_tolerance=tolerance,observed_relative_error=relative,
            observed_path_within_target=None if relative is None else relative<=tolerance,
            automatic_correction_applied=False)
    return result


def unique_object(pairs):
    result = {}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate_json_key')
        result[key]=value
    return result


def cscv(returns, *, partitions=8):
    if (type(partitions) is not int or partitions < 2 or partitions % 2
            or len(returns) < partitions or len(returns) % partitions):
        raise ValueError('CSCV requires equal contiguous blocks and an even partition count')
    columns = len(returns[0])
    if columns < 2 or any(len(row) != columns for row in returns):
        raise ValueError('CSCV requires a rectangular matrix with at least two complete trials')
    if any(type(x) not in (float, int) or not math.isfinite(x) for row in returns for x in row):
        raise ValueError('Missing or nonfinite observations cannot be replaced by zero')
    width = len(returns) // partitions
    blocks = [[math.fsum(returns[t][j] for t in range(b * width, (b + 1) * width))
               for j in range(columns)] for b in range(partitions)]
    selected_counts = [0] * columns
    below = tied = losses = count = 0
    logits = []
    for chosen in combinations(range(partitions), partitions // 2):
        other = [b for b in range(partitions) if b not in chosen]
        ins = [math.fsum(blocks[b][j] for b in chosen) for j in range(columns)]
        outs = [math.fsum(blocks[b][j] for b in other) for j in range(columns)]
        winner = max(range(columns), key=lambda j: ins[j])
        selected_counts[winner] += 1
        value = outs[winner]
        rank = sum(x < value for x in outs) + (sum(x == value for x in outs) + 1) / 2
        relative = rank / (columns + 1)
        logits.append(math.log(relative / (1 - relative)))
        below += relative < .5
        tied += relative == .5
        losses += value < 0
        count += 1
    return dict(method='CSCV_MEAN_NET_PNL', diagnostic_only=True,
                observations=len(returns), trials=columns, partitions=partitions,
                combinations=count, pbo_below_median=below / count,
                median_tie_fraction=tied / count,
                pbo_at_or_below_median=(below + tied) / count,
                selected_oos_loss_fraction=losses / count,
                selection_counts=selected_counts, logits=logits)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('matrix', help='JSON matrix, or supplied events with --mode execution-events')
    parser.add_argument('--mode', choices=('cscv', 'execution-events', 'native-backtest'), default='cscv')
    parser.add_argument('--partitions', type=int, default=8)
    parser.add_argument('--comparison-config', type=Path,
                        help='Existing node config: offline sprint method, never a runtime adoption')
    args = parser.parse_args(argv)
    if args.comparison_config and args.mode not in ('execution-events','native-backtest'):
        parser.error('--comparison-config requires an offline accounting mode')
    raw = Path(args.matrix).read_bytes()
    if args.mode in ('execution-events','native-backtest'):
        # The CLI is also used with -I; import only this checkout's supplied core.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from producer.research_evaluation import EvidenceError, evaluate_events, path_statistics
        try:
            matrix = json.loads(raw, object_pairs_hook=unique_object)
            config_raw=args.comparison_config.read_bytes() if args.comparison_config else None
            draft=comparison_protocol(config_raw) if config_raw is not None else None
            if args.mode == 'native-backtest':
                if not args.comparison_config:raise EvidenceError('native_comparison_config_required')
                result=native_is_diagnostic(matrix,draft)
                result.update(input_sha256=hashlib.sha256(raw).hexdigest(),
                    comparison_config=dict(sha256=hashlib.sha256(config_raw).hexdigest(),protocol=draft,applied=False))
                print(json.dumps(result,allow_nan=False,sort_keys=True));return 0
            if draft is not None:
                protocol=draft
                if protocol['state']=='FROZEN_METHOD_NOT_RANKING':
                    window=protocol['data']['is_interval_utc'];grid=matrix.get('valuation_grid',{})
                    from datetime import datetime
                    if (set(grid)!={'start','end','step_seconds'}
                            or [datetime.fromisoformat(grid[k].replace('Z','+00:00'))for k in ('start','end')]
                                !=[datetime.fromisoformat(x.replace('Z','+00:00'))for x in window]
                            or grid['step_seconds']!=protocol['metric']['return_grid_and_resampling']['grid_step_seconds']):
                        raise EvidenceError('comparison_frozen_event_grid')
                    if float(matrix['initial_capital_usdt'])!=float(protocol['metric']['normalization']['initial_committed_capital_usdt']):
                        raise EvidenceError('comparison_frozen_event_capital')
            result = evaluate_events(matrix)
            if draft is not None:
                result['comparison_config'] = dict(
                    sha256=hashlib.sha256(config_raw).hexdigest(),
                    protocol=draft, applied=False)
                sampling = draft.get('metric', {}).get('return_grid_and_resampling')
                if (type(sampling) is dict
                        and sampling.get('method') == 'MOVING_BLOCK_BOOTSTRAP_SHARPE_LOWER_5PCT'):
                    result['path_statistics'] = path_statistics(result['equity_path'],
                        **{k:sampling.get(k) for k in ('grid_step_seconds', 'block_periods',
                            'bootstrap_samples', 'seed')})
                else:
                    result['path_statistics'] = dict(status='UNKNOWN', ranking_allowed=False,
                        reason='COMPARISON_RESAMPLING_NOT_CONFIGURED')
        except (ValueError, KeyError, AttributeError, TypeError, OSError) as error:
            result = dict(status='UNKNOWN', ranking_allowed=False,
                          error=str(error), input_sha256=hashlib.sha256(raw).hexdigest())
            print(json.dumps(result, allow_nan=False, sort_keys=True))
            return 2
        result['input_sha256'] = hashlib.sha256(raw).hexdigest()
        print(json.dumps(result, allow_nan=False, sort_keys=True))
        return 0
    matrix = json.loads(raw)
    columns = matrix['columns']
    if len(set(columns)) != len(columns) or len(columns) != len(matrix['returns'][0]):
        raise ValueError('Every trial must have one distinct frozen identity')
    print(json.dumps(dict(cscv(matrix['returns'], partitions=args.partitions), columns=columns),
                     allow_nan=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
