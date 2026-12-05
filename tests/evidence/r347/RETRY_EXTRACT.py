from pathlib import Path
import hashlib
args=Path('/proc/221151/cmdline').read_bytes().split(b'\0')
roots=[x.decode() for x in args if b'official-2026.11-' in x and x.endswith(b'/rootfs/freqtrade')]
assert len(roots)==1
p=Path(roots[0])/'freqtrade/exchange/common.py'; data=p.read_bytes(); lines=data.decode().splitlines();print('PATH',p,'SHA256',hashlib.sha256(data).hexdigest())
for i,line in enumerate(lines):
 if line.startswith('def retrier_async') and not line.rstrip().endswith('...'):
  for j in range(i,min(len(lines),i+100)):
   if j>i and lines[j] and not lines[j][0].isspace() and not lines[j].startswith('#'): break
   print(f'{j+1}: {lines[j]}')
