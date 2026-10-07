"""Pinned upstream pure-function probe; synthetic frames, no Freqtrade import.

This is not an installed-library, data-provider, cache TTL or trading run.
Only the original one-hour mark contract is supported by the dependency doubles.
"""
import ast
import copy
from dataclasses import dataclass, field
from enum import Enum
import hashlib
from pathlib import Path
import types
from typing import Any, Callable, NoReturn

import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
PINS={
 'upstream/strategy_helper.py':'5435fb6752df7c8af2101e81b8ef86d0f3d8f17d285f63d895b2570732faa4e5',
 'upstream/informative_decorator.py':'8b2ea5ca1d4086f077e37fbe85d354e5675d008afc2ab3f459bf4ec4bec8b6ac',
 'upstream/exchange_utils_timeframe.py':'eff0ba69f833dabe101d4fa31f78a6709ab58a3dcedddc8c7e8cdffed4281dc6',
 'reuse/consume_candidate.py':'ab465ed19e756f8b2c884266cae1c2568f64a9329d3feb646280d6ac0200017e',
 'fixtures/rendered-strategy.py':'8a4e72696b9ef3857bb7fda1ca3f7e567117a1006b80e99a51d40ccdce9f60de',
 'fixtures/execution-contract.json':'28eed4d8054702d74d55c54309a198825b25257c248ba3641cffc41ec84d6cc6'}


def sha(raw):return hashlib.sha256(raw).hexdigest()


def checked(path,pin):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>131072:
        raise ValueError('pure_merge_source_path')
    raw=path.read_bytes()
    if sha(raw)!=pin:raise ValueError('pure_merge_source_pin')
    return raw


def selected(raw,names,ns):
    nodes=[n for n in ast.parse(raw).body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names]
    if {n.name for n in nodes}!=set(names):raise ValueError('pure_merge_fragment_set')
    module=ast.Module(body=nodes,type_ignores=[])
    exec(compile(module,'<pinned-upstream-pure-fragments>','exec'),ns)
    return ns


class MarkOnlyCandleType(Enum):
    MARK='mark'
    FUNDING_RATE='funding_rate'

    @classmethod
    def from_string(cls,value):
        if value!='mark':raise ValueError('synthetic_probe_mark_only')
        return cls.MARK


def one_hour_minutes(value):
    # CCXT is absent locally. This explicit boundary double is NOT its import.
    if value!='1h':raise ValueError('synthetic_probe_one_hour_only')
    return 60


class FakeDataProvider:
    def __init__(self,frame):self.frame=frame;self.calls=[]
    def market(self,pair):
        if pair!='BTC/USDT:USDT':raise ValueError('synthetic_probe_pair_only')
        return {'base':'BTC','quote':'USDT'}
    def get_pair_dataframe(self,pair,timeframe,candle_type):
        if (pair,timeframe,candle_type)!=('BTC/USDT:USDT','1h',MarkOnlyCandleType.MARK):
            raise ValueError('synthetic_probe_provider_scope')
        self.calls.append((pair,timeframe,candle_type.value))
        return self.frame.copy(deep=True)


def load():
    # Verify ALL original files before fragment execution, including the
    # original CCXT conversion source even though that dependency is doubled.
    raw={name:checked(HERE/name,pin) for name,pin in PINS.items()}
    ns={'__name__':'qf_pure_merge_fixture','pd':pd,'DataFrame':pd.DataFrame,
        'dataclass':dataclass,'field':field,'Callable':Callable,'Any':Any,'NoReturn':NoReturn,
        'timeframe_to_minutes':one_hour_minutes,'CandleType':MarkOnlyCandleType,
        'OperationalException':ValueError,'InformativeCache':dict,
        'get_candle_columns':lambda _:['date','open','high','low','close','volume'],
        '_INFORMATIVE_DATE_MERGE':'date_merge'}
    selected(raw['upstream/strategy_helper.py'],
             {'_PreparedInformative','_prepare_informative_pair','_merge_prepared_informative_pair','merge_informative_pair'},ns)
    ns['PopulateIndicators']=Callable[[Any,pd.DataFrame,dict],pd.DataFrame]
    selected(raw['upstream/informative_decorator.py'],
             {'InformativeCacheKey','_InformativeCacheEntry','InformativeData','informative',
              '__get_pair_formats','_format_pair_name','_raise_reserved_column_name',
              '_format_informative_column','_informative_dataframe_fingerprint',
              '_get_populated_informative_dataframe','_create_and_merge_informative_pair'},ns)
    original_class=next(n for n in ast.parse(raw['fixtures/rendered-strategy.py']).body if isinstance(n,ast.ClassDef))
    callback=copy.deepcopy(next(n for n in original_class.body if isinstance(n,ast.FunctionDef) and n.name=='populate_informative_0'))
    # Its ORIGINAL decorator is evaluated with the pinned upstream decorator.
    exec(compile(ast.Module(body=[callback],type_ignores=[]),'<original-informative-identity-callback>','exec'),ns)
    methods=selected(raw['reuse/consume_candidate.py'],{'generated_methods','evaluate'},
                     {'__name__':'qf_original_six_methods_fixture','ast':ast,'copy':copy,'sha':sha})
    import json
    contract=json.loads(raw['fixtures/execution-contract.json'])
    obj,method_pin=methods['generated_methods'](raw['fixtures/rendered-strategy.py'].decode(),contract)
    for name,before in raw.items():
        if (HERE/name).read_bytes()!=before:raise ValueError('pure_merge_source_changed')
    return ns,methods,obj,method_pin


def original_merge(ns,base,informative,cache=None):
    strategy=types.SimpleNamespace(timeframe='1h',config={'stake_currency':'USDT'},
        dp=FakeDataProvider(informative),_ft_informative_cache=cache)
    callback=ns['populate_informative_0'];inf_data=callback._ft_informative[0]
    merged=ns['_create_and_merge_informative_pair'](strategy,base.copy(deep=True),
        {'pair':'BTC/USDT:USDT'},inf_data,callback)
    return merged,strategy.dp.calls


def fixtures():
    # Ten structural candles only. They are not original market data, a new
    # candidate, a synthetic full history or an economic experiment.
    dates=pd.date_range('2000-01-01',periods=10,freq='h',tz='UTC')
    close=np.arange(100.,110.)
    base=pd.DataFrame({'date':dates,'timestamp_ms':dates.astype('int64')//1000000,
        'open':close,'high':close+1,'low':close-1,'close':close,'volume':1.})
    mark=base.drop(columns='timestamp_ms').copy()
    mark['close']=close+np.array([10.,10.,9.,9.,8.,8.,7.,7.,6.,6.])
    return base,mark
