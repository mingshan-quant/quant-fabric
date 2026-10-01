"""Fresh bounded intake, identity, authority and prior acceptance evidence."""
from context import B, REMOTE, run, save, stage_files, prior
import hashlib
import json

paths = [B/n for n in ("OWNER_CONTINUATION.txt", "OWNER_CONTINUATION.txt.metadata.json", "OPERATING_PROFILE.received.md", "OPERATING_PROFILE.received.md.metadata.json")]
receipt = stage_files(paths)
receipt.update(mission=B.parent.name, continuation="QF-20260913-PAIRED-ENGINE-READINESS-CLOSURE-R1", scope="same-root engineering and consumer-proved capacity; no new allocation or reopen", source_url="https://drive.google.com/file/d/13KiOl92CEBUSLkU5kvX54RXSBFWhrVw4/view")
save("intake-receipt.json", receipt)
stage_files([B/"intake-receipt.json", B/"context.py", B/"intake_p0.py"])
extra = r'''
out["current_acceptance"]={}
for p in [R/"04_reports/research_operating_accept_20260913_R1.json",D/"research-operating-20260913/frozen/delivery-manifest.json",R/"11_packages/worker/current.json"]:
 if p.is_file():
  raw=p.read_bytes();out["current_acceptance"][str(p)]={"sha256":hashlib.sha256(raw).hexdigest(),"text":raw.decode()}
out["root_rules"]={str(p):p.read_text() for p in [R/"AGENTS.md",D/"AGENTS.md"] if p.is_file()}
'''
code = prior.CODE.replace('print(json.dumps(out,ensure_ascii=False))', extra+'\nprint(json.dumps(out,ensure_ascii=False))')
p0 = run(code, 120)
save("initial-p0.json", p0)
print(json.dumps({"at":p0["at"],"worker":p0["worker"],"services":p0["services"],"capacity":p0["capacity"],"canonical_head":p0["canonical_head"],"acceptance_paths":list(p0["current_acceptance"]),"rules":p0["root_rules"]},ensure_ascii=False))
