"""Offline-only old-window projection; caller must authenticate scope and finality."""
from math import isfinite
from executor.account_native_ordinary import closed_panel_rows

HOUR=3_600_000

def project(raws, ticks, finality_attested, boundary, old_limit, baseline_pairs):
    if (type(boundary) is not int or boundary<=0 or boundary%HOUR or type(old_limit) is not int
            or old_limit<2 or type(baseline_pairs) not in (list,tuple) or not baseline_pairs
            or len(set(baseline_pairs))!=len(baseline_pairs)
            or set(raws)!=set(baseline_pairs) or set(ticks)!=set(baseline_pairs)
            or set(finality_attested)!=set(baseline_pairs)):
        raise ValueError('scope')
    counts={};panels={}
    for pair in baseline_pairs:
        raw,native=raws[pair],ticks[pair]
        if (finality_attested[pair] is not True or type(raw) is not list or type(native) is not list
                or not old_limit<=len(raw)<=1500 or len(raw)!=len(native)):
            raise ValueError('unavailable')
        previous=None
        for a,b in zip(raw,native):
            if (type(a) is not list or len(a)<11 or type(b) is not list or len(b)!=6
                    or type(a[0]) is not int or a[0]%HOUR or a[0]>boundary or b[0]!=a[0]
                    or type(a[6]) is not int or a[6]!=a[0]+HOUR-1
                    or (previous is not None and a[0]-previous!=HOUR)):
                raise ValueError('grid')
            try:
                av=tuple(float(v) for v in a[1:6]);bv=tuple(float(v) for v in b[1:6])
                if av!=bv or not all(isfinite(v) for v in av):raise ValueError('values')
            except (TypeError,OverflowError) as e:raise ValueError('values') from e
            previous=a[0]
        if raw[-1][0] not in (boundary-HOUR,boundary):raise ValueError('tail')
        rows=closed_panel_rows(raw,native,boundary)
        if rows is None:raise ValueError('panel')
        suffix=[r for r in raw[-old_limit:] if r[0]<boundary]
        if not suffix or suffix[-1][0]!=boundary-HOUR:raise ValueError('suffix')
        counts[pair]=len(suffix);panels[pair]=tuple(rows[-counts[pair]:])
    return {'price_rows':min(counts.values()),'pair_rows':counts,'panels':panels}
