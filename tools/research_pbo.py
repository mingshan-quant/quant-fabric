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
    parser.add_argument('--mode', choices=('cscv', 'execution-events'), default='cscv')
    parser.add_argument('--partitions', type=int, default=8)
    parser.add_argument('--comparison-config', type=Path,
                        help='Existing node config: offline sprint draft only, never a runtime adoption')
    args = parser.parse_args(argv)
    if args.comparison_config and args.mode != 'execution-events':
        parser.error('--comparison-config requires --mode execution-events')
    raw = Path(args.matrix).read_bytes()
    if args.mode == 'execution-events':
        # The CLI is also used with -I; import only this checkout's supplied core.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from producer.research_evaluation import EvidenceError, evaluate_events, path_statistics
        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise EvidenceError('duplicate_json_key')
                result[key] = value
            return result
        try:
            matrix = json.loads(raw, object_pairs_hook=unique_object)
            result = evaluate_events(matrix)
            if args.comparison_config:
                config_raw = args.comparison_config.read_bytes()
                draft = json.loads(config_raw, object_pairs_hook=unique_object)['comparison_sprint']
                if (draft.get('state') != 'DRAFT_NOT_FROZEN'
                        or draft.get('execution_scope') != 'OFFLINE_EVALUATOR_ONLY'
                        or draft.get('rankings_enabled') is not False):
                    raise EvidenceError('comparison_draft_scope')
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
        except (ValueError, KeyError, AttributeError, TypeError) as error:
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
