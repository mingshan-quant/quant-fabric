python - <<'PY'
import json, hashlib, types
from types import SimpleNamespace
FEE_MODELS = ("full_rotation", "turnover")     # kept out of EXECUTION_MODEL: ids fold in a non-default model only
FULL_ROTATION, TURNOVER = FEE_MODELS


def fee_model(value):
    """The one check of the `fees` option."""
    if value not in FEE_MODELS:
        raise ValueError("panel_fee_model_unknown:" + str(value))
    return value
V=SimpleNamespace(fee_model=fee_model,FULL_ROTATION=FULL_ROTATION)
def question_id(kind, cell, window, pool, fee_bps, capital, min_n, fees=V.FULL_ROTATION):
    body = dict(kind=kind, cell=list(cell), window=list(window), pool=sorted(pool),
                fee_bps=fee_bps, capital=capital, min_n=min_n)
    if V.fee_model(fees) != V.FULL_ROTATION:                  # the default keeps every id minted before the option
        body["fee_model"] = fees
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
def alpha_id(expr, rebalance, quantile, window, pool, fee_bps, capital, min_n, fees=V.FULL_ROTATION):
    body = dict(kind="alpha_factory", expr=expr, rebalance=int(rebalance), quantile=float(quantile),
                window=list(window), pool=sorted(pool), fee_bps=float(fee_bps), capital=float(capital),
                min_n=int(min_n))
    if V.fee_model(fees) != V.FULL_ROTATION:                  # the default keeps every id minted before the option
        body["fee_model"] = fees
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
w=['2025-01-01','2025-02-01'];p=['AAAUSDT','BBBUSDT'];fees=[5.0,10.0,5.0];print(json.dumps({'science_case':'same window/pool/signal, first fee/reprice/retry','tested_fee_bps':fees,'xs':[question_id('xs',['mom',24,0,24,.2],w,p,f,600.,2) for f in fees],'alpha':[alpha_id('ret_1h',24,.2,w,p,f,600.,2) for f in fees]}, sort_keys=True))
PY
