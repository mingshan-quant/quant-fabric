"""Freeze the original mission's R2 successor, without signing Acceptance."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import stat

R = Path('/opt/quant-fabric')
ID = 'CODEX-QUANT-ROOT-ASCENT-20260909'
D = R/'04_reports'/ID
ROOT_SHA = 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
S1_SHA = '3dd7f1243b9b8b885e4e9150d2a75cb47f38fa91b9d9158c828e8c5efd8e656d'
S1_ID = 'bd804a25f5906f5c72a385b5c36b8334cc5622bc907f35699a6bdafb0e17a87d'
PINNED = {
    'closure_S1_manifest.json': S1_SHA,
    'research/v7-result.json': '1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c',
    'research/v7-native.zip': '0f11f202340f5022befa78f4da88c77ed3b5a0264425c26bde71cb3170157001',
    'research/v8-result.json': 'ea57f419b9adfdf17a36754bf2a3559a4cf508d9014097b0c3dad1cd0974aafa',
    'research/update088-result.json': '73b6be95976ba096acbd4077c3c52f75a4a697dbf8e93d62b94dca6f85c0c8c3',
    'research/update089-result.json': '5ac7e4b79aefe3eed24246e1ae6efcb9ef9bb6e0e1a7329e84af6b2edd3f085a',
    'research/read_r2_final.py': '723d56d799fa7179f15e4e34959f6f1c1bad878de0c473e5db90063fb3284b4e',
    'research/read_r2_final.pre-generation-probe.py': 'c8f7febe0007d500340bffc16c3cb269fd4f72dcec7a3b8e4320fa095bb92da6',
    'research/v7-economic-recompute/EVIDENCE.json': '49e4528a87d452669e52b52093888219ffa26a435c330ad016fd15d004a41733',
    'research/v7-economic-recompute/TEST_RECEIPT.json': '70d46a23cf76e615722fb5cc780648b9b06cec94369749e94c188371c076cda1',
    'research/local-materialization-recovery/freeze-receipt.json': '3cc21c25c07543a4099c95ab49c7c768f27ee02eb048e625b8f21d81f5fef3d2',
    'research/local-materialization-recovery/review/SUCCESSOR_TEST_RECEIPT.json': '5f0cb65f55ebbc9c5f576f9df4fb17ca1ac537c0a2c5d28f82bf3670bb082b1b',
    'research/local-materialization-recovery/transition-20260909T175640Z/receipt.json': '71aa5af6dcb1f84485c44c49bec00985b71c5c2f7db8522560743402a53c8431',
    'research/worker-v109-publication/transaction-108-to-109/transaction.json': '56ffe17d8c6dbfbadf4398861c67b1edc1115bfe9fc3463883f6466c83d5c865',
    'research/worker-v109-publication/transaction-108-to-109/result.json': 'f122ca9286c0363ab2d35d6b609b22fe4978615d3bce99a56e861c0440bee923',
    'research/hermes-user-manager/20260909T165948Z/receipt.json': '9b3a324cf41a2c2b59ff8f31cf0e96df12026509470b5d186f436686cf33d429',
    'research/notification-r2-candidate/preimage-20260909T164003Z/receipt.json': '224c50c612d0ecc693843dc89c94a71c92525267bd42469e06591583a23224f3',
    'knowledge/r2-context-v5/preimage-20260909T181318Z/receipt.json': '82a5ddc1739060300345efeaa107aa634da8cfad130aa2d6dbaa1a39dd23ab98',
    'research/hermes-component-review-904e55b5c15a872e-native-route-r1/execution_receipt.json': '428585b24321eeb0e019042365015598c48eb284eae988d23ae5d3b908d7a390',
}
LIVE = {
    '06_services/cloud-hub-api/main.py': '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92',
    '10_scripts/research_program_controller.py': 'a1b8f1d6b17aab8a0c5d062c668d274829a5675e9086760a5eb831e0d0692831',
    '10_scripts/research_program_recovery.py': '7f0ecb195c52d8ac3759fa4659102016450a589a2f804e7f348777a9625e42b4',
    '09_configs/hermes/scripts/canonical_delivery_notification_dispatch.py': 'aa73ca74d672da8ab2160d1fad81e6403cd725bfd42dbdf3590d12bf17690759',
}
AREAS = (
    'worker-v109', 'research/worker-v109-path-tests', 'research/v7-economic-recompute',
    'research/local-materialization-recovery',
    'research/worker-v109-publication',
    'research/notification-r2-candidate', 'research/hermes-user-manager/20260909T165948Z',
    'knowledge/r2-context-v5', 'knowledge/r2-context-update/scanner_p0',
    'knowledge/r2-received',
)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, expected=None):
    if not path.is_file() or path != path.resolve() or path.stat().st_size > 8*1024*1024:
        raise ValueError('unsafe_or_oversize:' + str(path))
    raw = path.read_bytes()
    if expected and sha(raw) != expected:
        raise ValueError('pin_mismatch:' + str(path))
    return raw


def enc(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+'\n').encode()


def write(path, raw):
    with path.open('xb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    path.chmod(stat.S_IRUSR | stat.S_IRGRP)


def main():
    signal.alarm(90)
    p = argparse.ArgumentParser()
    p.add_argument('--readback', required=True)
    p.add_argument('--registration-receipt', required=True)
    p.add_argument('--freeze', action='store_true')
    a = p.parse_args()
    helper = D/'research/deploy_api_pin_guard.py'
    read(helper, '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b')
    spec = importlib.util.spec_from_file_location('r2_host_check', helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    host = module.host_identity()
    read(R/'00_root_seed/current_root_package.json', ROOT_SHA)
    for name, pin in LIVE.items():
        read(R/name, pin)
    for name, pin in PINNED.items():
        read(D/name, pin)
    observed = D/a.readback
    registration = D/a.registration_receipt
    for path in (observed, registration):
        if not path.is_relative_to(D) or path != path.resolve():
            raise ValueError('scoped_receipt_required')
    fresh = json.loads(read(observed))
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(fresh['observed_at'])).total_seconds()
    if not 0 <= age <= 600 or fresh['root_pointer_sha256'] != ROOT_SHA:
        raise ValueError('fresh_root_bound_observation_required')
    reg_receipt = json.loads(read(registration))
    registry = json.loads(read(R/'09_configs/research_programs_v1.json'))
    active = [x for x in registry['programs'] if x.get('enabled')]
    if len(active) != 1 or active[0]['path'] != '11_packages/research_programs/carry-cashflow-development-20260909-v9/program.json':
        raise ValueError('v9_not_registered')
    natural = fresh['program_state']
    if not any(x.get('program_id') == 'carry-cashflow-development-20260909-v9' for x in natural.get('programs', [])):
        raise ValueError('natural_observer_not_yet_consumed_v9')
    if fresh['worker'].get('worker_version') not in ('1.1.23.108','1.1.23.109'):
        raise ValueError('new_runtime_requires_review')
    paths = {D/k for k in PINNED} | {observed, registration, Path(__file__).resolve(),
        D/'research/post-r2-session-window.json', D/'research/worker-v109-publication/ADAPTER_CORRECTION.json',
        D/'research/worker-v109-publication/publish_worker_v109.py', D/'research/worker-v109-publication/VERIFICATION.json',
        D/'research/worker-v109-publication/test_publication.py'}
    for area in AREAS:
        base = D/area
        if not base.is_dir() or base != base.resolve():
            raise ValueError('missing_scoped_area:' + area)
        for path in base.rglob('*'):
            if '__pycache__' not in path.parts and path.is_file() and path.suffix != '.pyc':
                paths.add(path)
    files = []
    for path in sorted(paths):
        raw = read(path)
        files.append({'path':str(path), 'sha256':sha(raw), 'size':len(raw), 'role':'scoped_frozen_evidence_or_dependency'})
    if len(files) > 700 or sum(x['size'] for x in files) > 80*1024*1024:
        raise ValueError('scope_size_bound')
    summary = {'task_id':ID, 'host':host, 'fact_cutoff':fresh['observed_at'],
        'mission_complete':False, 'independent_acceptance':False, 'canonical_acceptance':False,
        'worker':fresh['worker'], 'native_program_observation':natural,
        'registration_receipt':str(registration), 'registration_receipt_sha256':sha(read(registration)),
        'research_execution_budget':{'ceiling':6,'prior_charged':5,'repair_allocation':1,'refund':0,'further_allocation':0},
        'development_result':{'trades':7, 'net_after_base_slippage_usdt':'14.24182361',
            'stress_net_usdt':'13.56993171','classification':'EXPOSED_DEVELOPMENT_CALIBRATION',
            'independent_positive_increment':0,'promotion':False},
        'followup':fresh['tasks']['root-ascent-20260909-v8-direction-control-001-io-repair1'],
        'automation':{'id':'r2','deleted_at':'2026-09-09T17:59:26Z','codex_periodic_wakeup':False},
        'open_obligations':['successful109_target_execution_if_not_observed',
            'valid_result_driven_followup_if_not_observed','qualified_independent_acceptance_and_current_consumption',
            'Hub_unattended_Drive_auth','longer_natural_recovery_observation'],
        'runtime_pins':LIVE, 'root_pointer_sha256':ROOT_SHA, 'no_root_or_trading_change':True}
    report = '''# 原任务 R2 部分交付与独立复验入口

本交付继续原任务，不是新 Mission、Root 或正式 Acceptance。动态状态以同包 scope.json 的 fact_cutoff 和原始回证为准；尚未完成全部义务。

## 实际增量

工蜂108完成一次冻结开发基线，7笔真实回测交易并回传原生过滤胶囊。逐笔价格、费用、35个资金费结算与额外滑点独立于摘要重算：开发净值约14.24182361 USDT，压力净值13.56993171。结果主要来自方向价格变化；资金费本身不足以覆盖费用加滑点。不是独立样本外、实盘或成熟度晋级，Independent Positive增量仍0。

由这一结果冻结相反方向长仓对照，保留数据、窗口、成本和持有期。v8真实领取后在本机输入manifest写入阶段失败，尚未启动引擎；该失败不算经济Reject。109引入短而身份绑定的有界物化路径、文件复核与明确本机I/O错误分类。271字符旧路径是高可信候选，但未取得实际Windows错误码，不能将MAX_PATH写成已证明唯一原因。

Hub的显式工程修复后继保持同经济意图，所有原始失败继续计账；任一冲突、后到经济暴露、错claim或缺失版本绑定均拒绝。v9只分配剩余一次执行，未退款，超预算不得继续。登记与Admission分离，旧108绝不因已登记而取得109任务执行权。既有observer、pre-emit、ingestion、API claim和Evidence消费者继续承担接续，没有第二scheduler或task writer。

109首次原生更新088有真实claim和超时终态；旧108继续运行。包发布、注册WAIT、心跳、领取、实际执行分别留证，不把其中一个推成其他阶段。原更新器按既有10分钟退避重查。v9期限2026-09-12T05:50Z，过期由原程序消费者关闭，不无限增加经济试验。

## 运行与通知

Hermes原生cron曾依赖SSH登录时的root用户总线。原生linger启用后，一次17:07:35至17:24:44 UTC无SSH区间内原cron真实启动并完成，user manager与gateway PID保持。真实disable/enable配置恢复及隔离行为恢复留证；这不是一次整机重启或长期SLO证明。

通知确认真实发送成功且未跳过后先持久化回执，再ACK；ACK失败重试不再次发送。42项Builder场景、自然空队列静默已证明，未发送测试QQ，send到fsync间崩溃的远端不确定性仍明确。接棒上下文62项测试保留Builder/Acceptor角色、实际义务与证据强度，不把上下文当Authority。

按Owner要求已删除Mac上30分钟r2 heartbeat。删除不会停止Hub原observer/更新器，也不代表Codex会在本会话结束后自动醒来。R2、START、Owner意图及知识原文已在原Drive区/Obsidian入口校验留痕；当前会话Drive能力与Mac镜像不能证明Hub长期Google授权。

## 测试、恢复与负向复验

复验清单：109路径149项与冻结包5项；发布33项；控制器/恢复54项；登记严格15项及WAIT后继边界；通知42项；上下文62项。各receipt绑定自身代码、运行环境和真实覆盖，不能将Builder组件测试相加冒充最终独立Acceptance。原失败、修正和后继收据保留。

独立方先逐文件重算hash，再验证实际部署身份；攻击路径穿越、Windows别名、输入突变、旧缓存、缺版本、后到暴露、重复claim、已执行后回滚、错generation、误把WAIT当可执行。保持原始经济记录不改。

恢复材料在每个transition及发布transaction的preimage内。发布rollback仅适用于其明示的未激活旧108空闲状态；已有109运行或任务时不得机械调用。登记visible commit后只恢复receipt，不取消在途工作；没有提交且历史未变才可按原intent恢复。2文件修复、通知和上下文部署均有隔离关键行为恢复；不把编译或旧文件存在当作完整恢复。

## 独立验收与缺口

原S1保持历史；本R2需由未参与对应实现的合格Acceptor独立读取原始材料。Hermes已有原生模型/文件读取，但既有执行工具调用被审批拒绝，未产生最终Acceptance。本包不重放拒绝命令、不修改安全门、不签验收。

Tirith运行文件与官方当前构建不相同只排除那个特定构建；UID1001及hash差异不证明恶意、也不证明历史审批根因。未执行或修权限绕过。需合法可执行且身份绑定的独立验收入口；Registry发现、通知ACK和本包hash都不是Acceptance或canonical消费凭据。

当前唯一经济后继为已冻结v9对照，继续由既有Hub消费者等待真实109、治理/身份/预算允许后执行。若原始结果到达，按原规格留存；不因结果难看再退款或优化重跑。整Mission、无人Drive及独立验收尚未闭合，不能声称OWNER_ACTION=NONE或全部完成。
'''.encode()
    out = D/'R2_FROZEN'
    target = D/'closure_R2_manifest.json'
    if target.exists() or out.exists():
        raise ValueError('successor_exists_no_overwrite')
    if not a.freeze:
        print(json.dumps({'status':'FREEZE_PREVIEW_PASS','files':len(files),'bytes':sum(x['size'] for x in files),
                          'fact_cutoff':fresh['observed_at'],'mission_complete':False}))
        return
    out.mkdir(mode=0o750)
    write(out/'scope.json', enc(summary))
    write(out/'README.md', report)
    write(out/'MISSION.snapshot.md', read(D/'MISSION.md'))
    write(out/'root_pointer.snapshot.json', read(R/'00_root_seed/current_root_package.json'))
    for path in out.iterdir():
        raw = read(path)
        files.append({'path':str(path),'sha256':sha(raw),'size':len(raw),'role':'builder_scope_and_acceptance_procedure'})
    manifest = {'manifest_id':ID,'task_id':ID,'delivery_revision':'R2',
        'registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,
        'generated_at':datetime.now(timezone.utc).isoformat(),'fact_cutoff':fresh['observed_at'],
        'active_root_sha256':'30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
        'supersedes_delivery_identity':S1_ID,'builder':'OpenAI Codex',
        'status':'PARTIAL_BUILDER_DELIVERY_WITH_OPEN_OBLIGATIONS',
        'mission_complete':False,'independent_acceptance':False,'files':files}
    raw = enc(manifest)
    write(target, raw)
    identity = sha(json.dumps({'manifest_id':ID,'manifest_sha256':sha(raw),
        'active_root_sha256':manifest['active_root_sha256']},sort_keys=True,separators=(',',':')).encode())
    receipt = {'manifest_path':str(target),'manifest_sha256':sha(raw),'delivery_identity':identity,
        'file_count':len(files),'independent_acceptance':False,'mission_complete':False}
    write(out/'freeze_receipt.json', enc(receipt))
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
