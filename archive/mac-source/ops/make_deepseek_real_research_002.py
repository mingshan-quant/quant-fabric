import json
from pathlib import Path

source = Path("ops/local01_deepseek_real_research_20260821_001.json")
target = Path("ops/local01_deepseek_real_research_20260821_002.json")
payload = json.loads(source.read_text(encoding="utf-8"))
task = payload["tasks"][0]
task_id = "codex-v8-deepseek-real-research-bnb-microstructure-20260821-002"
task["task_id"] = task_id
task["params"]["challenge_nonce"] = "codex-v8-real-research-bnb-microstructure-20260821-002"
task["params"]["research_request"] = (
    "Using only this non-fixture Binance USDT-M Futures perpetual artifact, formulate at most one "
    "falsifiable economic mechanism hypothesis relating basis, open interest, and taker buy/sell "
    "structure. State whether evidence is sufficient, abstain when it is not, list falsifiers and "
    "data limitations, and identify the exact Freqtrade follow-up needed. Do not make a trade recommendation."
)
target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(target)
