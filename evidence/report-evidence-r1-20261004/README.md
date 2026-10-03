# 日报原件证据接口候选 r1

同一 Cloud 工程任务的隔离后继，未部署、未签署、未修改日报原件。目标日报为 qf-daily-20261004-bj0600 revision 1；9458981cdac42b98 仅是父会话提供的 16 字符前缀，不能当完整来源身份。

修复：原 first-screen 将 Owner/知识/采用时点硬写 UNKNOWN；原 collector 没有这些原件字段的输入合同。新 reporting_evidence.py 消费明确 hash-bound 索引，以原件 identity/value/event_at/known_at 选择器衔接既有 collector → projection → first-screen。未连接、不可核、封口时未知和有限范围未发生分别保留。单件缺失不丢其他可核原件；索引身份/合同异常整体关闭。字符串 SourceReported 是原件报告事实，非 Cloud 重新签验。

Registry 既有 recorded_at＋交付身份/证据 SHA 去重保持；新增 manifest/reviewed_at/证据位置仅为引用，reviewed_at 不代 accepted_at。7/10 是已知字段/应有字段，非评分。滚动价格估算不作本窗实际账单；旧 BATCH_NET 与当前磁盘样本分列。业务计数、七维旧字段、原 scan/orphan 修复和生产投递守卫保持；只为晚到原件加入 append-only revision 的事实身份，原 seal 不回填。

## 接口与接入阶段

原发布者可在原 generate 的 collector 注入点使用 functools.partial(collect_snapshot, evidence_index={"path": "04_reports/<真实索引路径>", "sha256": "<完整64字符原件SHA>"})。这是既有注入接口的候选用法，不是第二 publisher/timer/控制面。本次不改 CLI、生产配置或默认计时器。

索引严格为 {"schema":"quant-fabric/operating-evidence-index/1","records":[...]}。每条严格为 id/category/scope/source/fields；source 仅 path/sha256。fields 必有 identity/value/event_at/known_at，均为原件 JSON 键路径数组；可有 unit/coverage_complete/is_billed_cost。id 必须等于原件字段，不可由索引重新命名。category 限 adoption/formal_acceptance/actual_api_cost/owner_action/knowledge_coverage。known_at 终键须 known_at/received_at/recorded_at/committed_at；禁止 mtime/generated_at 代事实到达。费用须原件 is_billed_cost=true、CNY、非负有限数；零/false 只有 coverage_complete=true 才可表述为有界未发生。Owner 动作记录不代必要决定；知识字段覆盖不代全 Mission 保全/同内容读回。

索引32KiB，最多16条；每原件1MiB、总2MiB；仅04_reports/14_ledgers/15_hub_acceptance，拒绝链接、越界路径、hash漂移、重复JSON键和NaN。0.2s仅检查点预算，不是OS硬截止或性能合格证。可复用的真实 native 字段选择器与新索引仍需原发布者提供并适用独审；无需它们未来签署来允许本候选构造。

## 验证与原件缺口

运行 PYTHONDONTWRITEBYTECODE=1 python -m unittest -v test_evidence，18 tests PASS，0.144s。这是明确 synthetic 的离线合同/反例：晚到不回填、半开窗口、缺源、pin漂移、原件身份、估算/账单、Registry去重、原 scan/投递 AST 和旧计数不变。first-screen 同一 JSON 无文件 I/O；full-layout 的两个旧 live callbacks 明确 stub。不能当真实日报945重放、原件接受、投递或性能测试。初次16测试中的 KeyError 原始失败保留，修复后18测试通过；不重复旧 Source24 或旧性能套件。

尚需原有发布者有界提供实际 04_reports/operating_daily/qf-daily-20261004-bj0600/seal.json、current.json、其实际指向 revisions/0001.json 与 revisions/0001.md、delivery.json，以及三份现场已安装脚本原字节/SHA和完整来源身份。指针若非这两个 revision 路径，以真实指针为准，不猜。必要时再按 delivery 原件请求其引用正文，不能由帖子或 synthetic preview 重建。额外原件索引必须绑定真实业务字段、范围和事实/到达时点；原 Hermes 负责适用独审和采用决定，原日报 publisher 消费；Dot负责已有托管队列，Cloud不入队。无需重启 Mac。

baseline 三份是 PR8 固定 ebe9c588e5f11a709602c637306358fb1bc654ae Git 源码，非已安装 Hub 三脚本证明。main snapshot 与该 PR8 snapshot 不同；本候选保留 PR8 orphan 修复。历史冷扫描16.557s/15s失败仍未合格；无28倍证明，本次 NOT_RUN_PERFORMANCE。A已确认可关Mac不代B完整治理资源/claim/return闭环，B仍NOT_VERIFIED。

evidence/synthetic-{before,after}.md 和 synthetic-same-source.json 都是 parser/render 演示，非目标日报/签署/支出。Git custody 不代 Hermes 接受；禁止 merge/deploy/Worker/paid/API/trade/request002。
