import hashlib
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
done = subprocess.run([sys.executable,'-B',str(here/'test_exact_purge.py')],
    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,check=True)
(here/'fresh-tests.txt').write_text(done.stdout)
names = ('run_recheck.py','fresh-recheck.json','diagnose_refs.py','run_diagnosis.py',
         'reference-diagnosis.json','exact_purge.py','test_exact_purge.py','fresh-tests.txt',
         'FRESH_RETIREMENT_RECHECK.md','seal_recheck.py')
(here/'FRESH_RECHECK_SHA256SUMS').write_text(''.join(
    hashlib.sha256((here/name).read_bytes()).hexdigest()+'  '+name+'\n' for name in sorted(names)))
print(done.stdout)
print('Sealed read-only HOLD evidence; Hub purge never invoked.')
