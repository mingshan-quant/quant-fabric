from pathlib import Path
import hashlib
args=Path('/proc/221151/cmdline').read_bytes().split(b'\0')
roots=[Path(x.decode()) for x in args if b'official-2026.11-' in x and x.endswith(b'/official-site')]
assert len(roots)==1
root=roots[0]
for relative in ('ccxt/async_support/binance.py','ccxt/async_support/binanceusdm.py','ccxt/base/exchange.py'):
 p=root/relative
 if not p.exists(): print('MISSING',p);continue
 data=p.read_bytes();lines=data.decode().splitlines();print('PATH',p,'SHA256',hashlib.sha256(data).hexdigest())
 for i,line in enumerate(lines):
  if line.startswith('    async def fetch_ohlcv('):
   for j in range(i,len(lines)):
    if j>i and (lines[j].startswith('    def ') or lines[j].startswith('    async def ')):break
    print(f'{j+1}: {lines[j]}')
