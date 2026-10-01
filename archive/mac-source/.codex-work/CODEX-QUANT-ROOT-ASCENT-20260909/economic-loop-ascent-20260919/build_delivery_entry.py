"""Create the single readable batch entry from already observed receipts."""
import datetime
import hashlib
import json
from pathlib import Path
from context import B, REMOTE, save, stage_files


def main():
    def load(name):
        return json.loads((B / name).read_bytes())
    summary = load('operational-closeout.json')
    natural = load('knowledge-final-natural-observation.json')
    google = load('google-final-proof.json')
    obs = Path(natural['observation'])
    mac_paths = sorted(obs.glob('mac-proof-*.json'))
    assert mac_paths, 'Actual final Mac readback required'
    mac = json.loads(mac_paths[-1].read_bytes())
    assert mac['revision'] == google['revision'] == natural['revision']
    assert mac['hub_payload_sha256'] == google['sha256'] == natural['payload_sha256']
    assert mac['exact_hub_payload_embedded_once'] and mac['mirror_matches_managed_state_hash']
    assert google['Hub_exact_match']
    identity = summary['frozen_target']
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    refs = []
    for name in (
        'MISSION.received.md', 'SOP.received.md', 'OWNER_APPROVAL.received.md',
        'successor-frozen/delivery-manifest.json', 'operational-closeout.json',
        'canonical-consumption-proof.json', 'independent-review-03/decision.json',
        'independent-review-03/ir03-correction-01.json',
        'independent-review-03/ir03-recording-receipt.json',
        'research-input/TWO-RUN-DEVELOPMENT-RESULT.json',
        'hermes-upgrade/real-restore-drill/result.json',
        'cold-retirement-accounting.json', 'hermes-upgrade/cold-archive/CUSTODY.json',
        'knowledge-closeout-index-receipt.json', 'google-final-proof.json',
        str(mac_paths[-1].relative_to(B)),
    ):
        p = B / name; raw = p.read_bytes()
        refs.append({'path': REMOTE + '/' + name, 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
    proof = {'at': now, 'mission': summary['mission'], 'batch': summary['batch'],
        'frozen_target': identity, 'acceptance': summary['acceptance_reference'],
        'Hub_source_saved': True, 'Google_unattended_natural_revision': natural['revision'],
        'Google_independent_connector_readback': google,
        'Mac_actual_readback': {'path': str(mac_paths[-1]), 'revision': mac['revision'],
            'hub_sha256': mac['hub_payload_sha256'], 'mirror_sha256': mac['mirror_sha256'],
            'last_content_received': mac['pull_state']['last_content_received'],
            'last_verified_check': mac['pull_state']['last_verified_check'],
            'exact_hub_payload_embedded_once': True,
            'scope': 'Existing LaunchAgent completion observed; no manual pull invoked. A Mac-offline future mirror is not promised.'},
        'whole_mission_complete': False, 'references': refs}
    save('final-delivery-proof.json', proof)
    text = f'''# 20260919 R1：实际交付与独立验收入账

Mission：{summary['mission']}
批次：{summary['batch']}
本入口生成：{now}

## 结论与范围

本批修正版由未参与实现、运行保留版 Hermes 0.21.2 的同一独立验收会话作出 ACCEPTED_WITH_NOTES，并已由既有工程交付 Registry 自动消费。
这不是 Codex 自签，不是整项长期 Mission 完成，不是独立 OOS 或真实盈利。此前两份 PARTIAL、原冻结目标和失败记录均保留。

独验 session：20260920_022352_3294d7。
正式签收据 SHA256：6ae0f7c907bd6203014dce9d66d427747c150a368622bfd3a7320975dd499554。
签收据：{summary['acceptance_reference']['acceptance_evidence_path']}
消费时点：{summary['acceptance_reference']['recorded_at']}
消费事件：{summary['acceptance_reference']['event_id']}
这是工程验收 Registry 的 append-only 记录，不冒充经济或 Root 晋级事务。

## 真实研究增量

工蜂1.1.23.120通过原总线实际执行两项 BTC/USDT:USDT、1h、20250601-20260712 开发研究。
首次 throttle12：242笔，计入记录中的费用、滑点、资金费后 -55.38112419 USDT。
结果驱动 hold6：241笔，同口径 -50.98814109 USDT；账面改善4.39298310，但notional-hours增加至4.351564倍，不构成正edge。
首次result后541.470003秒，既有observer自动admission第二项；Builder手工enqueue为0。
两项均为已暴露开发样本的负结果。新增独立正证据=0，真实资金收益=0，未进入OOS/forward/live。
费用为每侧0.0005，另列滑点0.0005与stress0.001，保留实际资金费现金流；算术复核不等于历史funding覆盖独立验证。
355笔旧parent未完成全成本统一，不能拿旧摘要制造精确改善幅度。

既定两次研究轨迹已结清；第三个执行槽仅限已识别的执行前传输重试，没有被当作第三个假说。没有重复跑到盈利。
Hermes已读取结果与治理边界。当前无第三项已准入任务；下一项有价值研究可在本批常设授权内经新的有界program/allocation进入现有流程，不需要再让Owner发一份相同授权，但不能把“可再分配”写成“已经执行”。
既有wheelb-propose在北京时间2026-09-20 03:00计划运行；仅证明存在提议消费者，不预记新的admission或经济结果。

## 工程、运行与恢复

Hermes已从0.21.2切换至官方稳定0.21.3，tag v2026.9.14，commit 345cd2b057a452236de401d3534b8502a7465e8d。
保留项目集成、审批底线与原Root。切换实际约208.64秒服务中断，不声称零中断。
已做完整preimage隔离恢复，包含原生SessionDB写入/重开、配置/cron/memory/skills核对；不是只有编译，也未回卷生产数据库。
修复已注册通知ACK边界、过大研究状态投影、知识登记历史数量上限、可选验收字段的null序列化，以及字典输出顺序导致的知识重复发布冲突。
独验自行复现旧冲突、修复、真实变化更新、无变化去重、篡改拒绝。原验收器/Root标准未修改。
本轮有真实原生测试和失败路径结果；完整输入输出、部署前像与冻结hash沿下列索引查阅，不以测试数量代替结论。

两套无当前消费者的0.21.0/0.21.1热目录已退役，完整冷档、成员索引和original-path隔离恢复留存。
删除期间可用空间观测增加1,058,791,424字节；扣除冷档与回执后估算净节省143,908,864字节。并发写入使该差值不是精确可归因回收；外部硬链接565,272,576字节未计入回收。
本批为升级新增必要preimage，整体可用空间较进场减少约1.06GB；不能说整批净腾出1.06GB。18:41 UTC可用9,162,665,984字节，Hub内存可用约2.43GB，gateway/API/TLS/传输均active且无新增restart。
当前0.21.3、上一可运行0.21.2及唯一必要preimage继续保留。

## 知识接续与未证事项

原Hub知识索引已追加本批真实结果、独验与消费引用，没有重建知识库或恢复旧30分钟循环。
Hub自然周期已无人发布revision {natural['revision']}；Google连接器独立读回完全相同7564字节，SHA256 {google['sha256']}。
Mac既有15分钟LaunchAgent已自动接收同一revision，读取核验时点{mac['pull_state']['last_verified_check']}，正文在Obsidian中恰好出现一次。
Hub源保存、Google无人发布、连接器目标读回、Mac镜像四段均分别有证据。当前会话上传本入口仅是额外交付，不能代替前述无人链。
原机器投影按设计区分历史R2与本批验收；其未展开的完整签收据在本入口中，不把摘要状态当签名证据。

仍未证明：下一自然06:00/06:05晨报、长时间持续高价值产证、独立经济正值、历史funding完整性；冷SQL扫描仍可能诚实超时。整项长期使命未全部完成。
真实下一消费者：Hermes现有Mission治理/研究observer、wheelb-propose、日报生成投递、知识发布与Mac镜像。关闭这一轨迹不等于全市场耗尽；未新准入的研究不能写成在途。
本批无需Owner传话、账号授权或物理动作。没有新增付费服务、Root/交易/资金扩权或真钱激活。

## 冻结身份与完整证据入口

Hub目录：{REMOTE}/
冻结manifest：{identity['manifest_path']}
manifest SHA256：{identity['manifest_sha256']}
delivery identity：{identity['delivery_identity']}
operational-closeout.json记录实际裁决、资源、研究与剩余义务；final-delivery-proof.json记录本入口所用四段发布读回。
原始经济文件、代码、部署、测试、rollback与前像通过冻结manifest逐项绑定。敏感正文与运行数据库不放云盘。

以下索引的hash绑定各自完整原件，不混淆source、runtime、报告、目录或Root scope：

'''
    text += json.dumps(refs, ensure_ascii=False, indent=2) + '\n'
    path = B / '20260919_R1_实际交付与独验入账.txt'
    path.open('x', encoding='utf-8').write(text)
    save('final-readable-entry-identity.json', {'path': REMOTE + '/' + path.name,
        'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'bytes': path.stat().st_size,
        'batch_scoped_not_whole_mission': True, 'cloud_session_upload_status': 'NOT_YET_ATTEMPTED'})
    save('final-delivery-entry-stage.json', stage_files([path, B / 'final-delivery-proof.json',
        B / 'final-readable-entry-identity.json', mac_paths[-1]]))
    print(json.dumps({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'bytes': path.stat().st_size, 'revision': mac['revision']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
