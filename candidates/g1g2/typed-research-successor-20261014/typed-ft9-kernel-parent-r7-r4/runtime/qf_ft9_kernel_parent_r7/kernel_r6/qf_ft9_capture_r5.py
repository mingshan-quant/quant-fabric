"""Explicit bounded encoding of the original in-memory result, no default=str.

Stdlib datetime/timedelta/Decimal follow the original misc encoder's textual
representation. NumPy support is limited to loaded native scalar/ndarray
descriptors and finite numeric dtypes; frames/custom objects refuse intact.
No entry is removed, monetary value rounded or unsupported value set to zero.
"""
from datetime import datetime,date,timedelta
from decimal import Decimal
import json
import math
import sys
import types

MAX_NODES=262144
MAX_STATS=4*1024*1024
MAX_META=1024*1024

def need(ok,code):
 if not ok:raise ValueError('FT9_capture_r5:'+code)

def normalise(value,limit):
 count=0;upper=0;active=set()
 np=sys.modules.get('numpy')
 if np is not None:need(type(np) is types.ModuleType and np.__name__=='numpy','numpy_module_shape')
 def visit(obj,depth):
  nonlocal count,upper
  count+=1;upper+=8;need(count<=MAX_NODES and depth<=32 and upper<=limit,'result_tree_bound')
  kind=type(obj)
  if kind in (dict,list,tuple):
   need(id(obj) not in active,'cyclic_result');active.add(id(obj))
   if kind is dict:
    need(all(type(k) is str and len(k)<=1024 for k in obj),'result_keys')
    upper+=sum(len(k.encode())*6+4 for k in obj);need(upper<=limit,'result_byte_bound')
    out={k:visit(v,depth+1) for k,v in obj.items()}
   else:out=[visit(v,depth+1) for v in obj]
   active.remove(id(obj));return out
  if kind is str:
   upper+=len(obj.encode())*6+2;need(upper<=limit,'result_string_bound');return obj
  if kind is int:need(obj.bit_length()<=4096,'result_integer_bound');upper+=obj.bit_length()+4;return obj
  if kind is float:need(math.isfinite(obj),'nonfinite_result');upper+=32;return obj
  if obj is None or kind is bool:return obj
  if kind in (datetime,date,timedelta,Decimal):
   if kind is Decimal:need(obj.is_finite(),'nonfinite_decimal')
   text=str(obj);upper+=len(text.encode())*6+2;need(upper<=limit,'result_text_bound');return text
  if np is not None and kind.__module__=='numpy' and vars(np).get(kind.__name__) is kind:
   if kind.__name__=='ndarray':
    need(type(vars(kind).get('tolist')) is types.MethodDescriptorType,'numpy_array_descriptor')
    need(obj.dtype.kind in ('b','i','u','f') and obj.ndim<=2 and obj.size<=MAX_NODES-count,'finite_numeric_array')
    return visit(obj.tolist(),depth+1)
   item=getattr(kind,'item',None)
   need(type(item) is types.MethodDescriptorType and kind.__name__ in
        ('bool','bool_','int8','int16','int32','int64','uint8','uint16','uint32','uint64','float16','float32','float64'),
        'numpy_scalar_descriptor')
   return visit(item(obj),depth+1)
  raise ValueError('FT9_capture_r5:unsupported_result_type')
 result=visit(value,0)
 raw=json.dumps(result,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
 need(0<len(raw)<=limit,'encoded_result_bound')
 return result,raw

def raw_results(original_results,strategy_name):
 need(type(original_results) is dict and set(original_results)=={'strategy','metadata','strategy_comparison'},'original_result_fields')
 need(type(original_results['strategy']) is dict and set(original_results['strategy'])=={strategy_name} and
      type(original_results['metadata']) is dict and set(original_results['metadata'])=={strategy_name},'one_actual_result_strategy')
 result,stats=normalise({'strategy':original_results['strategy'],'strategy_comparison':original_results['strategy_comparison']},MAX_STATS)
 _,meta=normalise(original_results['metadata'],MAX_META)
 trades=result['strategy'][strategy_name].get('trades');total=result['strategy'][strategy_name].get('total_trades')
 need(type(trades) is list and len(trades)<=1000 and type(total) is int and total==len(trades),'complete_actual_trade_count')
 need(type(result['strategy_comparison']) is list and len(result['strategy_comparison'])<=1,'finite_comparison')
 return stats,meta
