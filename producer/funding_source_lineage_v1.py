"""Verify an explicitly declared archived REST-page window projection.

This binds bytes and selection; a caller must establish the index's authority.
"""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


def _json(raw):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('funding_parent_duplicate_json_key')
            result[key]=value
        return result
    return json.loads(raw,object_pairs_hook=pairs,
                      parse_constant=lambda _:(_ for _ in ()).throw(ValueError('funding_parent_nonfinite')))


def _read(root,pin):
    if type(pin) is not dict or set(pin)!={'path','bytes','sha256'}:
        raise ValueError('funding_parent_pin')
    root=Path(root).resolve(strict=True);relative=Path(pin['path']) if type(pin['path']) is str else None
    if (relative is None or relative.is_absolute() or '..' in relative.parts
            or type(pin['bytes']) is not int or not 0<pin['bytes']<=8_000_000
            or type(pin['sha256']) is not str or len(pin['sha256'])!=64):
        raise ValueError('funding_parent_pin')
    path=root/relative
    if path.resolve()!=path or not path.is_file():raise ValueError('funding_parent_source_changed')
    raw=path.read_bytes()
    if len(raw)!=pin['bytes'] or hashlib.sha256(raw).hexdigest()!=pin['sha256']:
        raise ValueError('funding_parent_source_changed')
    return raw


def verify(root,parent,symbol,start_ms,end_ms,captured_bytes):
    if (type(parent) is not dict or set(parent)!={'index','page','start_ms','end_ms'}
            or type(symbol) is not str or type(start_ms) is not int or type(end_ms) is not int
            or parent['start_ms']!=start_ms or parent['end_ms']!=end_ms or start_ms>=end_ms
            or type(captured_bytes) is not bytes):
        raise ValueError('funding_parent_scope')
    index=_json(_read(root,parent['index']));original=_json(_read(root,parent['page']))
    entries=index.get(symbol) if type(index) is dict else None
    if (type(entries) is not list or not any(type(p) is dict and p.get('sha256')==parent['page']['sha256']
            and p.get('bytes')==parent['page']['bytes'] for p in entries) or type(original) is not list):
        raise ValueError('funding_parent_index_mismatch')
    selected=[];previous=-1
    for row in original:
        if (type(row) is not dict or row.get('symbol')!=symbol or type(row.get('fundingTime')) is not int
                or row['fundingTime']<=previous or type(row.get('fundingRate')) is not str
                or type(row.get('markPrice')) is not str):
            raise ValueError('funding_parent_event')
        previous=row['fundingTime']
        try:rate=Decimal(row['fundingRate']);mark=Decimal(row['markPrice'])
        except InvalidOperation as exc:raise ValueError('funding_parent_decimal') from exc
        if not rate.is_finite() or not mark.is_finite() or mark<=0:
            raise ValueError('funding_parent_decimal')
        if start_ms<=previous<end_ms:selected.append(row)
    captured=_json(captured_bytes)
    if not selected or captured!=selected:
        raise ValueError('funding_parent_window_changed')
    return {'original_rows':len(original),'selected_rows':len(selected)}
