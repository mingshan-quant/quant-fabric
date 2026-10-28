"""Run the bounded local synthetic suite; no Root, network or subprocess actuator."""
from pathlib import Path
import hashlib,json,os,re,subprocess,sys
HERE=Path(__file__).resolve().parent
FILES=['tests/test_future_candidate.py']+['verification_repo/tests/'+n for n in (
 'test_r41_cost_quote_window_v2.py','test_r41_cost_quote_units_v2.py',
 'test_r41_cost_window_seal_v1.py','test_r41_cost_quote_wiring_v2.py','test_r41_cost_quote_wiring_edges.py')]

def main():
 results=[]
 for name in FILES:
  p=subprocess.run([sys.executable,'-B','-I',str(HERE/name)],capture_output=True,text=True,
   env={**os.environ,'TMPDIR':str(HERE/'tmp')},timeout=60)
  stem='FINAL_'+Path(name).stem
  (HERE/'logs'/str(stem+'.stdout')).write_text(p.stdout)
  (HERE/'logs'/str(stem+'.stderr')).write_text(p.stderr)
  match=re.search(r'Ran (\d+) tests?',p.stderr)
  results.append({'test':name,'exit':p.returncode,'count':int(match[1])if match else None,
   'skips':'skipped' in p.stderr,'stderr':'logs/'+stem+'.stderr'})
  if p.returncode or not match:raise RuntimeError('TEST_FAILED:'+name)
 manifest=json.loads((HERE/'original/SOURCE62_MANIFEST.json').read_bytes())
 for name,pin in manifest['files'].items():
  raw=(HERE/'verification_repo'/name).read_bytes()
  assert pin=={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()},name
 out={'python':sys.executable,'python_version':sys.version,'tests':results,
  'total':sum(r['count']for r in results),'actual':True,'Root':False,'network':False,'Windows':False,
  'source62_all27_still_exact':True}
 (HERE/'TEST_RESULTS.json').write_text(json.dumps(out,sort_keys=True,indent=2)+'\n')
 print(json.dumps({'tests':out['total'],'passed':True,'source62_all27_still_exact':True}))

if __name__=='__main__':main()
