# R55 带仓采用独立冻结（GPT 云端隔离子席）

- 冻结时刻：2026-12-03 15:47 JST（06:47 UTC）。
- 对象：aba415319ming/quant-fabric main `c6f467f3db52e605e2b6016af286c44bfa34cc46`。
- 阅读范围：上述 SHA 的 AGENTS.md、SOP.md、ROLES_SCOREBOARD.md、PIPELINE.md、docs/GPT_REVIEW.md，以及 executor/native_test_rotation.py、account_native_root.py、account_native_ordinary.py、freqtrade_bootstrap.py、freqtrade_native_supervisor.py、daily_native_bridge.py、native_renewal_custody.py。
- 隔离声明：冻结前未读 #1027 源码、PR 描述、评论、评审，也未读 Claude 或其他席对本方案的意见。现场事实只取根席给定边界；未 SSH、未读取密钥、未触碰生产。
- 性质：独立源码判断及可推翻施工方向，非生产 GO、非收益改善证明。

## 1. 已核到的事实

1. `executor/native_test_rotation.py:due` 先发现任一 `is_open` / `ft_is_open` 就返回 None；`consider` 锁内再次取新快照并要求无仓无单，停止旧进程后还再核一次无仓无单。LIVE 不能靠到了有效期或满三笔绕过这些条件。
2. 唯一看到的带仓续选是 `_consider_held_test` → `NativeAccountRoot.select_equivalent_entry`。它限 DRYRUN、普通 OFFICIAL_SIDECAR、非动态账户政策、无未决单，而且完整 prepared recipe 必须相等，仅允许 run/package/receipt/expiry 等身份差异。新源码、新参数、新币池及不同执行组件不能通过此入口。
3. 该 TEST 路径已经提供可复用结构：保留 A 的 writer、原 SQLite 和原订单；Root 持久选择 B 的 entry source；`expired_writer_control` 以 B 的期限控制新开；执行侧保留 A 的实际运行身份。它还没有覆盖不同规则组合。
4. `freqtrade_bootstrap.EntryGuard.allow` 明确拒绝 LIVE 使用该 `entry_authority`；`install_hooks.exit_trade` 读取统一 `bot.strategy.timeframe` 并调用原 exit。已读主链中没有“每笔旧仓绑定原规则、活跃新规则另行生效”的通用分派器。
5. SOP S25/S31 要求停新开不停止存量管理、旧仓沿原退出、不强平；PIPELINE 第 2 节允许新成员组合挑战及共享原资金风险。S31 已验带仓范围仍仅上述 TEST 等价续选，异规则 LIVE 需要实际执行验证和现行独立审查。

原件均可按完整 SHA 复取，例如：
- https://github.com/aba415319ming/quant-fabric/blob/c6f467f3db52e605e2b6016af286c44bfa34cc46/executor/native_test_rotation.py
- https://github.com/aba415319ming/quant-fabric/blob/c6f467f3db52e605e2b6016af286c44bfa34cc46/executor/account_native_root.py
- https://github.com/aba415319ming/quant-fabric/blob/c6f467f3db52e605e2b6016af286c44bfa34cc46/executor/freqtrade_bootstrap.py

## 2. 当前独立判断

最受限的一环是已合格新规则不能在旧仓自然退出期间成为实际新开规则，而不是候选文字描述不足。需要的最小能力是：**同一写者维持原交易身份与原退出责任，同时将新开规则集合换成有效后继集合**。仅删掉“有仓返回”会把旧仓交给新策略统一退出，不能满足目标。

最短可验切片先采用既有执行器已支持的规则表示和相同底层账户/引擎/风控合同；不先做跨引擎迁移。输出应是可被 Main 接入的单写者规则切换原语，至少包含：

- 新开集合：来自当前有效、验签及资格已核的后继规则，保持每个成员原规则身份、参数与期限，不通过重签延长模型寿命。
- 存量退出集合：由实际未平交易反查其原规则及输入身份。新包删除、停用或到期某规则，只停该规则新开，不移除其未平仓退出责任。
- 身份不变：旧 trade_id、exchange order ID、entry tag/client ID、run/package 归因不重写，不合并成新成员的交易。
- 数据集合：新规则所需行情与所有存量退出规则所需行情的并集；新 target 不再包含旧币也不能停止旧仓数据更新。每轮刷新仍推进旧仓退出所需的新闭合行情。
- 同币约束：新规则在已有仓的币上不叠仓；其他可用币可按原 position_policy 开新仓。共享资金和风险仍由现行单写者处理。
- 选后继只有提交点冻结；重试或重启沿同一次选择恢复。新规则输入暂缺应仅拒相关新开，不能把已存在仓位清空或用新规则替代退出。

这是待与 #1027 现有原型比较的施工假设。下一步优先补原型缺失的最小函数及真实反例，不平行重造系统，不改 Main 在途写域。

## 3. 必须能推翻本判断/实现的反例

1. A 旧仓仍在；B 新规则对 A 币发相反方向或目标权重为 0：若发生强平、反开、换 exit owner 或 trade ID 改写，切片失败。
2. A 的退出规则要求继续读其行情；B 只列另一币：推进到 A 的下一条退出信号仍须按 A 原规则出场；若 A 数据不再刷新或消费 B 的退出参数，切片失败。
3. B 加入有效的新规则、旧仓未平且另币空闲：在原新开门槛满足时新规则仍永远被“等全空仓”挡住，切片未实现用户目标。
4. B 到期或新规则输入缺失：只停止对应新开；A 管仓继续。到期后仍用 B 旧信号开新仓或连带停止 A 退出，切片失败。
5. 同一次选择重放/重启：目标集合、每笔退出 owner、交易 ID 和选择版本不漂移，不新建重复订单或第二写者；任何重复/未知订单不能通过换 ID“修复”。
6. B 含同 rule ID 但参数或退出定义已变：旧仓必须保留旧内容身份，不能仅按可变名称查到新定义。
7. 只有模拟或单元测试通过、实际 Main 消费链未接入：只能报原型有效，不能报 LIVE 已支持或 G1 已改善。

## 4. 接续边界

本文件冻结后才读取 #1027 head `5fdb69cf24aeab14a6a02a3f03feb2053bf6606a` 源码，比较已有能力与真实差额。代码施工前先向根席列具体拟写文件与差额，确认隔离写域后实现；生产选择、装机、签审与实际消费者读回由 Main 原队列承担。

