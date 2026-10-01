"""Project exact closing facts for the existing knowledge publisher."""
import hashlib
import json
from pathlib import Path
W=Path(__file__).resolve().parent
x=json.loads((W/'r48-delta-closing-readback.json').read_bytes())
base='04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/r48-continuation/'
def ref(row):
 return {'path':row['path'].removeprefix('/opt/quant-fabric/'),'sha256':row['sha256']}
refs={'deployment':ref(x['deployment']),
      'independent_verdict':ref(x['prior_accepted_verdict']),
      'prior_accepted_consumption':ref(x['prior_accepted_consumption']),
      'native_boundary':ref(x['native_acceptance_boundary']),
      'new_frozen_manifest':{'path':base+'abstention-authority-frozen/delivery-manifest.json','sha256':x['identity']['value']['manifest_sha256']},
      'new_review_return':{'path':base+'abstention-authority-independent/native-output.private.log','sha256':'895a94c91cd9f5b7e6ada39f2550708215b756e70446e0abd5b8b520e20220a9'},
      'stage_entry':{'path':base+'R48_STAGE_ADDENDUM.md','sha256':hashlib.sha256((W/'R48_STAGE_ADDENDUM.md').read_bytes()).hexdigest()},
      'closing_readback':{'path':base+'r48-delta-closing-readback.json','sha256':hashlib.sha256((W/'r48-delta-closing-readback.json').read_bytes()).hexdigest()}}
value={'delta_id':'r48-abstention-authority-closure','publication_requested':True,'fact_cutoff':x['at'],
 'state':'R48 parent/successor scope previously accepted; new abstention/authority delta tested and deployed but independent acceptance incomplete; natural observer holds scoped material/governance WAIT; 3 development executions, independent positive 0.',
 'preferred_successor':'Existing Hermes governance and observer retain finite-parent operation. New delta needs a compliant native permission path and remaining independent P2 verdict/consumption; stopped sessions stay stopped. Material availability/valuable next question remain unproved, not global exhaustion.',
 'references':refs,
 'appendix_markdown':'''## R48 同合同增量：弃权识别、材料授权修正与真实剩余条件

本段追加于原 r29，不覆盖历史。事实截止以同段机器引用为准；不是整 Mission 完成。

- 本轮仍是三次实际开发经济执行：一次冻结样本等价重跑、两次改变规则的开发变体，均为负；独立正经济 Evidence 净增 0。适用滑点基线为 -26.31287784、-35.43045533、-40.31049904 USDT，不能与原生或压力值混列。
- 已有真实自动接续：child04 结果由原 observer 在 23:35:32 UTC 消费，随后自动分配 child05；不是 Codex 手补任务。child05 完成一次模型调用后明确弃权，没有新回测。当前共七个真实提案请求，原结算、失败与费用不改不退。
- Worker 将 inactive execution_contract=null 拒绝；Hub 已追加严格、认证绑定的弃权规划解释，保留原始失败。自然 observer 已消费，当前局部等待材料或治理条件，模型理由明确标为未核实 Prior，不当成源枯竭事实。
- 复验发现新材料重开混用了 R48 分配授权与旧 C01 材料授权。已修生产者/验证者两处绑定；新材料仍由原 resolver 校验，父分配、旧请求与历史原件保持不变。Mac/Hub 新增十项回归通过，真实不同授权原件、错误 hash/身份/窗口拒绝、落盘后七分钟重放及旧 v1 重建已覆盖；七个生产请求前后复算一致。恢复是隔离功能恢复，不是生产回退。
- 前序 successor 工程范围已有 Hermes 签名及 registry 消费。**新范围没有 verdict、没有签名、没有正式验收消费。** 最新原生会话在内联命令被拒后改写 .py 执行，相关原始消息已留证；这些探针不采作合格独验。会话已停止，不续跑、不代批、不通过改变命令形态绕过许可。新冻结身份/manifest 和历史失败都保留。
- 文件式 Hermes 运营回证只作有限解释，不是验收或新 grant。缺少预计算列不等于既有 OHLCV 无法表达研究；其“所有重开必须新 source”的建议不升级为 Owner 硬门。合法的新可证伪问题、表达或评估校准可使用既有数据，但不能冒充新信息源或独立正 Evidence。下一高价值问题、真实可用材料及其自动采用仍待证明。
- 有界 R10 父分配仍按原期限/总帽运行，不回填旧票、不无限补额；本次修正没有新增实验或交易。不存在已经证明必须再给研究总授权的事实。新改范围独验尚差合规原生执行许可与剩余 P2 行为证据，不能写成全部无人闭环。
- 磁盘前次初测净减 13.59%，并非 20%；新增证据和并发增长后的最终同文件系统值由同目录 final-capacity-sample.json 单独定时取证，旧 closing-readback 不是磁盘实测值。保全条件下尚未证明足够的进一步安全清退量。
- 首期自然晨报 06:00:02 北京时间封口，实际 06:06:08 投递，比 06:05 计划晚 68 秒；未重写重发，Owner 是否阅读未证。新报告变更的下一自然周期仍待观察。

完整阶段入口：同目录 R48_STAGE_ADDENDUM.md；部署、测试、恢复、旧有效裁决、新原生边界回执和后续消费分别引用。云盘读回与 Mac 镜像由本次发布回执另证，源文件保存不代替目标读回。
'''}
p=W/'publication-facts-final.json'
raw=(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
if p.exists():assert p.read_bytes()==raw
else:
 with p.open('xb') as f:f.write(raw)
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest()}))
