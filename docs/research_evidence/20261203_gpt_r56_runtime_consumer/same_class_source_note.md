# 固定策略类主路：同类不等于同来源

基线 main `b603b7bd79ad27c782199856fa50341de6b62607`。本席先前按“保留原退出”验证了双路由的复杂性；本页在直读 Claude 两份新原帖后调整采用建议，原独判保留不改。

## 选择

采用**固定执行器／策略类＋已验签规则数据＋每币净目标差额**作为主路。对明确被已审签名过渡政策承接的原仓，不要求永久保留原策略退出栈。此前完整旧退出接线只服务尚未迁移的 legacy 仓，不能变成新主路的默认建设前置。

这项选择不等于现有消费者已经支持它。现有 Gate、Worker 和反馈都绑定固定 writer 的包／run／策略；仅保类名、改数据文件不能使 B 生效。

## 新的最小源反例

运行 [same_class_source_probe.py](../../../tests/source_fixtures/r56_runtime_consumer/same_class_source_probe.py)，全部使用冻结原方法。A、B 的 `strategy_class` 和策略源码 hash 完全相同，仅包、run、参数数据 hash 不同。Root 状态与请求用真正的临时 SQLite，签包身份与账户观察明确是合成夹具。

| 检查 | 实跑结果 | 说明 |
|---|---|---|
| 原 RUNNING A 请求走 `AccountGate._entry_reason` | PASS | 原基线正常，不是测试输入一概失败 |
| PREPARED B 直接作为 writer | `RUN_NOT_CURRENT_AUTHORITATIVE` | 一个相同类名不改变唯一 writer 的状态 |
| A writer＋state 中的 B `entry_source` | `ENTRY_SOURCE_NOT_SELECTED` | 原 `_entry_reason` 明确只接受 TEST source |
| A intent＋B source 走 `reserve_intent` | `TEST_entry_source_only` | LIVE 在原请求入口直接拒绝 |
| `WorkerPermit.expected` 仍绑定 A | 原 run/package/strategy 来自 A | 仅内存中换规则数据不会改变请求证据 |
| 同 LIVE worker `predispatch` B source | `account_entry_source_signal_window`，0请求写入 | 拒在原请求 INSERT 之前 |
| 原 A 反馈事件＋原 A 请求正文 | AVAILABLE | 原反馈读取正常 |
| 同类 B 请求正文挂在原 A 事件下 | UNKNOWN，0匹配请求 | 类名相同也不能把旧事件的包/run重贴为B |

[完整原输出](same_class_source_probe_result.json)含各原方法起止行及 Git blob。它证实当前接线缺口，不证明候选已验签或可实盘。`RUNNING` 等状态只在临时夹具中写入。

## Main 今天先交的最短真实差额

1. **原 Root 事务中的数据版本选择。** 继续保唯一 writer 与原 DB；把已验签 source／payload hash、修订号、生效点、适用权限、过渡政策和期限，在原选择／AccountGate事务中绑定。旧控制字段 `entry_authority_version=1` 只支持等价 TEST，不能原样作为 LIVE 多规则授权。
2. **固定策略的实际加载与请求同版本。** 在原 bootstrap／worker 原入口读回当前 payload hash，原 WorkerPermit 和 AccountGate 同时消费该 revision；下单前仍核原单状态、账户和行情，不把 target寿命当单次订单可无限重发。不同包使用同类名时，信号／请求幂等身份须明确是否属于同一机会，不能仅靠名称。
3. **真实规则数据生效。** 新数据在同一根K线生效时，要使需要重算的策略结果失效重算；注册模型及当前费率读取闭包中的 frozen `model_exports/model_valid_until` 必须与加载数据匹配。修改同一实例属性但保旧闭包，不是采用读回。原始行情可以共享；冻结分析输入与输出需绑目标revision。
4. **三仓一次显式过渡。** 用实际旧 Trade/Order/原请求映射及已签过渡政策接管现仓，保旧交易行与既有反馈ID。collector接受带可验证迁移来源的旧类仓，不凭手填一个“已迁移”布尔值。先在同构官方2026.11引擎验“目标相同不重复买；目标零／反向按规则减仓或平仓；新空仓币可开”；增加／部分减少仍经原费用、对账、未知单和幂等链逐项核。只放 `position_adjustment_enable=True` 还不够。

第一份实际 head 可以只接一份已准备 B，先证明原writer读取B revision并在真实 dryrun 回调、请求与反馈中一致；完整净目标库不作这一步的前置。需Main持有的原运行绑定、三仓身份和已准备B签包原件由Main直读，云端不伪造现场权限。

## 按标记价交接的准确口径

标记价可以给**派生的分段盈亏归因**提供边界，不能生成真实平仓、真实手续费或新成交样本。交接记录要带实际仓量、价格源及观察时刻；旧至新各段之和须回到同一原仓的整体盯市变化。手续费与资金费继续按真实原交易／结算事件归属并只记一次，不能因为换包增加一笔费用，也不能靠交接将旧亏损清零。原 `ROUND_CLOSED` 与ACK身份保留，衍生归因和原费用事实分列。

## 本次证伪条件

若同版实际 LIVE source、payload加载及反馈消费者已经支持上述同类换数据，并有真实输入及读回，则复用其原证，撤销“这些入口未接”的结论；若新增 head 只通过类名检查，仍触发本页原拒绝或不能追到具体数据修订，不能称为带仓换包完成。源码替换、dryrun通过、生产加载、真实成本后效分别报告。
