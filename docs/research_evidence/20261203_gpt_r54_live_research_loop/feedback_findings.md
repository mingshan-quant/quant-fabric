# R54：研究—实盘—成本—下一轮，逐层原件核证

## 结论

**当前能证的是两段自动链：固定研究题的粗筛→细筛→持久决定，以及已准入策略的行情→信号→规则化开仓与管仓。当前 30 币开发包的真实平仓成本→经济/回放决定→后继研究尚未闭合。** 不能将程序存活、签名传输、ACK 或纸盘运行见证计为 G2 改善。

- 工程冻结：`25b0892a8f83fc2995da01687f7d5190e7de3a33`。现场事实仅引用 Main 原帖；本席未读节点现场，非 Main，未施工生产代码。
- 独立顺序：先读 AGENTS/SOP/ROLES_SCOREBOARD/PIPELINE，冻结 `feedback_independent.md`，再查代码与允许的 Main 原件。未用 R53 摘要替代源码，未使用 Claude 意见形成技术结论。
- 当前现场边界：Main 原账2314（12/03 14:26–14:27 JST）报告现役 2026.11、3仓0挂、8次采样均准新开、5份不同源观察、对账 PASS；14:00 30币均准入但无信号。采样不充连续全天。见 [M2314](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7368784199)。

## 必须更正的 before_outbox 说法

若 R53 曾称“开发包没有 before_outbox”，按当前冻结源码该措辞已过时：

1. `pack_new.publish_development_sample`（762；回调800）已有 `before_outbox`。当 prospective 开启或存在原影子意图时，回调验证 `_development_shadow_original` 并写 `development_paper_arm_sha256`；原件包括 ready/control/public 的绑定，属于纸盘运行身份见证。
2. **该回调没有创建反馈比较或回放规则。** 它未调用 `freeze_package_replay`、`freeze_package_comparison`、`freeze_forward_package_replay`，也没有写 `freeze/feedback_replay_rules/<package>.json` 或比较登记。`development_sample_outbox` 后续复核的是同一见证身份。
3. `refresh_hub_status.native_prepare_forward_paper`（1067）在 `development_sample_sha256` 分支直接调用上述函数；standalone 时随即返回。另一条 forward 分支的 `before_outbox`（1158）才调用 `consume_feedback.freeze_forward_package_replay`。所以存在共享外层入口，不意味着两分支共享经济登记。
4. 直接挪用旧 helper 不成立：`validate_nr_shadow_arm`（1717）要求两币，且旧 NR 签包要求 prepared/deployment 与固定 NR 策略渲染器；另一 generated-return 分支也是其原冻结合同。当前开发包是30币/VOL_STOP，必须按真实合同扩展对应消费者。

已执行原函数隔离核验：两币返回 ACCEPT，30币返回 `feedback_nr_shadow_registration`；AST 读取三条实际回调，对比 development 只调用见证验证，普通 package 调用 replay 冻结，forward 分支调用 forward replay 冻结。脚本 `feedback_probe.py`，原输出与源哈希 `feedback_probe_results.json`。这是局部源码核验，不是装机或现场后效。

## 逐层事实表

状态：“已自动”只针对所列版本/范围；“代码具备”不冒采用或当前包能用；“AI接续”指 Main及分派席在既有授权下完成工程或方法决策，并非转交 Owner。

| 环节 | 具体函数 / 合同 | 原现场回执 / 直接原件 | 角色 | 自动状态 | 当前阻点 / 下一可验事实 |
|---|---|---|---|---|---|
| 新机制出题 | `research_generator.generate_page`；`alpha_factory.enumerate_expressions`；`generated_history_supply._coarse_next` | 冻结 PIPELINE§1；源码确定有限 grammar、窗口、预算、科学身份 | Mini程序；AI扩展新机制/数据/评价 | 固定语法内自动分页与去重；新机制选择仍AI接续 | 生成页显式 `NOT_REGISTERED/NOT_EVALUATED`，不能把提议数当完成；尚未证明实盘费用自动改写当前grammar |
| 登记、去重、预留 | `generated_history_supply._coarse_locked`、`freqai_research.append_trial`；`research_generator._history` | 原账2220–2221自动送122件、旧完成题未重领；[M2220](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7346688221) | Mini原账单写者 | 固定现役范围已自动 | 要分别计科学新题、重跑、成本重评、欠样与失败；不以新名称清失败分母 |
| 粗筛 | `alpha_factory.factory`、`generated_history_supply._coarse_result` | #233原账2303：新增2195粗筛，41个现行入围有细筛决定；原账2220链原件 | Mini宿主/研究执行器 | 现役流水线已自动，当前产量仅该观察窗 | 粗筛净正/多重检验通过只是分流；不自动取得实盘经济资格 |
| 中筛 | PIPELINE§1“按实测启用” | 本次未取得独立中筛运行原件 | Mini/AI | 独立层未证；可并入细测 | 先证明节约总成本与误杀可接受；不因图上有一层认定已有程序 |
| 细筛和研究结果决定 | `loop._native_registered_once`→`freqai_research.next_registered_evaluation/run_registered_batch`；`generated_history_supply._coarse_fine_handoff` | M2220–2221：两档已 RESULT→DECIDED；#233原账2276/2277保原错更正与后继完成 | Mini程序；Main装机维护 | 固定已接输入自动领取、回放、决定与续供 | `CONTINUE_NEXT_READY`证明研究供给续转，不证明来自LIVE反馈，更不等同自动发现新机制 |
| 留出、前向、经济资格 | `analysis_gate`；`live_first_entry_v1.verified_holdout_decision`；S8/S24 | #233留出未读、现有开发净正候选经济资格未获；Main成本原帖注明 | Mini评价；非施工者审适用差额；Main采用 | 各验证函数具备；本包经济资格未证 | 开发取样明记 `NOT_GRANTED`；未见窗、完整成本、依赖/多重选择、前向对照不能用开发重复替代 |
| 签包和签前纸盘见证 | `pack_new._development_inputs/publish_development_sample/publish_frozen`；`nr_paper_custody.custody_tick` | 原账2291–2292隔离30币/Root保管/测试钥恢复；#233原账2300–2301：#1044合入、两书装机前验真，原四币未切 | Mini常驻签名程序；Main采用 | 现开发包上传链已用；新增30币纸盘合同为代码+隔离，未证现役装机 | 回调现在有身份见证，但缺经济/replay登记；不得给旧已签包补作事前登记 |
| Hub收件、验签、最小额准入、换包 | `freqtrade_consumer.prepare/check_live_selection`；`live_first_entry_v1.verified_holdout_decision`；`native_test_rotation._candidate/consider` | 原账2214现役30币最小额；原账2284监督已载5a79d08b，两备份PREPARED，自然换包待触发 | Hub程序；Main发布 | 现役收件、准入已用；新版自然轮换后效待证 | 准入类型是开发/留出最小额、probe或renewal，不是通用champion胜出引用；有仓仍按既定退出 |
| 行情→信号→实际开仓 | `position_policy.native_plan/allocation`；现役唯一Freqtrade写者/受保护执行 | [M2304](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7366170642)：09:00 12原请求，3真成交、9发单前到期；三仓保留；M2314门禁恢复 | Hub程序；AI修工程 | 自然信号与规则下单已实际自动 | 并非请求都成交；串行许可/期限与短关闸的成本待自然请求验后效，不能全归单因 |
| 平仓、费用、资金费、净额 | `feedback_v1.rounds/round_execution`：LIVE读交易所fill/commission/funding，USDT不齐保UNKNOWN | M2304：成交额45.1088259、开仓费0.02255440 USDT；当前回合尚无已平交易/资金费反馈 | Hub原写者/观察器 | 老交易成本源存在；当前三仓闭合后的实际回流待自然发生 | 开仓费不是完整回合成本；旧191去重平仓/382腿样本不充当前包成本或全户G1 |
| 签名拉取、持久处置、ACK | `consume_feedback.receive_transport_page/transport_ack_request/confirm_transport_ack`；`feedback_state.Store` | [M2216](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7345592781)：Hub/Mini游标198；[M2285](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7359935723)：现役代码30币隔离17/12/1页、同ACK重发、30唯一处置、均NO_CHANGE | Hub→Mini程序 | 传输/幂等/先落盘后ACK已有实际代码及隔离证据；当前自然新平仓待验 | ACK只承认原件和处置已持久，NO_CHANGE合法；不证明产生后继或改善 |
| 真实费用→反馈政策决定 | `consume_feedback._economic_disposition/_bar_replay_disposition` | M2216、M2280/2285明记当前三个开发包无成交前对照，成本可保全，不能自动派经济后继 | Mini原反馈消费者 | 旧适配范围代码具备；当前30币开发包未接 | 无replay及comparison规则返回 `FROZEN_COMPARISON_NOT_REGISTERED`，沿NO_CHANGE；等新包事前登记和实际成本，不补旧身份 |
| 反馈决定→下一研究 | `runtime_context_v1.preregister_fresh`读取`native_followup_requests`；`freqai_research.register_nr_feedback_diagnostic/_register_nr_match`；`loop._native_before_registered`回放优先 | 直接源码；未取到当前30币 `feedback_id→decision→child READY→RESULT` 原件 | Mini程序；AI补合同与模板 | 已有特定单币/NR双币后继；当前开发包不满足上游合同 | NR匹配邻参还要求冻结`research_neighbors`模板；`_register_nr_match`限定既有单币1m历史计划，不能自动承接任意30币新策略 |
| 在役A/挑战B、择优换入 | `paper_forward_comparison.compare/observe`；`forward_paper_eligibility.read_plan`；`native_test_rotation.rank_evidence` | PIPELINE§2规定通用比较；源码ARMS固定R160 rolling与过去5m规则；`compare`写`promotion=NOT_EVALUATED` | Mini比较；Hub选择；AI续接 | 特定旧纸盘比较/资格路径存在；当前通用champion消费者未证 | Hub排序用双费正、五折正数、双费净额/时间；未见将共同30机会、优势区间、完整尝试分母的胜出引用作为换入消费者 |
| 多规则归因与10–40仓 | `position_policy`按`pair`加权；S25同币不叠；`dynamic_policy`单请求/单执行并发 | M2304实际3仓；M2283小资金正反顺序接受集合不同；PIPELINE§2明确多在役风险预算未接前待实现 | Hub同一写者；Mini组合研究；AI工程 | 单策略多币已证；跨策略风险预算/相关性再分配/规则级归因未证 | 3仓不证10–40容量；30币包不支持40个不同币新仓；需同资本、同机会、相同次序/预留与成本的组合容量实测 |

## 三条反馈路线应分开

### A. 已运行研究产量循环

固定grammar/数据→科学身份→粗筛结果→分流/细筛→`DECIDED/CONTINUE_NEXT_READY`→下一输入，已有 Main 自动续供与结果回执。它能避免重复研究同条件失败，也能按固定规则推进候选，但“独立研究在继续”不能证明消费了某个LIVE回合。

### B. 当前LIVE成本保存循环

实际开平仓与交易所成本→`feedback_v1.round_execution`→签名游标→`receive_transport_page`→`NO_CHANGE`或其他持久决定→ACK。当前30币开发包没有原先冻结的经济/replay合同，因此走NO_CHANGE仍能正确保存费用、资金费和失败分母。当前新三仓尚未平，实际该回合成本入口待验。

### C. 限定合同的后继循环

普通包 `freeze_package_replay` 或特定前向包 `freeze_forward_package_replay` 事前登记→`REPLAY_PENDING`→`advance_bar_replay`→匹配/诊断结果→`native_followup_requests`或NR后继登记→实际子任务。源码确有消费者，不应笼统说“系统没有反馈学习”。当前问题是30币开发包与这些合同未接通，且合法邻参/诊断本身不等于正向盈利改进。

另有 `cost_feedback_v1`/`consume_cost_observation`/`cost_application_runtime_v1` 的老成本重评路线：原事件校验限定DRYRUN及指定producer/pairs，应用规则明确TEST_RESEARCH_ONLY、LIVE=false。它不应被引用为当前LIVE三十币费用已驱动研究生成器的证明。成本重评保原候选/失败身份，也不充独立新发现。

## 最短补接路线与责任

Main在#233审1/9和#1044同域已有有效施工。本席不抢写，不把有限接线扩大为新服务。

1. **新包事前登记：** 沿现有 development `before_outbox` 在同一锁/原子发布交易中，登记真实30币、真实策略/政策、同资本、初始组合状态、执行次序、成本口径、评价窗口及冻结后继模板，绑定 package/request/paper-arm；保原包不可补登。已有纸盘Root ready见证可复用，不重复造保管者。
2. **原反馈消费者接该合同：** 扩 `consume_feedback` 的实际 rule parser/disposition/replay 分支，读 `nr_paper_portfolio` 已保管的完整组合/结算原件，区分执行偏差、费用/资金费、未成交、共同市场损益；缺证继续NO_CHANGE/INCOMPLETE。不要将两币约束直接删掉后宣称支持30币。
3. **原研究消费者取后继：** 从现有`preregister_fresh`/登记READY入口消费绑定的单个诊断或未试邻参，保父feedback_id和原失败分母。若当前grammar无该类型，登记一个明确的可执行桥接规格并由Main采用；不能只写“已派题”。
4. **一次完整验收链：** 新包 outbox前规则原件→Hub唯一验签→原自然信号/开平仓→实付两腿费/资金费→Mini决定→ACK→子任务领取→结果→下一轮消费。每段绑定同一身份；模拟隔离与自然LIVE分别报告。

最小反例：30币共享钱包中另仓仍持有时第一仓平仓；部分成交撤余量；不同遍历顺序；异币手续费UNKNOWN；缺费用延后；ACK回执丢失；旧已发包不能补登记；后继重复拉取只产生一次READY。这些是当前源码和Main原件暴露的具体合同风险，不另加通用放行层。

## 为什么可以长期改进，为什么不保证赚钱

能力上的改进来源，是保存全部尝试及失败、让成本和执行偏差回到下一轮、把开发/留出/未来分开、让在役者持续接受同资本挑战、在明确证伪后修或退。这样可以减少重复走已证失败路线、提高单位资源有效结论、减少人工接续；这些都是可测的O1/G2结果。

盈利只能由新的可比真实证据确认。搜索越多，偶然赢家越多；同机制参数和相关币/重叠窗口不能按独立成功相加。开发净正、更多题、更多成交或更低等待都不保证收益；真实滑点、资金费、资金争用与市场变化可以使效果为零或负。应按S20同账户全钱包权益扣净外部流和完整成本核G1，费用覆盖不足保UNKNOWN；按S21冻结对照、实际采用、非施工者可比后效核G2。负面结果与退役是闭环的正常结果，不是为了维持“改善”叙事而重置窗口。

## 本轮处置

- 已做：冻结独判、直读源码与指定Main原件、核定三种before_outbox差别、执行旧NR原函数的两币/30币反例、完成上述逐层表。
- 阻点：当前三仓未闭合；开发包新组合事前登记/反馈消费者/研究后继合同未打通；通用champion选择和多规则组合预算未证；主线同域Main在做。
- 下一验点：Main下一新包的签前登记及实际消费者回执；当前自然平仓后核实付费用/资金费、持久决定及合法NO_CHANGE；新合同采用后再验同父子身份完整闭环。Owner无操作项。
