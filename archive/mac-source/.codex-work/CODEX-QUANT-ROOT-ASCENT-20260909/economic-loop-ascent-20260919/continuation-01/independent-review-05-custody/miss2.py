import hashlib, json, os
CONT = "/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01"
pins = json.load(open(CONT + "/completion-closure-r2/candidate/qf_research_profile_pins.json"))
t = open(CONT + "/chain-evidence/20260920T014635921094Z.json", encoding="utf-8", errors="replace").read()
miss = [{"pkg": p["name"], "file": f, "h": h} for p in pins["packages"] for f, h in p["files"].items() if h not in t]
print("missing from chain-evidence raw:", json.dumps(miss, ensure_ascii=False))
p2 = json.load(open(CONT + "/main-grammar-r6-pins.json"))
print("main-grammar-r6-pins:", json.dumps(p2, ensure_ascii=False)[:900])
