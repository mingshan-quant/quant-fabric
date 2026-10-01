"""Append a scoped runtime attachment to the existing frozen Builder target."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket

R = Path('/opt/quant-fabric')
D = R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
assert socket.gethostname() == 'cloud-hub-01'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
parent_sha = '96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'
assert sha((D/'closure_R2_manifest.json').read_bytes()) == parent_sha
assert sha((R/'00_root_seed/current_root_package.json').read_bytes()) == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
pins = {
    'research/worker-recovery-20260909T185636Z.json':'578f173fa48a41f0cba197416963b490a6a3b2ab925a7815bec67a439fec40da',
    'research/worker109-continuity-result.json':'8322b8b469ad27974e8c5198fd1f4e9a24fd85789b050295076b0e635d067c70',
    'research/v9-result.json':'b4095b7cf605748d9155fddbbbde9e51752d81e660201d2388dcf1ac94bba7a5',
    'research/v9-native.zip':'0d9a750fd840946d7334d4400489cec7e3eae213bda299e8fbfcce30207c22a9',
    'knowledge/r2-received/mission-transition-20260909T185819Z/receipt.json':'90f7e10fc0d75cfc21a109c48a8207bc0951bbd5cea21d9d97c6bfc931e5ccf3',
}
inventory = []
for relative, expected in pins.items():
    p = D/relative
    assert p.resolve() == p and not p.is_symlink()
    raw = p.read_bytes()
    assert sha(raw) == expected, relative
    inventory.append({'path':str(p), 'sha256':expected, 'bytes':len(raw)})
raw = json.loads((D/'research/v9-result.json').read_bytes())
assert raw['status_ok'] is True
artifact = raw['research_input_artifact']
assert artifact['ok'] is True and artifact['source_mode'] == 'hub_prepared_offline'
assert artifact['bundle_sha256'] == 'a67df7cdd21ad29910587f5790f07a6d256247615ba238ade905f880a66f89b6'
assert artifact['manifest_sha256'] == '4b2a42ab0aad49eaf00bdc6b7ea8a6cdec9e1f68f5fc53cd43942709524b7c1f'
assert raw['no_trading_started'] is True and raw['no_stale_or_future_fill'] is True
assert raw['structured_backtest_result']['total_trades'] == 7
proof = {
    'schema_version':'builder_post_freeze_runtime_attachment_v1',
    'task_id':'CODEX-QUANT-ROOT-ASCENT-20260909',
    'created_at':datetime.now(timezone.utc).isoformat(),
    'role':'RUNTIME_EVIDENCE_ATTACHMENT_NOT_NEW_DELIVERY_OR_ACCEPTANCE',
    'parent_manifest_path':str(D/'closure_R2_manifest.json'),
    'parent_manifest_sha256':parent_sha,
    'parent_delivery_identity':'a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd',
    'frozen_target_mutated':False,
    'evidence':inventory,
    'proven':[
        'Native update090 activated Worker109 with exact published identity',
        'Native lease-continuity task ran for 180 seconds with 18 consistent checkpoints and uploaded raw evidence',
        'Existing observer dispatched registered v9 successor at 18:55:09Z and Worker claimed at 18:55:29Z',
        'Actual deterministic validator returned success at 18:55:59Z with seven development trades',
        'Compact workspace materialization and offline bundle verification succeeded without changing the v8 economic intent',
        'Native task/result/evidence persistence and lease-fenced terminal release were observed',
    ],
    'v9_execution':{'task_id':'root-ascent-20260909-v8-direction-control-001-io-repair1','native_source_commit':2817,'evidence_commit':2818,'result_commit':2819,'terminal_release_commit':2821,'native_profit_before_separate_slippage':raw['structured_backtest_result']['profit_total_abs'],'classification':'EXPOSED_DEVELOPMENT_DIRECTION_CONTROL_NOT_INDEPENDENT_POSITIVE'},
    'economic_promotion':False,
    'budget':{'ceiling':6,'charged':6,'remaining':0,'automatic_new_experiment_authorized_here':False},
    'worker_owner_action':'NONE_FOR_THIS_RECOVERY',
    'harness_os_repair':{'dispatched':False,'reason':'Recovery is proven; existing profile repair is not generic Windows/VPN/Worker repair'},
    'limits':['No claim of every future reboot or sustained profitable production','Independent acceptance is still required','Owner reboot/VPN report is not independent proof of the former timeout cause','This attachment does not close Hub long-term Drive authorization or other original Mission obligations'],
    'existing_consumers':['observer_candidate_bridge via research_program_state.json','Hermes independent review of original R2 target and fresh native evidence'],
    'new_scheduler_or_task_created':False,
}
out = D/'research/post-freeze-worker-recovery.json'
data = (json.dumps(proof,ensure_ascii=False,indent=2)+'\n').encode()
with out.open('xb') as f:
    f.write(data)
assert sha(out.read_bytes()) == sha(data)
print(json.dumps({'path':str(out),'sha256':sha(data),'files_rehashed':len(inventory),'independent_acceptance':False}))
