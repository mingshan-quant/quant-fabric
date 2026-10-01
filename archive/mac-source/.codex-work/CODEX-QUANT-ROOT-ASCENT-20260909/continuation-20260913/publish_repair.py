"""Reuse the reviewed 112 transaction machinery for the probe-only successor."""
from pathlib import Path
import sys
import types
B=Path(__file__).resolve().parent

def module(text,name):
 m=types.ModuleType(name);m.__file__=str(B/(name+'.py'));exec(compile(text,m.__file__,'exec'),m.__dict__);return m

if __name__=='__main__':
 action=sys.argv[1]
 if action in ('collect','build'):
  text=(B/'prepare_publication.py').read_text().replace('112','113').replace('111','112')
  text=text.replace("P = B / 'publication'","P = B / 'publication113'")
  text=text.replace("OLD = B.parent / 'research/claim-no-result-20260911'","OLD = B / 'publication'")
  text=text.replace("B/'worker'/n","B/'worker-repair'/n")
  for before,after in {
    '85656bd405bacfba32c4e48543e142f2f41720004f5bada075668f37bca9596b':'5bbbe0a1cf144027cc05932c8199b84ea92b9f5260de26eb4ad03a61f5f4c200',
    '46b323497bb31f0e873c5b52712fdce5d1021a49b50f9190eae21e00bc4ebfc0':'816ab3ab05bb112e945026d3dac9ec17696b0282a223e57ba3b53e993bd414df'}.items():
   text=text.replace(before.replace('112','113').replace('111','112'),after)
  m=module(text,'prepared_113');getattr(m,action)()
 else:
  text=(B/'deploy_worker.py').read_text().replace('112','113').replace('111','112')
  text=text.replace("'publication'","'publication113'").replace("'publication/","'publication113/")
  text=text.replace("'publication-tests.json'","'publication113-tests.json'")
  text=text.replace("'worker'","'worker-repair'").replace("'worker/'","'worker-repair/'")
  text=text.replace("'worker-stage-receipt.json'","'worker113-stage-receipt.json'")
  text=text.replace("'worker-'","'worker113-'")
  m=module(text,'deployed_113')
  if action=='stage':m.upload()
  elif action=='test':m.test()
  elif action in ('dry-run','publish','rollback'):m.action(action)
  else:raise SystemExit('unknown action')
