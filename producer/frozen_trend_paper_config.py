"""Render one independent frozen member for the ordinary keyless Freqtrade paper engine."""
import hashlib
import json
from pathlib import Path


def render(plan_bytes, group_bytes, member, papers_root):
    group = json.loads(group_bytes)
    registered = group["candidates"][member]
    if hashlib.sha256(plan_bytes).hexdigest() != registered["development_plan_sha256"]:
        raise ValueError("paper_member_plan_changed")
    plan = json.loads(plan_bytes)
    recipe = registered["recipe"]
    if plan["recipe_identity"] != recipe or member not in ("ETH", "BNB"):
        raise ValueError("paper_member_recipe_changed")
    cfg = plan["base_config"]
    ex = cfg["exchange"]
    if cfg["dry_run"] is not True or any(ex.get(k) for k in
            ("key", "secret", "password", "uid", "apiKey", "walletAddress", "privateKey")):
        raise ValueError("paper_keyless_config_required")
    if ex["name"] != "binance" or ex["pair_whitelist"] != [recipe["pair"]]:
        raise ValueError("paper_member_market_changed")
    digest = hashlib.sha256(group_bytes).hexdigest()
    folder = Path(papers_root) / ("trend4h-" + digest + "-" + member.lower())
    cfg.update(strategy="QFFrozen4hPaper", strategy_path=str(folder/"strategies"),
               user_data_dir=str(folder/"user_data"), datadir=str(folder/"user_data"/"data"),
               db_url="sqlite:///"+str(folder/"trades.dryrun.sqlite"), timeframe=recipe["timeframe"],
               qf_trend_paper=dict(group_sha256=digest, member=member))
    # Use the existing paper network and the SDK's public endpoints. An offline
    # replay's custom ccxt API URLs are not usable on the ordinary paper bridge.
    ccxt = dict(ex.get("ccxt_config", {}))
    history_urls = ccxt.pop("urls", {})
    legacy = {"api": {"fapiPublic": "http://qf-public-egress:8080/https://fapi.binance.com/fapi/v1"}}
    if history_urls and history_urls != legacy:
        raise ValueError("paper_exchange_endpoint_unrecognized")
    cfg["exchange"] = dict(ex, ccxt_config=ccxt, skip_pair_validation=False, enable_ws=False)
    return cfg
