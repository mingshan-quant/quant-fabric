from pathlib import Path
import hashlib,re
args=Path('/proc/221151/cmdline').read_bytes().split(b'\0')
roots=[Path(x.decode()) for x in args if b'official-2026.11-' in x and x.endswith(b'/rootfs/freqtrade')]
boot=[Path(x.decode()) for x in args if x.endswith(b'/executor/freqtrade_bootstrap.py')]
assert len(roots)==len(boot)==1
paths=[roots[0]/'freqtrade/exchange/exchange.py',roots[0]/'freqtrade/exchange/binance.py',boot[0],boot[0].with_name('freqtrade_consumer.py')]
pattern=re.compile(r'ohlcv_params|_ft_has_params|ccxt_config|ccxt_async_config|paginate|build_ft_has')
for p in paths:
 data=p.read_bytes(); print('PATH',p,'SHA256',hashlib.sha256(data).hexdigest())
 for i,line in enumerate(data.decode().splitlines(),1):
  if pattern.search(line): print(f'{i}: {line}')
