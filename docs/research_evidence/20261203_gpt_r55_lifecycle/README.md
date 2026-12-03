# R55：带仓接新规则，机会持续重评

## 已交付与尚未完成

本轮从 main `c6f467f3db52e605e2b6016af286c44bfa34cc46` 的原件续接，先发[独判与推翻条件](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7370228801)，再读 Claude [15:08 原帖](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7369495717)。三个隔离子席分别先冻结判断；独立核查之后才对碰实现。

新增两个可调用的纯逻辑模块：

| 模块 | 实际新增能力 | 明确边界 |
| --- | --- | --- |
| `executor/held_rule_adoption.py` | 固定 legacy 仓位的原退出身份；选择新的入场规则数据；保旧退出完整行情依赖；新净目标仓位仍可按已签目标增减或退役归零。 | 尚未接入真实 Freqtrade loader、完整退出栈、原交易事务或验签消费者；不会下单。 |
| `executor/opportunity_revalidation.py` | 分开信号来源、当前评估、执行尝试三个时间；已证未提交的旧尝试可生成关联原机会的新候选；固定基础数量，不因价格跌而隐含扩仓。 | 覆盖 no-create 分支；部分成交、确认撤单和同币实际调整仍需对应消费者。输出不是下单许可。 |

本轮复跑：带仓模块 **39/39**，重评模块 **20/20、零跳过**；另有8个经济/数量逻辑反例与官方 Freqtrade 2026.11 的初次、重挂、撤单未确认三条调用路径及日历反例。场景是合成数据或固定源码边界实验，不是新增成交、真实收益或全引擎生产验收。两个模块没有 import 时 I/O、订单或服务副作用；本 PR 不修改任何既有生产调用者。

原 #1027 的净目标规划器 SHA256 `b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478` 保持原样，既有46/46与1,681组合的审查范围不扩大。本 PR 沿原审4和审1／9承接，不另建生产队列。#1027 已有79个变更文件，现仓策略最多80；本次将新的代码差额单独交审，不改该策略，也不将旧研究材料重贴一遍。

## 比上轮推进了什么

上轮核清了三仓和九个请求的当前路径，本轮把下一步需要的归属与重评算法写成代码，交了实际接口和可复跑反例。我的两处判断也收紧：旧请求已经终止，不等于经济机会必须永久丢弃；净目标规划器通过，不等于当前 legacy 三仓已能迁入并继续原退出。

现场由 Main 原帖提供，本席没有节点访问或机器账原 JSON 的直接读取。最新已读取的[原账2321](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7370502429)记：新候选 `c845d91389245b720f9595ab678fee0c6b6e5310db21c9dc9c5ef6d513caaa6f` 已由 Mini 自然签发，Hub 15:57:45 JST 唯一验签收件；尚无 Hub 加载和保护性实盘准入回执。16:00 原回合30币检查通过，0新信号、0请求、0订单，3仓继续管理、对账PASS。新候选收件不等于已带仓采用；本 PR 也不改变此状态。

## 非施工复核确实推翻并修正了三处

1. **旧退出的数据不是只有持仓币。** 横截面退出可能依赖整个原币池。兼容层现在保留原 `rule.pairs` 全集，并入已签 `data_requirements` 的 informative 币和周期。反例中旧 BTC 仓还需要未持仓的 ETH/SOL 与 BNB 4h；新目标仅 ADA 时，这些流仍在后续每轮刷新。当前 QFCausalMomentum13 的真实依赖闭包仍须由其原源码/参数核定，不能拿该合成例冒充。
2. **出生身份不是不断增长的订单列表。** 原 `birth_entry_order_ids` 由原入场绑定确定；当前订单列表可以合法追加，但必须保有出生单，新增订单仍由原账户归属核查。第二笔同币入场单真实加入后，不会把旧仓误判为无主。
3. **已证终态不需要刷新成新证。** 原 Gate 的持久 `NO_CREATE` 事实保留原时间并可复用；动态的“暂时没有单”观察仍读当前状态。删除了把终态原证也按20秒作废的多余条件。

非施工审查原件在 `external_target_delta_review.json`、`external_signal_delta_review.json`、`signal_target_delta_review.json`、`signal_target_review.md`。审查绑定两份精确算法 hash，仅通过离线算法及这些差额；不签实际接线、装机或实盘 GO。

## 与 Claude 的对碰

**同意**：长期执行程序维护目标、交易目标与现仓/适用在途之间的差额；新有效规则可继续加入；旧订单终态不能被改写；现有实现不是长期边界。LEAN 的原执行合同是可复用的成熟实现证据，不是“所有全球顶流都如此”的证明。

**不同意直接推出的三件事：**

- 周频做决定，不自动证明旧机会到下一周仍可入场。“价格未跑远”也不能代替当前规则有效性和其成本合同。合成反例中价格不变，资金费或可执行价差变坏，净值即可转负。Claude 的“单期预期收益一半”是待检执行参数，没有原证证明它是通用最优门槛。不会为现有布尔信号另加必须逐笔预测收益的通用条件。
- 仅凭包到期日期，不能断言旧仓之后只剩止损。main `freqtrade_bootstrap.process` 在新开不准时仍走原管理/退出路径；但云端尚缺实际 QFCausalMomentum13 源码、参数、退出栈与三仓映射，因此也不能声称已证明其到期后一定正常退出。[原取件项](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7370335467)要求 Main 补原件。
- “现在预登记在到期前最后一个周频点退出”在当前日期组合不可执行：到期12/09 20:07 JST，下个周四点12/10 09:00，前一个是已经过去的12/03 09:00。日历实验已证，不能补认成已经执行，也不据此发临时平仓指令。

官方 Freqtrade 固定源码另证明：replace 路径不再调用 initial 的 `confirm_trade_entry`。因此未来方案不能只在这个回调接最新资格。**当前 quant-fabric 已有 execute_entry 和 create_order 统一包装**，本反例不是现役绕过风控的结论；应复用它们，减少并行拦截实现。

## Main 的最短实际接线顺序

原承接：[队列 #233 审4及审1／9](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7370335467)。施工不用等旧仓平掉，也不用等完整组合平台建完。

1. **把三仓实际原件接进原账户状态。** 读取实载策略/参数/非秘密配置、原 intent/order/trade 映射；建立每仓原 `birth_entry_order_ids` 和退出来源。不得用同名类、币种或新包猜旧 owner。当前缺的就是这些原件，Main2316 的文字说明不能代替源码闭包。
2. **复用现有同 writer 的 entry authority 持久化模式。** `NativeAccountRoot.select_equivalent_entry`、`expired_writer_control`、`EntryGuard.allow` 已有 TEST 同配方的身份拆分。沿现有锁与事务保存新规则集合，补 LIVE、多规则、资金/风控来源核验；不能只删除 DRYRUN、同配方或空仓判断。
3. **接真正的策略和行情消费者。** loader 按冻结源码/参数取旧退出实例；旧仓调用完整 should_exit/stop/ROI/custom-exit 栈；行情取新开与旧退出依赖的并集。先证明旧仓存在时另一币的新合格规则能进入同一写者；既有原 trade、订单、账库与反馈归属不变。当前 legacy 同币冲突仅是待补适配范围，不是永久上限；目标原生同币可以按净差调整。
4. **把机会重评接到原调用链。** `freqtrade_bootstrap.enter` → `OrdinaryAccount/WorkerPermit` → `NativeAccountRoot/AccountGate`；原事务一次认领一个 successor。同步处理 `current_commission._check_quote_fields` 与 `position_policy._rule_probe_close` 的时钟语义，旧 `signal_at` 和旧账不改。规则合同若原本只有60秒机会窗，先冻结相应延迟入场实验合同，不能将它伪装成纯吞吐修复。
5. **按本次实际差额独审、采用、读回。** 全引擎同构回放需验证旧仓退出、已有单/部分成交、重启和新规则净差额；Main 采用后提交实际加载 hash、同一写者/原账身份、仍有旧仓时的新规则消费回执。没有合格新信号时如实记0，不为证明接替凑交易；合格自然信号到来即由程序走最小额实盘。

已有单写、未知单对账、人工暂停、账户回撤、原账与失败分母保护继续由原消费者承担。本 PR 不增审批层、固定币数、固定杠杆或固定等待天数。模块也不是第二个交易程序。

## 复跑

原 main 源根须包含4个已钉 Git blob（见 signal fixture README）；原 planner 来自 #1027 `5fdb69cf24aeab14a6a02a3f03feb2053bf6606a`，SHA程序会核。环境：Python标准库；目标原规则回放另用 numpy、pandas。以当前检出作为 `--candidate-root`：

```sh
python tests/source_fixtures/r55_held_rule_adoption/run_regression.py \
  --candidate-root . \
  --main-source "$QF_MAIN_SOURCE/producer/historical_return_strategy.py" \
  --planner "$QF_PLANNER_SOURCE/tests/source_fixtures/r49_target_delta/target_delta_prototype.py" \
  --output target_result.json
python tests/source_fixtures/r55_signal_revalidation/run_regression.py \
  --candidate-root . --source-root "$QF_MAIN_SOURCE" --output signal_result.json
python tests/source_fixtures/r55_external_execution/external_counterexamples.py
python tests/source_fixtures/r55_external_execution/external_freqtrade_path_probe.py
```

完整输入/输出和原证索引保存在本目录及三个 fixture README。`external_findings.md` 中原研究工作路径的发布映射是：算法在 `executor/`；外部两条脚本与官方原源在 `tests/source_fixtures/r55_external_execution/`；报告、冻结判断和结果在本目录。包装后的结果见 `target_publication_result.json` 与 `signal_publication_result.json`。

## 接续点

这是一轮人工任务：固定交班 #228/7111109122 只读，未修改。原件冻结、给 Main 的动作与两类方法争议均回现役 #949/#233；继续按 Main 当前实际回执核采用，不能把本页日期当下一轮现状。

尚缺：实际 QFCausalMomentum13 退出闭包与三仓映射、原 writer 的接线与持久原子认领、条件父子单/部分成交全引擎证据、实载采用与后续真实成本反馈。Main16:00自然槽已回证0新信号；原审4具体切分/采用回执仍待。下一自然整点17:00 JST查真实加载、信号和委托；施工与隔离验证先行，不等该整点才动手。没有需要明山操作的新增事项。
