"""Parameter-neighbourhood check for a selected setting (#1335 gap 6).

The test pool ranks items by 2x-cost profit sign and the count of profitable
folds (qf/research/analysis_gate_v1.py); neighbouring settings only seed
follow-ups. A setting picked from a grid can be an isolated spike that any
small change destroys. Given every evaluated grid row (numeric parameters and
one metric, e.g. 2x-cost net) and the selected setting, this lists the one-step
neighbours (one parameter moved to its adjacent grid value, others equal) and
describes the neighbourhood. The class is a report label, not a gate.
It reads frozen rows only and changes no ranking, selection or verdict.
"""
import argparse
import json
import math
import statistics

SCHEMA = 'qf.parameter-plateau.v1'


class PlateauError(ValueError):
    pass


def _need(ok, reason):
    if not ok:
        raise PlateauError(reason)


def _finite(value):
    return type(value) in (int, float) and type(value) is not bool and math.isfinite(value)


def _key(params, names):
    return tuple(params[n] for n in names)


def neighbourhood(rows, selected):
    _need(type(rows) is list and rows, 'rows_empty')
    _need(type(selected) is dict and selected, 'selected_shape')
    names = sorted(selected)
    _need(all(_finite(selected[n]) for n in names), 'selected_value')
    grid = {}
    for row in rows:
        _need(type(row) is dict and set(row) == {'params', 'metric'} and type(row['params']) is dict,
              'row_shape')
        _need(sorted(row['params']) == names and all(_finite(v) for v in row['params'].values()), 'row_params')
        key = _key(row['params'], names)
        _need(key not in grid, 'row_duplicate')
        _need(row['metric'] is None or _finite(row['metric']), 'row_metric')
        grid[key] = row['metric']
    me = _key(selected, names)
    _need(me in grid, 'selected_not_in_grid')
    _need(grid[me] is not None, 'selected_metric_missing')
    values = {n: sorted({k[i] for k in grid}) for i, n in enumerate(names)}
    neighbours, missing = [], []
    for i, n in enumerate(names):
        axis = values[n]
        at = axis.index(me[i])
        for j in (at - 1, at + 1):
            if 0 <= j < len(axis):
                key = me[:i] + (axis[j],) + me[i + 1:]
                if key not in grid or grid[key] is None:
                    missing.append({n: axis[j]})
                else:
                    neighbours.append(dict(changed=n, value=axis[j], metric=grid[key]))
    picked = grid[me]
    known = sorted(m for m in grid.values() if m is not None)
    out = dict(schema=SCHEMA, selected=dict(zip(names, me)), selected_metric=picked,
               grid_rows=len(grid), selected_rank=1 + sum(m > picked for m in known),
               neighbours=neighbours, neighbours_not_evaluated=missing)
    metrics = [x['metric'] for x in neighbours]
    if not metrics:
        out.update(neighbour_median=None, neighbour_min=None, share_positive=None, plateau_class='NO_NEIGHBOURS')
        return out
    median = statistics.median(metrics)
    out.update(neighbour_median=median, neighbour_min=min(metrics),
               share_positive=sum(m > 0 for m in metrics) / len(metrics))
    if picked <= 0:
        label = 'SELECTED_NOT_POSITIVE'
    elif median <= 0:
        label = 'ISOLATED_SPIKE'
    elif min(metrics) > 0 and median >= picked / 2:
        label = 'PLATEAU'
    else:
        label = 'MIXED'
    out['plateau_class'] = label if not missing else label + '_PARTIAL'
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('grid', help='JSON list of {params: {name: number}, metric: number|null}')
    parser.add_argument('--selected', required=True, help='JSON object of the selected params')
    args = parser.parse_args(argv)
    with open(args.grid, encoding='utf-8') as handle:
        rows = json.load(handle)
    print(json.dumps(neighbourhood(rows, json.loads(args.selected)), sort_keys=True, indent=1))


if __name__ == '__main__':
    main()
