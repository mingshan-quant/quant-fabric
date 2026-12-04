"""Replay the frozen cost-probe paper-risk readers with synthetic inputs, without a signer or venue."""
import hashlib
import json
from pathlib import Path
import sys


PINS = {
    "core/producer/generated_return_package.py": "3aae90111f489e54dd3826dc0e315c6b72dbdfeb",
    "core/producer/generated_return_risk.py": "f0cad77b33f7655ae5ff05d61f80955d16ffa222",
    "core/producer/generated_return_replay.py": "9d086f5a1ebe613f02c345e97186176a040a8e23",
    "producer/generated_return_probe.py": "440fbb19c50cbd5493289e0f8c3b8709f2f20710",
    "producer/paper_account_snapshot.py": "c078a0d2804e7ce156b4f95575a50c1125490a1f",
}
repo = Path(sys.argv[1]).resolve()
for name, expected in PINS.items():
    data = (repo / name).read_bytes()
    if hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest() != expected:
        raise ValueError("source mismatch: " + name)
sys.path[:0] = [str(repo), str(repo / "core/producer")]
import generated_return_package as package
import supply_core as storage
from producer.generated_return_probe import LOCAL_IMAGE_11

def at(hms):
    return "2026-12-04T" + hms + "Z"

def enc(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()

pid = "a" * 64
owner = "b" * 64
pairs = ["BTC/USDT:USDT", "ETH/USDT:USDT", "XRP/USDT:USDT", "SOL/USDT:USDT"]
folder = "/papers/return1h-" + owner
config = dict(dry_run=True, force_entry_enable=False, position_adjustment_enable=False, dry_run_wallet=1000,
              exchange=dict(pair_whitelist=pairs), db_url="sqlite:///" + folder + "/trades.dryrun.sqlite",
              qf_return_paper=dict(freeze_sha256=owner))
freeze = dict(forward_start=at("14:00:00"), engine_transition=dict(engine="2026.11", image=LOCAL_IMAGE_11,
              scope="NEW_INDEPENDENT_NATIVE_BOOK", predecessor_freeze="c" * 64))
first, running, last = at("13:59:00"), at("13:59:50"), at("14:00:40")
image_id = LOCAL_IMAGE_11.split("@")[1]
lines = [
    first + " freqtrade 2026.11",
    running + " freqtrade.worker - INFO - Bot heartbeat RUNNING",
    last + " freqtrade.worker - INFO - Bot heartbeat RUNNING",
]
log = ("\n".join(lines) + "\n").encode()
container = dict(id=pid, image=image_id, running=True, restarts=0, created=at("13:58:00"), started=first,
                 log={"Type": "json-file", "Config": {"mode": "blocking"}})
start = dict(returncode=0, container=pid, image=image_id, config=folder + "/config.json", freeze_sha256=owner,
             config_sha256=storage.digest(enc(config)), start=freeze["forward_start"])
initial = dict(frozen_id=owner, cfg_sha256=start["config_sha256"], backup_ref=Path(folder).name,
               valid_from=start["start"], dry_run=True, pid1_is_freqtrade=True, sqlite_owner_matches=True,
               pairs=pairs, orders=0, all_trades=0, open_trades=0, observed=running)
obs = dict(container=container, checked_until=at("14:01:05"), raw_size=len(log), sha256=storage.digest(log),
           line_count=len(lines), first=first, last=last)
sources = dict(start=enc(start), initial=enc(initial), observation=enc(obs), log=log)
kwargs = dict(config=config, freeze=freeze, config_raw=enc(config), registration_id="d" * 64,
              prepared_at=at("14:01:10"), trades=[], orders=[])
sampling = dict(start=start["start"], end=at("14:05:00"))

def evaluate(raws, prepared, end):
    try:
        window = package.risk_window(raws, **dict(kwargs, prepared_at=prepared))
        package._check_sampling_coverage(window, dict(sampling, end=end), prepared)
        return dict(result="COVERED", opened_or_closed_paper_trades=window["trade_count"],
                    native_paper_orders=window["native_orders"], drawdown_upper_bound=window["drawdown_fraction"],
                    last=window["last"])
    except ValueError as error:
        return dict(result=type(error).__name__, reason=str(error))

new_last = at("14:01:02")
new_log = log + (new_last + " freqtrade.worker - INFO - Bot heartbeat RUNNING\n").encode()
new_sources = dict(sources, log=new_log, observation=enc(dict(obs, last=new_last, line_count=4,
                  raw_size=len(new_log), sha256=storage.digest(new_log))))

cases = {
    "no_completed_trades_latest_closed_minute": evaluate(sources, at("14:01:10"), sampling["end"]),
    "identical_source_50_seconds_later": evaluate(sources, at("14:02:00"), sampling["end"]),
    "fresh_but_sampling_deadline_reached": evaluate(sources, at("14:01:10"), at("14:01:10")),
    "refreshed_raw_log_same_expired_sampling_deadline": evaluate(new_sources, at("14:01:10"), at("14:01:10")),
    "same_refreshed_log_open_sampling_deadline": evaluate(new_sources, at("14:01:10"), sampling["end"]),
    "wrong_log_digest": evaluate(dict(sources, observation=enc(dict(obs, sha256="f"*64))),
                                 at("14:01:10"), sampling["end"]),
}
assert cases["no_completed_trades_latest_closed_minute"]["result"] == "COVERED"
assert cases["identical_source_50_seconds_later"]["reason"] == "return_prepare_current_paper_observation_missing"
assert cases["fresh_but_sampling_deadline_reached"]["reason"] == "return_prepare_current_paper_observation_missing"
assert cases["refreshed_raw_log_same_expired_sampling_deadline"]["reason"] == "return_prepare_current_paper_observation_missing"
assert cases["same_refreshed_log_open_sampling_deadline"]["result"] == "COVERED"
assert cases["wrong_log_digest"]["reason"] == "return_prepare_lifecycle_original_changed"
print(json.dumps({"scope":"isolated generated-return cost-probe risk_window and _check_sampling_coverage only",
                  "input":"synthetic 2026.11 empty dry-run book and original-format heartbeat bytes",
                  "pins":PINS,"cases":cases}, indent=2, sort_keys=True))
