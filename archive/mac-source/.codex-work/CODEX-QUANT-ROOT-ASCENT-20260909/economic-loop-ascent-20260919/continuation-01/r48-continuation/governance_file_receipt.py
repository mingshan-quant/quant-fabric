"""File-only operating judgment: no execution of the refused native probe."""
import json
import sys
from pathlib import Path

W=Path(__file__).resolve().parent
sys.path.insert(0,str(W.parent))
from context import run,save,REMOTE
out=run('BASE='+repr(REMOTE+'/r48-continuation')+'\n'+r'''
import datetime,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'abstention-file-governance';O=B/'abstention-governance-completion-r2'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen
assert (O/'exit.json').exists() and not D.exists()
prompt="""Hermes operational governance, not Builder or independent engineering Acceptor. Same R48 Mission.
This is a FILE-ONLY limited operational receipt. Terminal/execution tools are deliberately NOT enabled. Do NOT execute, repackage or work around the script refused by the earlier single-query session. The refused probe remains unexecuted and is NOT needed for this narrower judgment. All old sessions remain stopped. Do not claim its checks happened.
Use only the permitted file reader to read the exact source packet and finite parent envelope below. Then write a small decision JSON to the exact output path. No searches, broad scans or source scripts. You are allowed to say UNKNOWN; do not perform new computations or call another provider/Worker. The source packet is Builder-extracted and hash-referenced, so mark unverified fields appropriately rather than call this independent verification.
Answer: which of the model's abstention reasons follow from the visible source description, which are only unproven/model-visibility claims, and what is the most valuable next lawful research-governance action? In particular, absent precomputed feature columns do not by themselves prove an OHLCV transform cannot be expressed, and exposed negative results do not establish family impossibility. Do not infer an edge or missing observations. Distinguish a true new source from re-expression of existing data and respect dedup and costs.
Write decision.json with role OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR, source references, caveats, finite-parent bounds exactly as declared (do not issue a grant), no-new-execution/no-refund, current receiver versus proven persistent consumer, and bounded reopening/stop conditions. No registry/admission/config/code edits, no economic acceptance. Do not let an inability to recompute become an assertion all sources are absent. Reserve the final tool action for the receipt, using the native file writer, not a shell command. Four turns/240 seconds; no automatic retry.
"""
prompt+='\nSOURCE PACKET: '+str(B/'abstention-governance-completion/evidence-extract.json')
prompt+='\nPARENT ENVELOPE: '+str(B/'parent-allocation/envelope.json')
prompt+='\nEXACT OUTPUT: '+str(D/'decision.json')+'\n'
frozen(D/'request.md',prompt.encode())
runner=(O/'runner.py').read_text().replace("'terminal,file'","'file'").replace("'210s'","'270s'").replace("'6'","'4'").replace("'180'","'240'")
frozen(D/'runner.py',runner.encode())
H=(R/'06_services/hermes/hermes-agent').resolve()
with (D/'launcher.log').open('xb') as f:
 p=subprocess.Popen([str(H/'venv/bin/python'),'-B',str(D/'runner.py')],cwd=D,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':p.pid,'directory':str(D),'tools':'file only; no interpreter execution','refused_probe_executed':False,'old_session_resumed':False,'approval_policy_unchanged':True}))
''',60)
save('r48-continuation/abstention-file-governance-launch.json',out)
print(json.dumps(out))
