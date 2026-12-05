from pathlib import Path
import ast,hashlib
args=Path('/proc/221151/cmdline').read_bytes().split(b'\0')
roots=[x.decode() for x in args if b'official-2026.11-' in x and x.endswith(b'/rootfs/freqtrade')]
assert len(roots)==1
root=Path(roots[0]); paths=[root/'freqtrade/exchange/exchange.py',root/'freqtrade/exchange/common.py']
for path in paths:
 data=path.read_bytes();tree=ast.parse(data); print('PATH',path,'SHA256',hashlib.sha256(data).hexdigest())
 lines=data.decode().splitlines()
 for n in ast.walk(tree):
  if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in ('_async_get_candle_history','_process_ohlcv_df','retrier_async'):
   start=min([n.lineno]+[d.lineno for d in n.decorator_list]);print('\n###',n.name,start,n.end_lineno);print('\n'.join(f'{i}: {lines[i-1]}' for i in range(start,n.end_lineno+1)))
