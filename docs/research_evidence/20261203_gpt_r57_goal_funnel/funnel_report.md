# R57 全漏斗源码核证与最快差额

## 结果

已找到一个可独立施工的容量语义缺陷：细筛已有1个子任务、当前还能新增1时，原 scheduler 把“新增1”当“总上限1”而拒第二槽。最终隔离修复、原锁测试及已知RAM保守边界见 `funnel_capacity_delivery.md`，本轮没有现场采用。

**16:44 的真实首断仍不能定案。** Main2326 原帖给出粗筛253445、细筛196、第一槽32分42秒/第二槽0，并明确READY同recipe已登记不重跑。它支持先查“当前新独立题→有效冻结细筛READY”的供给/交接，不足以把第二槽闲置直接归因于资源调度。源中确有自动补货、去重、READY选择、原Host多槽和最低开发样本签包路径，不能因0经济资格就说全链断了。

本席先冻结 `funnel_independent.md`（sha172b78db87d64c7f062b917eaf140d4c66c4c54042ccd49a16e4f13c7101feea）再读具体实现/Main原帖，root放行后才原读Claude7372770812。未接触禁止时段的新帖。

## 证据层级

直接源码读取：AGENTS、SOP总则及相关S24/工程协作/资源并发原则、PIPELINE、职责、GPT_REVIEW和冻结main的下列调用链。原件留在 `funnel_source/`。Main文字原件留 `funnel_evidence/7371758378.json`、`7371915937.json`、`issue233.json`。Claude原件为`claude7372770812.json`。

Main2326给出的机器事件路径为：

`/var/lib/quant-fabric-r51-engineering/events/r55-capacity-first-test-20261101-r1/ledger2325-2326-original-exit-and-17-observation/OWNER_EVENT.json`

宣称sha `013f82d7608062161da56bfb981e6f5df6d52776aba3856b4fafa16994447194`。Main2327对应`ledger2326-2327-actual-sdk-held-position-counterexamples/OWNER_EVENT.json`，宣称sha `bffd688ff9229cd1c56da578905ba99dad6618bc61b56f81e967c7be44a11645`。**两份机器JSON本席均未取得。路径和SHA是Main原帖文字，不是直读机器证明。**

Main2326文字还报17:01:37允许入场/对账PASS、3持仓、0普通未结单；17:00有30/30分析、0long/short信号、0新订单；另3PREPARED等待仓位/未结单条件。Main2327给隔离SDK减仓/全退/加仓反例及边界，0交易所调用。不能将这些隔离比较写成生产已换包、已回本或已清理旧残留。

## 漏斗逐段：真实文件、条件与未闭环项

|阶段|实际入口与调用|核到的含义/下一核证|
|---|---|---|
|出题→粗筛|`tools/run_research_block.py::allocation_pool/run_alpha/by_survivors`|冻结所有公式行；以family代表及当前BY存活形成handoff。allocation当前读取粗筛存活/CPU成本；没在此路径核到真实实盘归因反馈进入出题分配。不能把全公式行数都计为细筛候选。|
|粗筛→冻结细筛|同文件`handoff_of/current_handoff/export_fine_book`；`producer/macos_resident_host.py::CoarseBlocks.tick_fine`|只从当前handoff、带expr、未交付marker、可retry的原题出发；查原receipt/hash、输入支持与signed funding，导出冻结book。不是在所有历史coarse名单上反复TopN。|
|细筛入口|`native_history_host.publish_coarse_panel`→`generated_history_supply.receive_coarse_panel/_coarse_panel_refill/refill`|原campaign未settled会等待；按recipe/data身份去重，fee1+fee2（fee0例外）达到终态后换campaign。旧登记不等于当前还有可执行新READY。需要current handoff→recipe→READY/latest journal的精确join。|
|READY→RUNNING|`core/producer/loop._native_registered_once`→`freqai_research.next_registered_evaluation/run_registered_batch`→`runtime_context_v1.execution_guard`→`throughput.guard`→`freqai_historical_run.can_share/claim_slot`|真实同锁二次资源准入；未成熟、旧源、未知RUNNING不抢。已证total/additional语义差额在此；16:44是否命中仍缺原sample和READY链。|
|细筛→签包|`refresh_hub_status.native_prepare_forward_paper`→`pack_new.publish_development_sample`|已存在最低开发样本路线：冻结原研究、2026.11引擎、lookahead/recursive诊断、双倍手续费＋signed funding净正。仍NOT_GRANTED，不需先经济资格。读到它消费`config/forward_prepare.json`的development_sample_sha256；谁自动写请求/当前合格样本是否已有请求，未凭空假定。|
|签包→实盘最小量|`refresh_hub_status.native_cycle`→原upload/ACK；Hub `intake_v1`→`freqtrade_consumer.prepare`→`live_first_entry_v1.protected_first_entry`|入场核成本与诊断，满足开发样本条件可走TEST最低量。S24不允许把14天shadow改成最小入场前置；shadow只约束加权/加仓。无经济资格不是禁止学习型最小投入的充分理由。|
|持仓换数据/加减仓|`native_test_rotation.due/consider`、`position_policy.native_plan`及Main2327 SDK边界|原due遇openposition/orders不轮转；存在ordinary TEST held-path，LIVE仍有原flat/entry-control约束。Main正在原写者与SDK接线，本席不抢其域。3旧仓同时有正向price或已有指标，不证明合格signed规则已经贡献到目标净权重。|
|实盘→归因|`executor.feedback_v1`及`cost_feedback_projection_v1`|原ROUND_CLOSED用真实fills、paid commission、signed funding。当前3持仓不等于完整已闭环轮次；同fill ID重复等反例由Main2329另修。归因细分由独审子席负责，不能用合成收益冒实际贡献。|
|反馈→下一题|`core/producer/consume_feedback`、`freqai_research.advance_bar_replay/_replay_followup_requests`|有原ACK、原包身份、NR匹配和原冻结邻域派生路径；缺源或不匹配保持诊断/UNKNOWN。全局“新题排序已用真实净增益”没有核到充分证据，需从feedbackID反查真实新增READY，不能仅看feedback消费者存在。|

## 首断判断、最快能修与推翻条件

### 现场优先核“当前可执行新题”

Main文字最直接指向：历史recipe已登记，旧READY不是新供给；#233中较早11:47有41当期finalist全有细筛decision，但这是更早窗口，不能当16:44库存原件。最快查原current_handoff的question/receipt/data identity，与journal READY/latest recipe identity，逐个归因为已完成、被去重、冻结数据不支持、campaign未settled、真实可执行但未领。粗筛253445和细筛196之间的比率没有相同去重口径/筛选条件，不能据比率直接宣判产能。

推翻这个优先判断的证据：16:44持续存在足够多新独立、成熟、同源、原冻结合法READY，而原锁/guard反复拒绝；那调度就是现场首断。反之若无这类READY，调度修复不会凭空产生新题，应该修真实current_handoff供给/冻结差额。

### 本轮已施工的独立差额

`throughput` total/additional问题无需争论现场因果，原函数可重现。v3已改原RUNNING逻辑预算和同锁继承；CPU物理预算、RAM保守完整额度、旧任务恢复、不同比例降档都具合成正反例。初版异步遥测有独审真反例，已撤回。不能把它包装为“97%空转已解决”。

### 不抢Main的下一最小实验

1. 取原READY链+现场resource sample，重放原guard，记录original decision与v3 decision差额；只变已授权两文件，先确保新源/原采用链合法。
2. 若有合格开发样本尚未请求签包，取真实sampleSha→forward_prepare请求→原pack ACK→Hub PREPARED的连续证据；发现缺写者再认领该具体函数，不先另造资格门。
3. 持仓数据换包/目标权重/旧残留由Main当前原写者域交付；应核新规则入组合后的同币净目标、所有fill/手续费归属、减仓/全退真实调用与状态恢复。不能把“多开币种仓位”当“并入多规则”的必要条件。
4. 归因回流实验取一个已完整ROUND_CLOSED的真实feedback ID，沿原ACK→冻结对照邻域→READY registration查到底；若仅产生报表而不改变下轮题，认领真正漏接的caller。

## 与Claude原帖对碰

Claude提的细筛交接、最低权重合格规则并入、持仓换数据、费用归因是有效攻点。但“粗筛日10万底线”“固定每日细筛量”不能成为新增硬门，也不能把固定数量当科学产能。原规则采用当前独立新题/可执行冻结与真实净结果，非为了忙碌复跑。

32分42秒若按单槽24小时算空闲97.729%，按两槽总48小时算98.865%；这个比例只描述采样窗口内运行时间，不解释为什么没有新RUNNING，不能推出瓶颈必在排名。不同分母和槽是否全时启用也需原机器证据。

最低权重合格规则并入应以signed规则与原仓位净目标实现；相同币对仍可由多个规则共同形成一个净持仓，不该只按仓位个数判断。最低开发样本、正式经济资格、14天shadow加权是不同阶段，保持原S24语义。

## 交付、缺件与下一验点

交付：独判冻结、原证据JSON、原函数反例脚本/输出、完整源快照、最终两文件修复/测试、历次失败冻结、独审复跑材料以及本报告。子席只写隔离产物。

缺件：16:44机器原JSON；对应current_handoff/book/READY/latest journal/guard原sample；Main实际PR采用与新旧source manifest；SDK真实现场接线和费用回执；一条完整真实归因回流READY链。没有这些，不能宣称长期目标已跑通、细筛满负荷、合格规则已全部并入、旧残留已清空。

下一验点：Main按#233当前冲刺用原现场链验证第二槽自然领取及RAM受限区间，同时证明第一断点究竟是新题供给还是原调度。最终产能看独立有效细筛→合法签包→真实最小入场→完整费用归因→下一独立问题的闭环进展。
