# R56：修复退出政策故障扩散，定位持仓换数据的真实消费者

## 已交与未交

本轮在 PR1056 原头 `98eb5c83fcd4f76e87ebf7025cb030ad885529f0` 上修复
`executor/held_rule_adoption.py`。坏的替代退出政策只撤掉该替代路径；能够核验原归属的仓位继续原退出。
缺归属或非法时间框只隔离对应仓，其他已核仓位继续。重复政策没有先到或后到覆盖的赢家。

**这次交付不是生产持仓换包完成证明。** 当前 main `b603b7bd79ad27c782199856fa50341de6b62607`
尚无 PR1056 模块的生产调用者；Main 最新已读现场原帖报告三份候选 PREPARED，但未启动新候选。
本席有 GitHub 工程原件和现场原帖，未取得 Hub 原数据库、实载 QFCausalMomentum13 策略/参数及三仓映射的字节本体。

本轮没有交易所调用、真实下单、生产状态改写或新服务。现役三仓继续原程序管理。

17:03 追加已读的 [Main 原账2326帖](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371758378)：
17:00 旧回合实际分析30/30币、门禁通过、入场信号0，截至17:01:37无新委托，原三仓/0普通挂单/对账PASS。
这是旧回合本轮没有信号；另三份新候选仍受空仓接替条件限制，两者不能混为同一阻因。
同帖报告24小时去重粗筛253445、细筛196、经济资格0；云未取得该计数的原数据库，不能把吞吐提升计成已赚钱。
本帖与修订后的方法原文另保留在 [original_posts_after_1700.json](original_posts_after_1700.json)。

## 独判、反例和修正

- [先冻独判](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371493550)：先读 main 原件，再读本轮 Claude 意见。
- [Claude 原反例](https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371161830)：一笔坏政策让另一仓退出消失。
- [Main 四项扩展](https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371465392)：owner、政策 hash、重复政策、坏 timeframe。
- [本席认错并承接](https://github.com/aba415319ming/quant-fabric/pull/1056#issuecomment-7371584544)。旧 39 项没有覆盖这组失败，不能当该边界完整性证明。
- [实际施工原项](https://github.com/aba415319ming/quant-fabric/issues/233#issuecomment-7371600404)。
- [对碰后修正主路](https://github.com/aba415319ming/quant-fabric/issues/949#issuecomment-7371714319)：固定执行类＋已验签规则数据＋每币净目标优先；旧退出双路由只作为未迁规则备用，不作为所有新规则的前置。

仓位的历史归因不等于永久保留旧规则的控制权。已签迁移政策可把现仓纳入新目标；旧实际订单、费用、资金费和账务事件保持不变。
标记价交接只作另列的分段收益投影，不能伪造交易所成交，也不能与最终平仓收益重复计数。

## 本次修复的可复跑证据

| 验证 | 原头 | 修复后 | 范围 |
|---|---:|---:|---|
| 作者新增逐仓故障用例 | 3/12 | 12/12 | 合成两仓，四类原反例及相邻传播路径 |
| 非施工者独立用例 | 四原反例均抛全图 | 14/14 | 自建输入，未读取作者结果代验 |
| 原 R55 兼容用例 | 已有原输出保留 | 39/39 | 真实冻结源方法＋原净目标规划器，非完整实盘引擎 |

修复模块 SHA256：`bdb636859a9cc40537b6a9224318f9ffd9bf7aeb20f9939ec3c8425b0af13cbd`。
独立 GO 仅限这份纯模块差额，见 [external_fix_review.md](external_fix_review.md)。

在本 PR checkout 根运行：

```bash
python tests/source_fixtures/r56_held_exit_isolation/run_regression.py --output /tmp/r56-author.json
git show 98eb5c83fcd4f76e87ebf7025cb030ad885529f0:executor/held_rule_adoption.py > /tmp/r56-original.py
python tests/source_fixtures/r56_held_exit_isolation/independent_review.py --module executor/held_rule_adoption.py --baseline /tmp/r56-original.py --output /tmp/r56-independent.json
```

原失败输出 [isolation_before.json](isolation_before.json)、修后输出 [isolation_after.json](isolation_after.json)、
[独立完整输出](external_fix_review_result.json)、[原39项修后兼容输出](existing_39_after.json) 均保留。
R55 目录中的旧结果和清单继续代表旧冻结头，不改写为本轮结果；当前文件摘要由本轮 manifest 单列。

## 为什么尚未带仓接上

当前 `native_test_rotation` 在 LIVE 持仓时提前返回，新候选尚未进入评估，不能把旧回合的零信号当新候选没有机会。
准备、选用、实际加载、信号、下单、成交和费用回流是不同原件；新策略晋级不是买卖信号。

独立源回放另定位以下实际消费者问题，相关脚本均固定 Git blob，未修改被调用的原方法：

1. 只包最终退出太晚；只包正常退出又漏挂单维护和 after-fill；完整旧规则迁移前不能漏其止损/ROI/数据依赖。
2. collector 原本按单个 strategy/pairs 核全账，不能仅换类名或改旧 Trade.strategy。
3. 同类名的规则数据更新也会遇到旧分析缓存和 commission 快照；更新修订号需让原分析读者真正采用同一版本。
4. `AccountGate.reserve_intent` 的 entry_source 及 WorkerPermit 的该来源路径仍是 TEST-only；固定类名不能自动获得 LIVE 新来源的原请求权限。
5. `adjust_trade_position` 开关不是完整加减仓接线；正调整要经过原 execute_entry/委托门，负调整有 stake 与基础数量换算，需保留部分成交、在途和费用归属。

这些是要改通的具体缺口，不增加新的策略资格门。

## 施工选择与下一验点

主路先把现役 QFCausalMomentum13 规则表达成固定执行类的数据，在同开发窗核逐笔等价，再以已签迁移政策在带仓状态换成另一份合格数据。
原 writer、数据库及订单身份不改；新的数据修订、签包来源和实际采用回执进入原账户事务与反馈链。
不再以所有旧仓先平为前置；某一规则尚未迁移时的旧退出兼容不能挡住其他合格币的执行。

Main 承接共享生产入口，本席已要求 17:15 JST 给具体施工头、承接和下一验点。首次带仓回放应今天运行，不能把 12/08 才有可验头作为无条件等待。
实验证据需至少包括：A 三仓存在→采用 B 数据→原程序有效新开/增减意图→原最终下单门→账与费用回流，及重启/过期/部分成交的相关恢复。
已有未变退出证据可复用；不为凑一套新总测反复跑无变化部分。

待 Main 发布的非秘密原件：旧实载源/参数/数据依赖、三仓原订单来源映射、新候选准入和准备记录、16:49 原 SDK 回放输入输出。
本席不能用现场帖里的摘要替这些原件。缺项由有节点权限的 Main 提供，无需明山操作或重新授权。

## 官方方法依据

- Freqtrade 固定官方源 commit：`5defb92b6064de80c19c197f7d7668015118f4ba`；本轮原方法 probe 的文件 hash 及边界随各输出保留。
- [Freqtrade callbacks](https://www.freqtrade.io/en/stable/strategy-callbacks/) 分列退出、止损、订单维护、加减仓与成交回调；不能将一个退出回调当整个执行生命周期。
- [LEAN execution](https://www.quantconnect.com/docs/v2/writing-algorithms/algorithm-framework/execution/key-concepts) 将组合目标与执行分离，计算剩余待下数量时考虑持仓和在途订单。这里只用来支持接口选择，不拿其存在证明本系统收益或已经接通。

所有现场数值仅据明确标出的 Main 原帖。G1 新增成交/净收益后效尚未验证；本轮新增是具体缺陷修复和可复跑的实际入口反例。
