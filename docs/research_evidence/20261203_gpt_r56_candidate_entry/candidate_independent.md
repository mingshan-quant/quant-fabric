# R56 隔离核证：新候选首次实盘入口（冻结独立判断）

- 角色：云端 GPT 隔离核证；未参与当前候选施工，不接 Hub/Mini 现场，不下单。
- 工程基线：aba415319ming/quant-fabric @ b603b7bd79ad27c782199856fa50341de6b62607。
- 独立输入：该 head 的 AGENTS.md、SOP.md、PIPELINE.md、ROLES_SCOREBOARD.md、docs/GPT_REVIEW.md 及下列源码。冻结前未读 #233、#949、PR1056 的正文、评论或别席结论。
- 现场身份和采用：尚未取证；不把 main 能力当已经装机。

## 判断

1. “晋级”须分阶段。PIPELINE 粗筛只分流到细测，不产生实盘资格；S24 的初次最小额开发验证路径要求冻结开发评价扣双倍佣金并计资金费后净正、前视/递归 PASS，可在留出确认前签包；初次最小额不等 >=14 天前向，也不等经济替换胜出。经济晋级/加码是另一资格，不得混称。
2. 源码把实际入口分为至少六段：Mini 开发包 publisher → Hub 验签收件 → 受保护首次入场 receipt 与 Consumer.prepare → 原 selector 选用与实际加载 → 原策略自然信号 → 同一账户政策/订单写者。任何单段 PASS 都不等于真实下单。
3. core/producer/pack_new.py::_development_inputs (约641–724) 检查 exact request/files/freeze/evaluation/model/costs 身份、engine=2026.11、2倍佣金成本净正、lookahead/recursive PASS、qualification=FROZEN_DEVELOPMENT_MINIMUM_V1、formal_qualification=NOT_GRANTED。publish_development_sample (约762–810) 用现有常驻签名者发布不可变 TEST envelope，可能等待 signer、过期或 prospective 影子准备；没有要求等待14天。
4. executor/freqtrade_consumer.py::_publish_live_first (约790–843) 从受托管原评价构造受保护 receipt；_admit_live_preparation (约886–895) 无 receipt 抛 LiveEntryReceiptPending，prepare 和 check_live_selection 重新绑定并校验。Hub receipt 的开发验证 decision 明记 economic_qualification=NOT_GRANTED，不是经济晋级。
5. executor/native_test_rotation.py::ranked_packages/_candidate (约120–199) 会扫描入库 VERIFIED/DRYRUN 包，逐包有效性与 LIVE 准入核验，不是看到候选名直接选用。due (约42–60) 只要有持仓或未结订单就返回 None；空仓后由过期、3笔平仓、72小时无成交等触发；首个多币包另有条件。maybe_rotate (约684起) 在触发前会走 _consider_held_test；该分支范围及现场加载须进一步核。尚无证据证明全新 LIVE 候选可在现存仓位下接替。
6. executor/freqtrade_bootstrap.py 持久化 loaded_runtime，记录 ANALYSIS 的 enter_long/enter_short 和 gate_reason，再由 execute_entry/ordinary begin_entry 等原回调走真实订单入口。具备最小额资格、选入并加载后，应由程序自动对自然有效信号下单；晋级事件本身不应伪造自然交易信号。
7. 可疑限制是：整包 selector 对非空仓直接不轮换，且空仓也可能仍受原轮换触发约束。若新候选已齐 S24 最小额资格与 receipt，现役包的其他币仓位长期挡住其实际装载，则是执行能力瓶颈，应修生命周期与身份隔离；不能用“尚未到信号”掩盖未被加载。反之候选未齐评价/receipt，则先定位该首断，不泛称仓位卡住。

## 推翻条件与最小检查

- 若实际候选只有粗筛 KEEP/细测 READY：推翻“已具最小实盘资格”，逐项查冻结开发评价及 diagnostics 原件。
- 若 candidate receipt 尚不存在或 prepare 拒绝：推翻“只被旧仓阻挡”，取原拒绝 reason 与 source_at。
- 若实际运行 selector 已有经过审查/装机的 LIVE 带仓续接，并且本候选符合其源码、参数、执行组件一致约束：推翻“持仓必卡”；仍需记录本候选是否符合，不能用同类候选替代。
- 若原 selector/loaded_runtime 已选入 c845d913 对应完整 digest，且 ANALYSIS 证明无自然信号：等待属于自然事件；不因无订单推断停工。
- 若已加载且有有效信号，但订单前状态卡住：核账户、订单、commission、freshness 原 gate_reason，不凭评论猜原因。
- 若源状态显示候选可选却因人为审批/人为定时无进度，则与同版机器逐批不增加审批、合格候选不等配额的规则冲突，应要求自动原入口消费并提供采用回执。
- 必取当前候选 strategy.py/config_fragment/parameters/evidence/manifest 的可复取原件或明确缺失项；旧相似策略摘要不能代替。

## 现场待取字段

c845d913 对应完整 package/request/candidate digest；冻结 strategy.py 与参数；qualification/formal_qualification；development freeze/registration/evaluation/native_cost/diagnostics 的完整哈希及可复取原件；publisher outbox/Hub intake receipt；LIVE admission receipt；consumer runs 状态；selector selected/current/rejected/transition；loaded_runtime 当前 run/package；自然信号分析行与实际订单身份；Main 源时刻和实际加载 tag。

## 当前结论边界

源码证明初次最小额与经济晋级不是一回事，且晋级不直接等于订单；当前 c845d913 是否已经合格、卡在哪一段，以及 PR1056 当前 merge/deploy 状态均 UNKNOWN，下一步才读现场 Main 原帖和 PR 原元数据并对碰。

