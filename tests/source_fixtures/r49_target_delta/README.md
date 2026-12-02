# R49 每币净目标差额：便携离线原型

本目录供 Main 在原执行域评估、复算和吸收接口。**已获非施工者 GO 的对象是纯计划器；本包不含交易客户端、服务、调度、签名器、策略筛选器或生产接线。** 没有现场采用、真实成交或盈利改善结论。

## 版本和证据

| 对象 | 固定身份 | 结论 |
|---|---|---|
| 当前 `target_delta_prototype.py` | SHA256 `b37098fb3a3c675c44b463a20d26da0a2da69b4539e8d257efd17342a1ebc478` | 字节与非施工独审 GO 一致，10,544 bytes。 |
| 旧候选 `evidence/revision0/target_delta_prototype.py` | SHA256 `e1ad804e52204e385b381f37af117c782a25e4b99e9afc942555553c61f84eca` | 独审14项中11过、3失败，来自下述2个原因。 |
| 独审原件 | `evidence/independent/` | 修后仅复验原失败及必要邻近10项，10/10通过；完整判定见 `FINAL_REVIEW.md`。 |
| 工程事实基线 | `aba415319ming/quant-fabric@f95c7c9070a2bc4f42f91b2775f2e844a043fb14` | 来源取件说明见 `SOURCE_READBACK.md`，不将它替换成后来 main。 |

独审原文、脚本、结果及 `REVIEW_MANIFEST.json` 保持原字节。历史脚本保留当时绝对路径，属于取证原件；下面的便携入口不导入或运行它们。新的便携包装是作者整理的复跑工具，独审 GO 不自动扩展到任何包装或生产实现。

## 独立复跑

需要 Python 3.9+ 的标准库（本包实跑 Python 3.12）。在任意目录执行本包入口，例如进入本目录后：

```bash
python -B run_regression.py
```

预期：当前候选 **46/46**，原有小网格不变量 **1,681** 组；退出码0。回归仅使用临时目录中的 SQLite，结束自动清理；默认只输出摘要，不写结果文件。要保存完整结果：

```bash
python -B run_regression.py --output replay.json
```

便携计数由原作者40个纯原型检查加6个两缺陷回归组成；原48例中的7个真实仓库函数检查和1个资金算术演示没有混入本包。`minimum_entry` 使用明示合成样本，不冒已运行真实交易所过滤器函数。独审原14例和修后10例各自按原件计数，不能与本包46例相加当独立样本。

保留旧失败也能直接复跑：

```bash
python -B run_regression.py --historical-failures
```

此命令读取旧候选，只重放同两原因的6例。**预期0/6，退出码1**；这是历史反例成功重现，不能把它记为新候选失败。旧独审失败原件在 `evidence/independent/INDEPENDENT_RESULT.json`，作者修前6例原件在 `evidence/revision0/AUTHOR_TWO_FINDINGS_FAILURE.json`。

## 输入单位与责任

- `target`、`holding`、贡献以及订单 `quantity/filled` 必须是**同币统一的带符号 base 数量**；多头/买为正，空头/卖为负。holding 已含成交，未成交量为 quantity−filled。原代码注释含 base/contract，本次证据只覆盖统一 base 语义；非1合约乘数由真实适配器先换算，不得混加。
- `aggregate` 接收的是**共同资金/风险预算分配后的目标贡献**，不是逐 alpha 独占整户资本的仓位，也不是待执行订单。ACTIVE 可以输出零；RETIRED 的贡献归零。`managed_symbols` 应保留本执行范围历史目标、真实持仓和在途订单涉及的币，以显式零目标退出；未知归属不能自动平仓。
- `scope` 稳定，`revision` 在该范围单调递增；目标快照 `complete=True`。`as_of/expires_at/now` 使用相同数值时间单位，建议 UTC epoch 秒；验签和时效由原消费者做，快照接收本身不是派单。
- `price` 为本次过滤器与数量核算采用的正计价参考；`minimum_entry` 为外部已按交易所与原生引擎规则算出的最小新开数量。样本过滤器仅用于重现。生产最终 create 仍需重新核真实价格、全部适用过滤器和账户条件。
- `risk_epoch_seen/risk_epoch`、`allow_increase/risk_exit`、`reconciled/unresolved_intent` 来自原持久风险/订单账和对账状态。`child_sequence` 只能在原意图已证终态后推进。回调重试、目标 revision 变化或重启不能自行解除未决。
- `freqtrade_adjustment_stake`：加仓返回正 stake＝数量×价格÷杠杆；部分减仓返回负 stake＝−退出数量×原 Trade stake÷原 Trade amount。该函数不选择杠杆，不代替合并持仓后的止损/强平核验。

## 两处旧失败和修复

1. 旧 `risk_epoch_seen < risk_epoch` 分支位于目标过期之后。holding=2、target=5、seen=1/current=2 时，有效目标减2；过期却保仓，甚至取消已挂的减2单。修后风险停止决定先于普通 alpha 过期，保持减仓/原退出。
2. 旧实现只消费 LOT/MARKET_LOT 的 maxQty。price=100、maxNotional=100、target=5 时仍给5，即名义500。修后将 maxNotional/price 与数量上界取交集，再向零取共同步长；容不下合法量则不下单。

精确代码差额见 `evidence/TWO_FIXES.patch`；没有借修复增加任意风险额度。旧失败、修复、独审复验按版本分开保存。

## 已验证范围与接线位置

离线范围包括：贡献净额/退役/在役零目标、实际持仓扣未成交剩余、取消未终态、未知意图、SQLite重启后版本与意图幂等、迟到/同号冲突/高号过期水位、跨零先减后增、风险停止与过期优先级、数量/名义上界及共同步长、多空 stake 单位转换。

实际接入继续使用原唯一 Freqtrade 写者和原账户/订单账：

| 原入口（上述冻结提交） | 后续吸收的差额 |
|---|---|
| `position_policy.py` | 同一资本和风险政策产生净目标；对增量核费用、可用资金、未反映预留、原杠杆及合并仓位风险。 |
| `freqtrade_consumer.py` / `freqtrade_bootstrap.py` | 目标数据版本与运行代码版本分开；调整开关、同币禁止分支须识别绑定原 Trade 的受控差额。 |
| `account_gate_v1.py` / `account_native_client.py` | 同币调整不是第二个独立仓；原许可绑定目标/意图/原 trade 身份。 |
| `live_orders_v1.py` | 加仓恢复追加到原 trade_id，不新造同币 Trade；未知原单仍查原身份。 |
| `daily_native_bridge.py` | 复用锁、持久意图和终态恢复次序；诊断日槽、仅多头、全剩余退出不成为组合调仓的固定限制。 |

本包不实现上述接线，也不处理条件单 algoId/clientAlgoId/actualOrderId 映射、真实成交/滑点/费用归因、未知合约乘数或账户全景。稳定执行进程也不意味着单个 Trade 永不结束。已就绪的首次最小额路径继续原流程，不等本架构产品化。

## 建议仓内落点

2026-12-02读取 main=`f5ea133e315e1f3dcc78576be612edadaaa6599f` 的完整未截断 Git 树，并读 `governance/git-file-policy.json`（blob `7288d7c1ea1f55e0d256650d3b42f57e865bc389`）。建议整个目录落在：

`tests/source_fixtures/r49_target_delta/`

该前缀在所读树中不存在；`tests/source_fixtures/` 已有原件夹具先例，tests、.py/.json/.md/.patch 均在文件规则允许范围。此建议没有改变共享导航、运行安装清单或任何生产执行目录，也不宣称已核 Main 的最新认领。最终实际写入由 Main 沿原集成处理。

本包文件清单、字节数、逐件 SHA256、原件所属 revision 和当前 Git 观察身份见 `MANIFEST.json`。不携带 SQLite、字节码缓存、密钥或整仓副本。
