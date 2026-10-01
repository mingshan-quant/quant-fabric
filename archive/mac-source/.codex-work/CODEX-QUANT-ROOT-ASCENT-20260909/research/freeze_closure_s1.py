"""Freeze one partial Builder delivery under the original mission, never accept."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket

R = Path('/opt/quant-fabric')
ID = 'CODEX-QUANT-ROOT-ASCENT-20260909'
D = R/'04_reports'/ID
PINS = {
    'research/api-backoff-transition-20260909T145822Z/RECEIPT.json': 'bf7e8a5d38da812af901ac0402311028cac7631af8cefbb9e7f6479d479271a6',
    'research/api-backoff-transition-20260909T141800Z/RECEIPT.json': 'e0376da1732e855507e7dcaf5dd26e588e9c5150af823bbf41e7220edc894016',
    'research/api-backoff-transition-20260909T135541Z/FAILURE.json': '527c34f3ab4b09f69e43f230c2dec2796a8902e2f8c53a4feedebe8683989735',
    'research/task-execution-pin-guard/VERIFICATION.json': '786af1f74a2cb4a75909e2d53bc0323a065797f643aa75c9f8677f1b0f188089',
    'research/task-execution-pin-guard/FINAL_RECEIPT.json': '1a0983bdf785a7825d6e1af560796ca194e12a35928eae714298fa8467bc4a9f',
    'research/independent-task-pin-guard-review/FINAL_RECEIPT.json': 'f9007010f799582d2f292be927e3ea5957d436eac7266d9b5a53e475d0ed45e7',
    'research/independent-activation-v5-review/FINAL_RECEIPT.json': 'ea29f834914fb1fb04d8788d66789a4cb4ca69af4a780b00c3b23d71b62bc9f9',
    'research/v7-activation-v6/enable_v7.py': '32590f00fc40d9eef5127c9e081f7d769d18c4e7205d65c2a81b89a448a90566',
    'research/v7-activation-v6/FILES_SHA256.json': '88ac32fa224bdedea16583875b395d9977d96b94843d31c5b2a20bbae56199db',
    'research/v7-activation-v5/MODULE_PINS.json': '5a916bc955244140cbe356f0531ff44691a032b76128254c12773ee5e9ba217d',
    'research/v7-register-wait-v6-20260909T1510Z/receipt.json': 'e62350eeb00bda7af57c9c1bf12bfc5b9a9d552bea815ed3f1ba7f2a8cc444e8',
    'research/v7-register-wait-v6-20260909T1510Z/intent.json': '49d0aa83e59b3e738228caaf78e529a63269098b239086f20d6300613064c450',
    'research/native-custody-deployment-20260909T130141Z.json': 'd82689ab11dec7c9146036539cdee1269eb9f4b8420a0c75d4702aca98f33663',
    'research/original-recompute-20260909T110317Z.json': '6db433e4663c435c48d7c4d3e9baaff9cc93e7e8867ce2fd4057ae37f71d8c75',
    'research/hermes-component-review-904e55b5c15a872e-native-route-r1/execution_receipt.json': '428585b24321eeb0e019042365015598c48eb284eae988d23ae5d3b908d7a390',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    assert path.resolve() == path and path.is_file() and path.stat().st_size <= 4*1024*1024, str(path)
    return path.read_bytes()


def write(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def enc(value):
    return (json.dumps(value,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode()


def main():
    assert socket.gethostname() == 'cloud-hub-01'
    assert sha(read(R/'00_root_seed/current_root_package.json')) == 'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
    assert sha(read(R/'06_services/cloud-hub-api/main.py')) == '269d37a5c7ea8e32a9f486b01cdea817ee494e7698c20c867540e1d10abd5b92'
    files = []
    for relative, expected in PINS.items():
        path = D/relative
        raw = read(path)
        assert sha(raw) == expected, relative
        files.append(dict(path=str(path),sha256=expected,size=len(raw),role='frozen_scoped_evidence'))
    current = D/'research/closure-readback-after-registration.json'
    fresh_raw = read(current)
    fresh = json.loads(fresh_raw)
    active = fresh['active_registry']
    assert len(active) == 1 and active[0]['path'].endswith('carry-cashflow-development-20260909-v7/program.json')
    assert (datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(fresh['observed_at'])).total_seconds() < 600
    selector = fresh.get('selector_cache') or {}
    assert any(p.get('program_id') == 'carry-cashflow-development-20260909-v7' for p in selector.get('programs',[])), 'natural_observer_not_yet_consumed'
    for path in [current, D/'research/natural-backoff-084.json', D/'research/closure_readback.py']:
        raw = read(path)
        files.append(dict(path=str(path),sha256=sha(raw),size=len(raw),role='as_of_runtime_observation'))
    target = D/'closure_S1_manifest.json'
    report = D/'closure_S1.md'
    assert not target.exists() and not report.exists(), 'existing_scoped_delivery_requires_successor_not_overwrite'
    text = '''# 原任务部分工程交付 S1

任务尚未完成。这是同一 Mission 的冻结 Builder 证据入口，不是新任务、Root 或正式验收。

## 本轮已证明

- 原生零交易恢复与复算：13 个冻结周度时点全部低于20bps；余额10000与要求1000是另一项规格缺陷，不能作为零交易根因。
- Hub 原生执行回证已绑定任务、claim、generation、接收时序、原始导出和规格。108包包含未来余额绑定与执行回证能力，但包发布不等于Worker启用。
- Hub领取处和原子提交前增加任务声明的精确运行身份校验；20项Builder案例、11项独立限定挑战留痕。仍不声称跨账本零竞态或正式Acceptance。
- 同一更新目标失败后10分钟退避已自然发生；084旧失败保留，085由原更新器在期限之后生成，未人工重复派发。
- v7开发/校准基线进入唯一原registry；旧v6被显式supersede而未删除，旧三次消耗继续计账，总上限6，本次只分配1次且不自动重试。
- 持久登记不是admission。实际预检仍拒绝旧Worker；原observer已经读取v7，后续交给其原有pre-emit、ingestion、claim和Evidence消费者。

## 尚未闭合

Worker108实际启用、新的有效交易级研究、结果驱动后续实验、整包独立验收及本轮canonical消费均不得从本包推定完成。本轮合格交易级/独立正经济Evidence新增0；原零交易诊断不算新增Independent Evidence。
Hermes原生入口已有真实模型与文件读取，但单查询执行工具被现有审批机制拒绝，没有最终验收；不更改审批绕过该拒绝。通知与registry发现也不等于验收。
Hub长期Google离线授权未建立；当前会话Drive工具和Mac同步不能代证Mac离线后的云端上传。

## 独立复验入口

按manifest逐个重算SHA，读取部署receipt和真实服务身份，再挑战声明版本/包/源码/manifest错配、generation变化、缺失/陈旧快照和重复claim。组件测试的合成输入与内存提交sink不得计入经济账本。
复查原导出与13个预注册点；不得把新基线回写为旧考题成功。Worker满足108完整身份后，观察原observer的唯一baseline任务，经真实claim、执行和原生回证消费，再按实际结果冻结后续实验。
v6登记工具仅比v5增加heartbeat_stale等待分类；3项针对测试证明混合治理/auth/未知错误仍拒绝。v5的58项Builder及9项独立限定挑战、既有事务恢复证明保留，不冒充v6整包独立验收。

## 恢复与失败可见性

API各次transition目录保留preimage、intent和receipt。首次探测过早失败的FAILURE及实际回退保留；后继部署器验证文件元数据恢复、行为测试和双API就绪。当前pin部署的隔离恢复不是一次真实生产故障演练。
registry恢复使用原登记intent及完整hash，通过同一helper --restore进入既有锁和write-fence；有v7任务出现时拒绝恢复，不能借回滚取消在途经济工作。独立方先判断适用性，不机械回退。
API运行时世代读取与canonical append之间仍有已声明的跨账本竞态边界；本包不宣称彻底消除所有权限竞态。

## 自动接续与精确缺口

Hub原十分钟observer、原Worker更新器及原Evidence消费者继续承担运行。未达到执行身份时局部等待，不制造研究忙碌。实际下载失败是跨机传输缺口，不能凭公网IP或一次新心跳判断Windows根因。
本包由既有registry发现，未新建验收调度。需要合法独立Acceptor在其允许的执行环境完成复算与签收；Builder不调用签名工具给自己接受。
'''
    report_raw = text.encode()
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    manifest = dict(manifest_id=ID, task_id=ID, delivery_revision='S1',
        registry_role='CURRENT_FROZEN_DELIVERY', immutable_delivery_manifest=True,
        generated_at=stamp, fact_cutoff=fresh['observed_at'],
        active_root_sha256='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
        builder='OpenAI Codex', mission_complete=False, independent_acceptance=False,
        status='PARTIAL_BUILDER_DELIVERY_WITH_OPEN_OBLIGATIONS',
        scope=['original_zero_diagnosis','native_execution_custody','exact_claim_identity','bounded_update_retry','persistent_v7_registration'],
        excluded=['economic_completion','worker108_activation_claim','result_driven_followup_completion','full_independent_acceptance','canonical_acceptance','unattended_Hub_Drive_auth'],
        new_qualifying_economic_evidence=0,
        next_consumer='existing observer_candidate_bridge and existing independent Hermes acceptance role; reviewer tool permission gap remains',
        files=files+[dict(path=str(report),sha256=sha(report_raw),size=len(report_raw),role='builder_scope_and_acceptance_procedure')])
    write(report,report_raw)
    raw = enc(manifest)
    write(target,raw)
    identity = sha(json.dumps(dict(manifest_id=ID,manifest_sha256=sha(raw),active_root_sha256=manifest['active_root_sha256']),sort_keys=True,separators=(',',':')).encode())
    print(json.dumps(dict(manifest_path=str(target),manifest_sha256=sha(raw),delivery_identity=identity,mission_complete=False,independent_acceptance=False)))


if __name__ == '__main__':
    main()
