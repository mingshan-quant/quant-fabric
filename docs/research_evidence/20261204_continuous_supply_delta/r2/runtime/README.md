# 固定写者与连续多规则：原件审计

席位：GPT独立源码切片；场地：云端离线；未参与 #1064 生产施工；2026-12-04 JST。

## 结论与版本

main 冻结为 `9dccc67eb6a1c9c239f5603a0ecebe6059c5237e`；实验冻结为 #1064 `94b25b822461b875253eb9ea39634a8f5d076861`。最后一次有界续核为 `7f9bc6e49d530c0870bcef159f66b0466bb6771f`，仅核发生变化的原件，不追其后版本。

结果：候选已有固定写者读取规则、逐规则求值、净目标规划、原写者收单钩。当前源码仍不能证明“新包发布后自动形成新订单”的完整消费者闭环；旧写者期限、币池和周期也仍有绑定。到期退出求值已存在，不再沿用“到期规则完全不能求退出”的旧指控。

最小实验确认：新规则订单仍有效时，仅让旧写者包或准入期限到期，四层原许可都关闭新开；同一原 Wire 对 CLOSE 仍放行。数量没有独立的固定 N 上限，但存在 4MB 规则版本、4MB 决策回执、50KB 控制文件等硬边界。不能据此报已支持千或万策略。

本轮不修改生产代码。#1064 同域在施工，交原件与最小改法，不另起写者。现场加载、真实成交、真实成本后收益均由 Main 原回证另核，本报告没有对应现场权限或收益证明。

## 实际调用链

| 层 | 原件与实际接入 | 仍缺什么证据 |
|---|---|---|
| 规则发布 | `live_ctl.py::publish_rules` 调 `stage_rule_revision`、`publish_rule_inputs`；同一 Root 账落版本；本入口没有要求空仓 | 定时供给如何选择完整规则集合并实际调用这一入口 |
| Worker 读取 | `freqtrade_bootstrap.py::observe_live_rule_inputs` 位于原 `process` hook；原 Worker 事务读游标与源 blob，随后求值 | 现场加载回执与每轮消费者原件 |
| 信号求值 | `LiveRuleEvaluator.evaluate/_signals` 真实调用官方策略加载和分析钩；同边界/版本复用决策回执 | 本环境没有官方 SDK，未报完整策略吞吐或现场分析通过 |
| 净目标 | `prepare_rule_net_targets` 调 `apply_rule_decision`、expiry projection、reconcile；`retain_rule_net_order` 固化精确订单 | 本 PR 改过的 14 个 executor 文件静态直调扫描，尚未找到这两个方法的自动运行调用方。不能把可调用方法当已采用 |
| 下单消费 | Worker 钩会调用 `reduce_published_target`/`enter_published_target`；supervisor 调 `project_rule_net_order` | 后者只重投已有 proposal，不会自行新建计划/订单。仍需原批准尺寸、身份、费率与发布计划的生产消费者证据 |

`call_chain_scan.json` 保存精确调用位置。它是静态直调扫描，不能排除未读取的反射入口，亦不冒现场运行证据。最后头新增每币验证资金包等权分配、真实签名费率处理，但不据此宣布整条链已首发成功。

## 已实证：旧写者期限仍挡有效新规则

实验把上游控制、规则版本、订单与游标固定为有效，分别只改变旧写者包期限、旧写者准入期限，执行原函数。对照结果：

| 原路径 | 旧写者仍有效 | 旧写者包或准入到期，规则订单仍有效 |
|---|---|---|
| `risk_control` 的 `live_candidate_entry_eligible` | true | false |
| `EntryGuard.allow` | PASS | `entry_control_closed` |
| `WorkerPermit._check_live_target_control` | PASS | `account_live_target_offer_expired` |
| `WireJournal.target_order_allowed`，OPEN | true | false |
| 同一 Wire，CLOSE 且 `new_entries_allowed=false` | true | true |

重要原件：

- `freqtrade_supervisor.py` 403—420：`entry_deadline(binding)`。
- `freqtrade_bootstrap.py` 224—245：guard仍读原 binding 期限。
- `account_native_client.py` 309—312：新目标许可的截止时间仍包含 `entry_deadline(self.binding)`。
- `live_orders_v1.py` 82—94、131：原 Wire 的 ENTRY 仍先核旧写者期限。
- `live_account_v1.py` 的 account observation 更新将 `new_entries_allowed` 继续绑 `live_candidate_entry_eligible`。

最后头的前四个门及其期限依赖，Git blob 与 94b 完全相同，见 `final_deadline_blob_comparison.json`。这是连续供给跨旧写者期限的真实代码阻点；是否影响本次少量规则首装，应按当前写者剩余期限和本次采用窗口定，不能凭该发现扩大不相关首装门槛。

实验无下单 API 调用。上游准入是离线放行夹具，因此它证明原函数的阻断条件，不证明完整验签、风险通过、SDK行为或实盘成交。

## 入场、持仓退出与新版本

最新 `LiveRuleEvaluator` 保留 `exit_only` 路径：到期规则禁 entry，仍求 `exit_long/exit_short`；Root根据历史贡献投出 `live_rule_exit_only_packages`。这一层已实现，不能再报完全缺失。

同时，跨规则版本仍有独立问题：`stage_rule_revision` 对新集合每个成员重走 `_rule_member(now)`，后者要求当前时间早于 entry deadline。清理切片的最小原函数反例已由本席独立复跑：保留到期 A 并加入有效 B 被拒；删 A 仅发 B 可以建新版本，原 `apply_rule_decision` 将 A 的原始贡献从 10 退为 0。见 `cleanup_cross_review.json`。这一结论不等于已发出平仓单，也没有把纯 reconcile 的 fallback 当成最新生产 expiry projection。

原普通仓位与净目标接管身份也分开：`reconcile_rule_targets` 对非 target-owned trade 返回 `ORIGINAL_TRADE`，不能把所有既有持仓直接计为新净目标已经接管。

## 数百、数千、数万的实际限制

### 1. 规则元数据大小

使用与实际相同的字段结构、规范编码及原 Worker reader：

| 合成单币规则数 | 规则版本字节数 | 原 4,000,000B reader |
|---:|---:|---|
| 100 | 69,157 | PASS |
| 1,000 | 689,257 | PASS |
| 5,000 | 3,445,257 | PASS |
| 10,000 | 6,890,257 | `account_protected_file` |

同一描述符下最大是 5,805；合成 14 币描述符下是 4,509。它们是特定字段长度的编码容量，不能称系统策略上限。缩短策略名并省去可空准入 hash 的 10,000 条示例仍为 6,130,257B。最后头新加验证权重和 authority 字段会增加元数据，不会消除这条 4MB 界。

### 2. 到期退出名单更早碰到 50KB 控制界

执行原 `published_rule_control` 输出完整 `live_rule_exit_only_packages`，再由原 `read_fixed(..., 50_000)` 读取：

| 同时保留的到期退出规则 | 最小夹具控制字节数 | 原 reader |
|---:|---:|---|
| 500 | 33,887 | PASS |
| 700 | 47,287 | PASS |
| 750 | 50,637 | 拒绝 |
| 1,000 | 67,387 | 拒绝 |

真实控制还含其他字段，剩余空间只会更少。最新头 `published_rule_control` 和所用编码/哈希原函数 AST 均未变。这是扩至数百/千条时应改成有界引用或分块等形式的容量问题，不构成当前少量规则首装的新前置。

### 3. 计算复杂度与数据共享

同闭合边界的原始行情由 `ClosedRuleMarket` 统一取快照和校验，多个规则使用同一市场底座。`RuleDataProvider.ohlcv` 为每规则复制 DataFrame。新版本/新边界时 `_signals` 为每条规则建临时目录、加载策略、`ft_bot_start`、`bot_loop_start`、`analyze`，串行执行；没有看到持久策略实例池或共用指标缓存。同边界复用 receipt 仍重读 hash 活跃源 blob，并重建/核市场快照。

净规划还存在一个确定的二次项：`members = [... if ... in set(packages) | exit_scope]` 每次循环重新构建集合。最后头在 `live_net_targets.py` 97 行仍然存在。

| 规则数 | 原函数本轮单次本地耗时 | list→set 元素访问数 |
|---:|---:|---:|
| 100 | 0.001945s | 10,400 |
| 1,000 | 0.045794s | 1,004,000 |
| 5,000 | 3.141855s | 25,020,000 |

计数插桩返回与未插桩输出完全相同。新增离线仅移出重复集合构建的对照：5,000 规则由 3.141855s 变为 0.072481s；三档输出均与原函数逐值/hash 相同。这里只改实验内函数，未改生产源码。耗时只对应 94b 的无入场合成纯规划，不包括策略 SDK、数据库、行情和现场 CPU；最后头只确认二次表达式仍在。最小修法是把活跃集合及其与 exit scope 的并集移到推导外，复用集合；这是后续容量优化，不提升为少数规则首装阻断。

其他源码边界：`NativeLimits.validate` 限 Worker 256—1,280MiB RAM、100—1,000 cpu_millis、32—256MiB state。策略求值允许的信号窗口为 `boundary + min(timeframe, signal_ttl_seconds)`，TTL 1—120秒、动态 policy默认60秒。没有完整 SDK 压测便不能把字节容量冒充有效策略吞吐。

## 用户三个问题的精确回答

1. **能接几百/千/万？** 少量规则原件能力正在成形；百/千条不能仅按有无数字上限回答，须先量真实策略的窗口内吞吐及控制文件容量。当前一万条完整元数据已超 4MB；千条同时 exit-only 又超 50KB。未证明生产支持数百/千/万。
2. **升级一定要空仓？** 发布同一固定写者的规则版本不以空仓为条件。更换运行代码/引擎/身份是另一条迁移路径，不能把规则热更新能力推成所有软件升级均可带仓。原非净目标仓位继续由原身份管理。
3. **新包能立刻下单？** 发布只把有效规则送达。还要同原写者币池与周期、真实求值、净目标尺寸与费率、原许可及成交条件。1h规则在该小时第30分钟发布会处于边界后 TTL 外，当前 evaluator需等下一有效闭合窗口；不能保证收到包即下单。

明确币池/周期限制在 `account_native_ordinary.py` 125—127：所有需要币对必须属于 `binding['pairs']`，所有源 timeframe须等于 `bot.strategy.timeframe`。这不是只读函数的限制，是实际 evaluator 的整轮检查；一条不兼容源可使本轮决策不可用。

## 交付与复跑

直接运行：

```sh
python probe_runtime_limits.py --source-root /absolute/path/to/checkout-of-94b25b822461b875253eb9ea39634a8f5d076861 --output /absolute/path/to/result.json
```

脚本只需 Python 标准库与指定原仓源码；14 个实际依赖（含包初始化文件）Git blob 在 import/执行前验证，缺件或不匹配立即拒绝。无需拷贝本审计的 main 树，也不需要官方 Freqtrade SDK；缺 SDK 是本实验边界，不伪造 SDK 验收。脚本不应在生产目录运行或给予业务密钥。

本轮最后一次完整实验输出为 `probe_runtime_limits.result.json`。`source_manifest.json` 是39份核读源码的原blob和URL清单；`final_delta_manifest.json` 是最后头五份变动源码清单。源码拷贝仅用于本地核读，不必随报告提交。

独立性：先读治理及原代码、冻结 `precommit.json`，未读Claude/其他GPT评论或摘要。冻结前收到 root 对 expiry projection 的窄提示，因此该点不冒完全盲审。冻结后才交叉复跑清理切片。未访问Hub、Mini、业务钥或下单接口；未更改生产、队列或Main写域。
