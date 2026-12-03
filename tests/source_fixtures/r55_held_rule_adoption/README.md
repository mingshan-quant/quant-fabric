# R55：legacy 带仓迁移的最小兼容层

本切片只补现役旧仓迁移证明，不替换 #1027 的净目标规划器，不建立新交易账、服务、调度器或交易所写者。当前结果是离线可执行适配器；未执行 Freqtrade 原生 worker、未装机、未下单，不报 LIVE 已采用或收益改善。

## 冻结原件与差额

- main：`c6f467f3db52e605e2b6016af286c44bfa34cc46`。
- #1027：`5fdb69cf24aeab14a6a02a3f03feb2053bf6606a`。
- 原方法：`producer/historical_return_strategy.py` 的 `QFHistoricalReturn.populate_indicators`、`populate_entry_trend`、`populate_exit_trend`、`custom_exit`；SHA256 `fa19b34982debb3c3e5066edc8d4ad0a51fbe483e694fde58258751da9593587`。
- 原净目标规划器：`tests/source_fixtures/r49_target_delta/target_delta_prototype.py`；SHA256 `b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478`。
- 本席首次判断在 `r55/target_independent.md` 已先冻结，再读取 #1027 源码；本次实现没有改动上述原件。

原规划器正确表达“规则贡献合成净目标，退役归零，按净目标减仓”。但这些通过记录不能证明现役 legacy 交易迁入后仍按原退出：例如 A 原持时 4h、持仓仅 1h，净目标归零/反向会立即给 `REDUCE`；A 原 `custom_exit` 此时返回 `None`。这是两种不同的已签合同，不能互相冒充。

本差额是 `held_rule_adoption.py`：把旧仓的原规则内容身份与交易身份固定下来，只将这种 legacy 仓位路由到原退出；新稳定执行器的仓位继续交 #1027 净目标路径。

## 两类合同分别执行

| 范围 | 生效合同 | 退役/新版本的含义 |
| --- | --- | --- |
| 原现役 legacy 仓位 | `legacy_exit_policy=ORIGINAL_RULE`，绑定原 source、参数和交易身份 | `NORMAL_RETIRE` 或从新开集合移除，只停该来源新开；旧仓按原退出栈。新包不隐式改旧持时、止损、ROI、退出回调。 |
| 已证明出生于新净目标执行器的仓位 | `target_rules_policy.kind=NET_TARGET_DELTA`，绑定已核政策 hash | `RETIRED`、新组合贡献或净目标 0 可以正常减仓/退出。没有附加“所有规则都要自然退出”的约束。 |
| legacy 上明确已验证的 risk/exit policy | 引用具体 trade key、原 owner hash、政策 hash | 可提前退出；适配器调用单独的 `policy_exit`。它与普通规则摘除分开留证。 |
| 归属缺证的旧仓 | 维持原运行件及原账，报告 `unknown_owners` | 不改名、不猜新 owner、不调用新目标规划器管理该仓。该币不新增不明暴露；其他已知新币仍形成有效候选，实际账户/未知订单闸门照旧。 |

相同 `rule_id`、不同完整规则 hash 是不同版本。规则 hash 包括源码 hash、参数、币池、周期、预热和绝对期限；不得用可变名称查找替代旧退出。

同币遇到 legacy/UNKNOWN 的暂时冲突属于本兼容层能力边界，不是对未来组合系统的永久限制。原仓确认平掉后同币自然释放；`TARGET_RULES` 原生持仓可以接受同币新组合净目标。本切片不声称已解决 legacy 与新规则同时分享同币一笔 native 仓位的经济归因。

## 最短调用接口

所有输入在现有 Root 权威边界内取得，调用方先验签、核 S24/S25、账户/引擎/风险 scope、现有未知单状态；本模块不模拟验签或给出交易授权。

1. `new_state(scope)` 建立可 JSON 序列化状态；放在现有受保护状态事务内，不建立另一套仓位余额账。
2. `bind_original_trade(state, trade, rule, original_binding_sha256=...)`：只凭原 entry intent/订单归属原件绑定 legacy trade。重复同证幂等，已知旧 owner 不可改成新规则/新净目标身份。
3. `adopt(state, full_target, now=...) -> (status, next_state)`：处理版本、水位、重复、冲突、未来与到期包。调用方在原锁和原持久事务中写回；方法本身不发单、不写数据库。
4. `execution_view(state, native_trades, now=..., verified_exit_policies=...)`：返回 legacy `exits`、新 `entries`、净目标原生 `target_positions`、`unknown_owners` 和 `data_requests`。
5. `refresh_data(view, existing_reader)`：每轮对新规则与旧仓退出数据并集逐流刷新。旧退出默认保留完整原 `rule.pairs`，包括未持仓成员；另并入冻结 `data_requirements` 的 informative 币/周期，不能只取持仓币。相同币/周期取最高已知预热需求。新数据流失败只报该流，不跳过旧仓流。未知归属保原 timeframe 请求；无法证明的历史深度不自行编造，也不授权删除原运行件的其他订阅。
6. `dispatch_exit(route, native_trade_snapshot, original_exit=..., policy_exit=...)`：核原身份后把同一 trade 对象传给原策略 evaluator。`original_exit` 必须按 route 的源码/参数取原退出栈（含 stop/ROI/custom exit），不能只取新活跃策略或只接本次测试过的 custom exit。
7. 对 `target_positions` 和无 legacy 冲突的新币，沿原 `aggregate/plan_delta` 及 position_policy/单写者执行；不要把 legacy 仓位的净目标 0 传给 #1027 代替其原退出。

`bind_target_trade` 仅接收原下单/成交归属已证明在 `NET_TARGET_DELTA` 政策下出生的交易；参数名含原证 hash 不代表已经验证原证。Root 必须从原 entry intent 取政策身份，不能给一笔未知旧仓临时编造该身份。

## main 的实际接点

现成身份拆分和持久化结构应复用：

| main 原件 | 已有能力 | Main 接入本切片所需差额 |
| --- | --- | --- |
| `executor/account_native_root.py:select_equivalent_entry`（起于 139） | 同一 writer、Root 验证候选、原 account gate transaction/CAS、持久 `entry_source` | 沿这条权威选择模式保存候选组合与 legacy owner pin；新增组合/账户/引擎/风险 scope 的实际验证，保源 record/期限。当前函数限定 TEST 同 recipe、禁 dynamic，不能只删除条件。 |
| 同文件 `expired_writer_control`（244） | writer A 与 entry authority B 的风险/期限身份分开 | 从本次目标取得新开集合；旧退出继续按原 record，不让新开失效连带关闭旧仓管理。 |
| `executor/freqtrade_bootstrap.py:EntryGuard.allow`（207—218） | 原 writer 与 `entry_authority` 对照、期限/账户控制 | 复用身份对照方式，补适用 LIVE、多规则和保护来源验证；不靠把 `DRYRUN` 判断删掉放行。 |
| bootstrap 的策略加载/分析与原 exit 调用处（`install_hooks`、`exit_trade`） | 单 bot、原订单上下文、原 trade_id 与 reduce-only 校验 | 增加按内容 hash 取原规则实例的 dispatcher；市场数据订阅取 `data_requests`；逐笔退出调用完整旧规则栈。当前代码统一使用 `bot.strategy`，因此这一步未接不能报完成。 |
| `executor/freqtrade_supervisor.py:collect_native` | 实际 trades/orders、原 `ft_trade_id`、snapshot hash | 用现有 Root 原件增强下面的输入字段，核下单/交易归因；不要改 native trade ID、订单 ID 或反馈 run/package。 |
| `executor/native_test_rotation.py:consider` | 现役整包、空仓切换 | 继续作为原整包路径；有仓规则集合改变应走上述同 writer 权威选择，不直接删 `due`/锁内空仓检查。 |

### 现场必须给出的身份字段

`trade` 使用 native 快照事实并补 Root 原归属：`id`（native trade ID）、`run_id`、`package_sha256`、`pair`、`is_short`、`open_date`、原 `enter_tag`、`birth_entry_order_ids`、当前 `entry_order_ids`、`timeframe`（native 分钟整数或规范周期）、`is_open`。

`birth_entry_order_ids` 从原出生 entry binding 取，是不可变归属；当前 `entry_order_ids` 是现有原账已核属于同一 native trade 的入场单集合，可合法追加，必须仍包含出生单。新增单不能改变出生 owner。`amount`、新部分成交、当前订单集合或剩余数量可变化，不作为不可变身份字段。此原账核对仍由现有 Root 收集/对账负责，不凭随意列表授予新身份。

`original_binding_sha256` 指向原 entry intent/订单归属原证；`rule` 含完整参数、原策略制品 `source_sha256`、`rule_id`、原完整币池、周期、预热、绝对开始/终止时间。额外行情依赖在该冻结规则的 `data_requirements=[{pair,timeframe,startup_candles}]` 中列明并纳入内容 hash；此适配器已支持这些 K 线流，不冒已覆盖其他外部数据类型。不得只凭当前包、同名策略、币种或 enter_tag 猜原规则。

原 native trade/order/feedback 不迁号、不重建；snapshot/规则映射持久化用原 Root 原子事务与现有 writer 锁。此模块纯函数不提供宿主锁、签名、trade ORM 写者、订单 outbox、账户观察或服务启动器，不能单独启动生产。

## 可复跑证据

在仓库或冻结检出目录运行，`MAIN_SOURCE` 与 `PLANNER_SOURCE` 路径需指向上文两份 SHA 固定原件；它们的 SHA256 在程序内校验：

```bash
python tests/source_fixtures/r55_held_rule_adoption/run_regression.py \
  --main-source "$MAIN_SOURCE" \
  --planner "$PLANNER_SOURCE" \
  --output RESULT.json
```

依赖 Python、numpy、pandas。测试从 main 原 AST 取四个方法原样执行；没有复制退出公式作为另一实现。#1027 原 `plan_delta` 也直接载入。SQLite 只在临时文件证明状态重开后的身份、水位与数据需求一致，不建议建立新生产账。

39 个反例包含：持仓 1h 时新 1h 规则不能抢走旧 4h 退出；旧仓到 4h 真退出；旧币不在新集合仍每轮刷新；有仓时另一币的原信号生成与原规划器可进入；同名异参数版本；到期水位；未知 owner 单币隔离；原 tag 改动；重绑冲突；显式政策提前退出；目标原生仓位退役正常归零及同币增量；SQLite 重开；原 trade 对象/身份不被改写。

独立复核指出的两项已修：初版把全部入场单列表当成不变身份，会在真实追加第二单后丢 owner；初版只保旧仓自己的行情，会漏横截面退出所需未持仓成员。现新增“第二入场单确实出现后仍 TARGET_RULES”与“旧 BTC 仓依赖未持仓 ETH/SOL 和 BNB 4h，每轮全部刷新”的反例。后者是合成依赖合同，不冒现役 QFCausalMomentum13 30 币数据闭包已验；该源及实际数据路径仍须 Main 原件核证。

## 验证边界与 Main 下一验点

已证的是兼容层对两类合同的分派与状态，不是交易收益、全 SDK 退出行为或安装闭包。Main 生产接线仍须在同构原仓状态验证：旧规则 loader 与完整 `should_exit`/stop/ROI 作用于原仓；新组合签包/资格/风险来源核通；原规则完整依赖并集真实读回；同 writer、原交易和原反馈身份不变；在旧仓仍开着时有合格新规则实际被消费。任何一项缺证只报该缺口，不以当前 39 例代生产 GO。


## R55 publication layout

The reviewed algorithm is published unchanged under `executor/held_rule_adoption.py`. No production caller is enabled. The runner loads that exact file from `--candidate-root` (default: this checkout root), separately from the frozen original sources supplied by the other arguments. Use the runner; direct unittest discovery is not the publication entry point.
