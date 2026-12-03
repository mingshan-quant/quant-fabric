# R55 两候选独立差额审查

审查者：GPT 外部方法席；未参与两候选施工。原范围为目标生命周期、数量单位、旧仓归属/数据完整性及不必要门槛。本次只读源码并复跑新发现对应差额，未重跑 #1027 旧 46/1681 组测试。

## 一、机会重评模块

最初读取 `signal_revalidation.py` SHA256 `573d94d0b70f77dd9a494be4e67b6ea44f012534ca41e2df70e9d4e83acb23b2`，发现持久 `NO_CREATE` 终态证明也被 20 秒新鲜度约束作废。该证据在已确认为不可再派发终态时不会随年龄失真，强迫重取并更新 source_at 无必要；动态一次性“没有发现订单”观察则不能同样复用。

作者接受并修复，最终审查 SHA256：**`19c02334578828508a999f4f296e1c399c026d3af3681ab9ee2135b13c1afac8`**。

独立核：历史 NO_CREATE receipt 不再要求年龄，也不改时间；ABSENT 等动态观察仍有时效；当前账户、ledger、行情和当前规则评估独立检查。仅复跑两条新增对照，**2/2 PASS**，见 `external_signal_delta_review.json`。未提出每次都估 alpha 或新增收益门槛；既有布尔信号/完整成本规则可以由已冻结 evaluator 使用。

该函数只处理已证明没有发出的旧目标尝试，生成不可执行的后继候选。旧目标/包到期停止这条重试，不永久禁止新机会、新包或新目标走原入口；同币目标调整尚未接 adapter 只是实现范围，不是永久经济限制。

## 二、带仓迁移模块

最初读取 `held_rule_adoption.py` SHA256 `090e1a2cf250805b5cfd2ff73abef58639cfbb38735744594457a47b877f6016`，发现两点：

1. 把整个 `entry_order_ids` 列表当不变身份，会让合法同币增量成交新增第二个订单后丢失 TARGET_RULES 归属。
2. 旧仓数据只请求持仓币的主周期，未包含未持仓的原币组成员及 informative 流，旧退出条件可能失去原输入。

作者接受并修复，最终审查 SHA256：**`04f56ed714f801192639ec8d43b2b3183d3326217d8ed18e4c90dfba713b0200`**。

独立直跑四个差额断言，**4/4 PASS**：追加 o2 保原归属；不能删除出生 o1；旧 BTC、未持仓 ETH/SOL、BNB 4h 与新 ADA 全部入数据请求并集；下一循环仍逐流刷新。原件见 `external_target_delta_review.json`。读取范围包含新增 `birth_entry_order_ids`、当前订单包含出生单的关系、`data_requirements` 校验、`require_rule` 和实际数据刷新调用。

旧仓原退出只适用于本轮 legacy 兼容政策。已经在 NET_TARGET_DELTA 合同下出生的仓位保留目标增加、减少及退役 target=0 的含义；没有新增全局自然退出或全户空仓门。

## 三、可发布范围

上述两个哈希可原样放入 `executor/opportunity_revalidation.py` 与 `executor/held_rule_adoption.py`：纯逻辑模块没有文件/网络/订单 I/O，也没有导入即启动的服务。它们实际计算候选、版本/归属和数据请求，具有可调用的逻辑，不是只有接口空壳。

**审查结论限于离线模块差额，不是生产 GO。** 现役调用者尚未接入；真正原策略 loader、完整 exit/stop/ROI 栈、已冻结规则 evaluator、原写者 CAS/订单预留和最终 native guard 必须由 Main 的现有消费者承接。合成数据并集并不等于 QF13 实际 30 币数据/退出已现场核通；源码存在不代表已加载。根席随后只需交 imports、`--candidate-root` 复跑定位和归档路径的包装差额，不再重做这两个未变模块的审查。

## 四、发布包装差额核验

对 `/workspace/scratch/bba193edfd51/r55/deliverable` 只做包装审查。两份 `executor/` 模块仍分别等于上述冻结哈希；target runner 仅将本地导入改为从 `--candidate-root` 加载，原 `exercise` 的测试谓词没有改动；signal 测试文件仍为 SHA256 `0fc8ba1c3917f25e5fe561aabefd481a07a66f46c14e422f34173b984991a8bc`。signal runner 先把指定路径模块登记为 `signal_revalidation`，再导入原测试，避免测试继续命中旧原型文件。摘要也已改为准确的 `existing_production_callers_changed=false`，不把新增 `executor/` 模块说成没有发布源码变化。

除阅读完整包装 diff，还直接执行两份 runner 中 `main` 的原 AST 前缀：目标停在 `exercise` 之前，信号停在构建 unittest suite 之前。实际 `__file__` 均指向该发布根的 `executor/` 文件；signal 测试中的 `digest`、`revalidate_entry` 与所加载模块的函数对象相同；目标原策略及 #1027 planner 的原 pin、signal 的四个源码 blob 校验均通过。此次没有执行语义测试，避免与根席发布整体复跑重复。记录见 `external_packaging_review.json`。

包装审定 runner SHA256：

- target：`449aef7184e1d3717cccfca129c2b0bc9893ab05aea934f9b6906cd96477050b`
- signal：`8b8a39ce14f0fa4fb58734612952c6dd42f8df176a755f747d8c8e49786b3481`

**本次包装 PASS，可以按此哈希发布可复用离线模块和测试；生产 GO 仍未签。** 默认路径也由 runner 所在目录向上三层定位源码根，显式 `--candidate-root` 则固定到调用者指定目录。发布测试要继续给出冻结的策略、planner 和四源目录，不能以未固定的其他 checkout 代替。
